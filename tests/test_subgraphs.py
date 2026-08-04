import pytest
from langgraph.graph import StateGraph
from make_news.orchestration.state import ProductionState, make_initial_state
from make_news.orchestration.subgraphs import build_reflective_subgraph
from make_news.schema import ReviewResult

@pytest.mark.asyncio
async def test_subgraph_passes_on_high_score():
    async def execute(state, suggestions=""):
        state["script"] = state.get("script") or type("S",(),{"final":"脚本"})()
        from make_news.schema import Script
        state["script"] = Script(final="好脚本", draft="好脚本")
        return state
    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")
    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=3)
    state = make_initial_state("t1", "新闻", "http://x")
    result = await sg.ainvoke(state)
    assert result["review"]["script"].passed is True
    # Minor 修复：路由信号 _pending_action 不应泄漏到最终 state.meta
    assert "_pending_action" not in result.get("meta", {})

@pytest.mark.asyncio
async def test_subgraph_retries_then_human(monkeypatch):
    call_count = {"n": 0}
    async def execute(state, suggestions=""):
        call_count["n"] += 1
        from make_news.schema import Script
        state["script"] = Script(final="差脚本", draft="差脚本")
        return state
    async def review(state):
        return ReviewResult(score=3.0, passed=False, suggestions="改一下")
    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=1)
    state = make_initial_state("t1", "新闻", "http://x")
    result = await sg.ainvoke(state)
    # 重试1次后仍不达标 → human（这里表现为 review.passed=False）
    assert result["review"]["script"].passed is False
    assert call_count["n"] == 2  # 初始 + 1次重试
    # Minor 修复：路由信号 _pending_action 不应泄漏到最终 state.meta
    assert "_pending_action" not in result.get("meta", {})
    # retry_counts 应正确递增到 max_retries
    assert result["meta"]["retry_counts"]["script"] == 1


# 追加到 tests/test_subgraphs.py
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult, Script


@pytest.mark.asyncio
async def test_subgraph_writes_experience_on_pass(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)
    comparator = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)

    async def execute(state, suggestions=""):
        return {"script": Script(final="好脚本", draft="好脚本").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, comparator=comparator, writer=writer)
    state = make_initial_state("t1", "新闻", "u")
    await sg.ainvoke(state)
    # 经验库应有 1 条归档（passed）
    records = ExperienceReader(store).recent("script")
    assert len(records) == 1
    assert records[0].outcome == "passed"


@pytest.mark.asyncio
async def test_subgraph_baseline_triggers_retry(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)
    # 预填 5 条高分历史，使均值高、当前 8.0（>=7.5 但 below baseline）触发基准 retry
    from make_news.schema import ReviewResult as RR
    for _ in range(5):
        writer.write("script", RR(score=9.5, passed=True), "passed", "seed")
    comparator = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)

    calls = {"n": 0}

    async def execute(state, suggestions=""):
        calls["n"] += 1
        return {"script": Script(final="脚本", draft="脚本").model_dump()}

    async def review(state):
        # 8.0 >= 7.5 通过绝对阈值，但低于历史 9.5 → below_baseline
        return ReviewResult(score=8.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, comparator=comparator, writer=writer,
                                   max_baseline_retries=1)
    state = make_initial_state("t1", "新闻", "u")
    await sg.ainvoke(state)
    # 初始执行 1 + 基准 retry 1 = 2 次
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_subgraph_without_comparator_keeps_phase1_behavior():
    # comparator=None / writer=None 时退化为第一阶段行为
    async def execute(state, suggestions=""):
        return {"script": Script(final="好", draft="好").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=3)
    state = make_initial_state("t1", "新闻", "u")
    result = await sg.ainvoke(state)
    assert result["review"]["script"].passed is True


@pytest.mark.asyncio
async def test_subgraph_regular_retry_does_not_consume_baseline_quota(tmp_path):
    """常规 retry 不应消耗 baseline_retries 配额，后续 below_baseline 仍能触发基准 retry。"""
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)
    # 预填 5 条 9.5 历史，使 below_baseline 容易触发
    from make_news.schema import ReviewResult as RR
    for _ in range(5):
        writer.write("script", RR(score=9.5, passed=True), "passed", "seed")
    comparator = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)

    call_scores = iter([6.0, 8.0, 8.0])  # 初始6.0(<7.5常规retry)→8.0(>=7.5但below_baseline基准retry)→8.0(基准retry耗尽→pass)
    calls = {"n": 0}

    async def execute(state, suggestions=""):
        calls["n"] += 1
        return {"script": Script(final="脚本", draft="脚本").model_dump()}

    async def review(state):
        return ReviewResult(score=next(call_scores), passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, comparator=comparator, writer=writer,
                                   max_baseline_retries=1)
    state = make_initial_state("t1", "新闻", "u")
    await sg.ainvoke(state)
    # 期望：初始1 + 常规retry1 + 基准retry1 = 3 次 execute
    assert calls["n"] == 3, f"期望3次execute，实际{calls['n']}"


@pytest.mark.asyncio
async def test_subgraph_writes_experience_to_channel_namespace(tmp_path):
    """子图归档经验到频道隔离 namespace（experience:politics）。"""
    from make_news.orchestration.subgraphs import build_reflective_subgraph
    from make_news.orchestration.state import make_initial_state
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.writer import ExperienceWriter
    from make_news.experience.reader import ExperienceReader
    from make_news.memory.store import ChromaMemoryStore
    from make_news.schema import ReviewResult, Script

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)

    async def execute(state, suggestions=""):
        return {"script": Script(final="s", draft="s").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, writer=writer, channel="politics")
    state = make_initial_state("t1", "新闻", "u")
    state["meta"]["task_id"] = "t1"
    await sg.ainvoke(state)
    records = ExperienceReader(store).recent("script", channel="politics")
    assert len(records) == 1
    assert records[0].task_id == "t1"
