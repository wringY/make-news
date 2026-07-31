# tests/test_main_graph.py
import os
import pytest
from make_news.orchestration.main_graph import build_main_graph, run_pipeline


@pytest.mark.asyncio
async def test_main_graph_runs_end_to_end(tmp_path):
    """端到端跑通主图：Stub LLM + 占位图像 + EdgeTTS，产出真实 mp4。

    state 是 dict 视图（Task 12 契约）：video 字段写回 state 时已 model_dump()，
    故此处用 dict 下标 state["video"]["path"] 访问（而非属性访问）。
    """
    video_path = str(tmp_path / "out.mp4")
    state = await run_pipeline(
        news_raw="某地今日发生重大新闻事件，影响深远。",
        url="http://example.com/news",
        out_path=video_path,
        audio_dir=str(tmp_path / "aud"),
        image_dir=str(tmp_path / "img"),
    )
    assert os.path.isfile(state["video"]["path"])
    assert state["video"]["duration"] > 0


@pytest.mark.asyncio
async def test_main_graph_build_returns_compiled_graph():
    """build_main_graph 返回可调用编译图。"""
    app = build_main_graph()
    assert hasattr(app, "ainvoke")


@pytest.mark.asyncio
async def test_main_graph_collect_rejects_oversize_input(tmp_path):
    """collect 节点对超长输入应抛 RuntimeError。"""
    from make_news.config import Config
    max_len = Config.safety().get("input_validation", {}).get("max_length", 50000)
    with pytest.raises(RuntimeError):
        await run_pipeline(
            news_raw="x" * (max_len + 1),
            url="http://example.com/news",
            out_path=str(tmp_path / "out.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
        )


# 追加到 tests/test_main_graph.py
import pytest
from make_news.experience.reader import ExperienceReader
from make_news.orchestration.main_graph import run_pipeline


@pytest.mark.asyncio
async def test_run_pipeline_archives_experience(tmp_path):
    video_path = str(tmp_path / "out.mp4")
    state = await run_pipeline(
        news_raw="某地今日发生重大新闻事件，影响深远。",
        url="http://example.com/news",
        out_path=video_path,
        audio_dir=str(tmp_path / "aud"),
        image_dir=str(tmp_path / "img"),
        task_id="exp1",
    )
    # 经验库应有归档记录（至少 script 环节一条）
    from make_news.memory.store import ChromaMemoryStore
    store = ChromaMemoryStore()  # 与 run_pipeline 用同一全局 store
    records = ExperienceReader(store).recent("script")
    assert len(records) >= 1
    # 清理：删除本测试写入的记录避免污染（可选，因 ChromaDB 无简单删除，跳过）


@pytest.mark.asyncio
async def test_flywheel_experience_grows_across_runs(tmp_path):
    """连续两次运行，经验库 script 记录应增长（飞轮写入验证）。"""
    import shutil, os
    # 用独立 store 路径，避免污染
    chroma_dir = str(tmp_path / "chroma")
    db_path = str(tmp_path / "memory.db")
    # 通过环境变量无法覆盖默认路径——run_pipeline 用全局 ChromaMemoryStore()
    # 因此本测试改为直接调 build_main_graph + 注入 store
    from make_news.memory.store import ChromaMemoryStore
    from make_news.experience.reader import ExperienceReader
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver

    store = ChromaMemoryStore(persist_dir=chroma_dir, meta_db=db_path)
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=store)
    s1 = make_initial_state("fly1", "某新闻事件", "u")
    await app.ainvoke(s1, config={"configurable": {"thread_id": "fly1"}})
    n1 = len(ExperienceReader(store).recent("script"))
    s2 = make_initial_state("fly2", "另一新闻事件", "u")
    await app.ainvoke(s2, config={"configurable": {"thread_id": "fly2"}})
    n2 = len(ExperienceReader(store).recent("script"))
    assert n2 > n1  # 经验库增长
    assert n2 >= 2


# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_main_graph_wraps_nodes_with_middleware(tmp_path):
    """主图节点被中间件包裹：注入 fake tracing client，run_pipeline 后收到各节点 span。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver

    class FakeSpan:
        def __init__(self, name):
            self.name = name
            self.ended = False
        def end(self, **kw): self.ended = True
        def update(self, **kw): pass

    class FakeClient:
        def __init__(self):
            self.spans = []
        def start_span(self, name, trace_id="", metadata=None):
            s = FakeSpan(name)
            self.spans.append(s)
            return s

    fake_client = FakeClient()
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=None,
                           tracing_client=fake_client)
    state = make_initial_state("mw1", "某新闻事件", "u")
    await app.ainvoke(state, config={"configurable": {"thread_id": "mw1"}})
    # 至少 collect/research 等节点的 span 被开过
    span_names = [s.name for s in fake_client.spans]
    assert "collect" in span_names
    assert "research" in span_names
    # 所有 span 都被 end
    assert all(s.ended for s in fake_client.spans)


@pytest.mark.asyncio
async def test_main_graph_without_tracing_client_still_runs(tmp_path):
    """tracing_client=None（默认）时主图仍正常运行（向后兼容）。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver
    from make_news.memory.store import ChromaMemoryStore

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=store)
    state = make_initial_state("mw2", "新闻", "u")
    result = await app.ainvoke(state, config={"configurable": {"thread_id": "mw2"}})
    assert "video" in result


@pytest.mark.asyncio
async def test_main_graph_trace_id_consistent_across_nodes(tmp_path):
    """所有节点的 span 共享同一 trace_id（全链路贯穿）。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver

    class FakeSpan:
        def __init__(self):
            self.ended = False
        def end(self, **kw): self.ended = True
        def update(self, **kw): pass

    class FakeClient:
        def __init__(self):
            self.spans = []  # list of {"span", "name", "trace_id"}
        def start_span(self, name, trace_id="", metadata=None):
            s = FakeSpan()
            self.spans.append({"span": s, "name": name, "trace_id": trace_id})
            return s

    fake_client = FakeClient()
    # 用 store=None 避免 ChromaDB，但端到端需要 TTS——若 edge-tts 网络 503 失败，
    # 此测试可能无法完整跑完。若网络失败，在报告中说明（不伪造通过）。
    # 为降低网络依赖，可只跑前几个节点验证 trace_id 一致——但 LangGraph 难以中途停。
    # 接受：若网络可用则验证 trace_id 全一致；若网络失败则报告 BLOCKED_BY_NETWORK。
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=None,
                           tracing_client=fake_client)
    state = make_initial_state("trace1", "某新闻", "u")
    await app.ainvoke(state, config={"configurable": {"thread_id": "trace1"}})
    trace_ids = [s["trace_id"] for s in fake_client.spans]
    assert len(trace_ids) >= 2  # 至少两个节点
    assert all(tid == trace_ids[0] for tid in trace_ids)  # 全部一致


# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_review_final_node_blocks_banned_phrase():
    """review_final_node 注入 stub reviewer，脚本含 banned_phrase 时终审 raise。"""
    from unittest.mock import patch
    from make_news.orchestration.main_graph import review_final_node
    from make_news.providers.reviewer import StubContentReviewer
    from make_news.orchestration.state import make_initial_state

    # review_final_node 内部 new SafetyGuard(reviewer=get_reviewer())，patch get_reviewer
    with patch('make_news.orchestration.main_graph.get_reviewer',
               return_value=StubContentReviewer(banned_phrases=["违禁词Z"])):
        state = make_initial_state("rev1", "n", "u")
        state["script"]["final"] = "这是违禁词Z的脚本内容"
        with pytest.raises(RuntimeError, match="终审未通过"):
            await review_final_node(state)


@pytest.mark.asyncio
async def test_review_final_node_passes_clean_script():
    """clean 脚本（无敏感词无违禁词）终审通过。"""
    from unittest.mock import patch
    from make_news.orchestration.main_graph import review_final_node
    from make_news.providers.reviewer import StubContentReviewer
    from make_news.orchestration.state import make_initial_state

    with patch('make_news.orchestration.main_graph.get_reviewer',
               return_value=StubContentReviewer(banned_phrases=["违禁词Z"])):
        state = make_initial_state("rev2", "n", "u")
        state["script"]["final"] = "这是一段正常的新闻脚本"
        result = await review_final_node(state)
        assert result == {}  # 通过返回空 patch


@pytest.mark.asyncio
async def test_run_pipeline_with_channel(tmp_path):
    """传 channel 跑通，组件用合并配置；channel=None 行为不变。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        # channel=None 行为不变
        result_none = await run_pipeline(
            news_raw="某新闻事件", url="u",
            out_path=str(tmp_path / "o_none.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="ch_none", channel=None)
        assert os.path.isfile(result_none["video"]["path"])
        # channel="politics" 跑通（用合并配置）
        result_pol = await run_pipeline(
            news_raw="某新闻事件", url="u",
            out_path=str(tmp_path / "o_pol.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="ch_pol", channel="politics")
        assert os.path.isfile(result_pol["video"]["path"])
