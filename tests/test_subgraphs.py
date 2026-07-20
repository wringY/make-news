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
