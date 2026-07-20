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
