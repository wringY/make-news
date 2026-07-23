import pytest, os, subprocess
from unittest.mock import patch

class FakeTTS:
    call_count = 0
    async def generate(self, text, out_path):
        FakeTTS.call_count += 1
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        subprocess.run(['ffmpeg','-y','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1','-c:a','libmp3lame',out_path], check=True, capture_output=True)
        return out_path

@pytest.mark.asyncio
async def test_run_pipeline_skips_on_completed_checkpoint(tmp_path):
    """已完成任务同 task_id 重跑应 skip（TTS 0 次），不整图重跑。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    db = str(tmp_path / "ckpt.db")
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        FakeTTS.call_count = 0
        await run_pipeline(news_raw="某新闻事件", url="u",
            out_path=str(tmp_path/"o1.mp4"), audio_dir=str(tmp_path/"aud"),
            image_dir=str(tmp_path/"img"), task_id="skip1", checkpoint_db=db)
        run1 = FakeTTS.call_count
        FakeTTS.call_count = 0
        await run_pipeline(news_raw="某新闻事件", url="u",
            out_path=str(tmp_path/"o2.mp4"), audio_dir=str(tmp_path/"aud"),
            image_dir=str(tmp_path/"img"), task_id="skip1", checkpoint_db=db)
        run2 = FakeTTS.call_count
    assert run1 > 0  # 首次跑了
    assert run2 == 0, f"重跑应 skip（TTS 0 次），实际 {run2} 次（整图重跑）"


@pytest.mark.asyncio
async def test_run_pipeline_resumes_from_midpoint(tmp_path):
    """中途崩溃（interrupt_before assets）后重跑，从断点续跑：前面节点 skip，只跑 assets 及之后。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from make_news.memory.store import ChromaMemoryStore
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    import make_news.orchestration.main_graph as mg

    db = str(tmp_path / "mid.db")
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    cfg = {"configurable": {"thread_id": "mid1"}}
    with patch.object(mg, "get_tts", return_value=FakeTTS()):
        # 第一次：interrupt_before assets，跑到 assets 前停
        async with AsyncSqliteSaver.from_conn_string(db) as cp:
            await cp.setup()
            app1 = build_main_graph(checkpointer=cp, out_path=str(tmp_path/"o.mp4"),
                audio_dir=str(tmp_path/"aud"), image_dir=str(tmp_path/"img"),
                store=store, interrupt_before=["assets"])
            FakeTTS.call_count = 0
            await app1.ainvoke(make_initial_state("mid1", "某新闻事件", "u"), config=cfg)
            assert FakeTTS.call_count == 0  # assets 未跑，TTS 0 次
        # 模拟崩溃后重建：新 context，无 interrupt，ainvoke(None) 恢复
        async with AsyncSqliteSaver.from_conn_string(db) as cp2:
            await cp2.setup()
            app2 = build_main_graph(checkpointer=cp2, out_path=str(tmp_path/"o.mp4"),
                audio_dir=str(tmp_path/"aud"), image_dir=str(tmp_path/"img"), store=store)
            chk = await app2.aget_state(cfg)
            assert chk.next  # 中途断点，next 非空
            FakeTTS.call_count = 0
            result = await app2.ainvoke(None, config=cfg)  # 从 assets 续跑
            resumed_tts = FakeTTS.call_count
        # 恢复后应跑 assets（TTS 调用）+ compose + review，前面节点 skip
        assert resumed_tts > 0  # assets 跑了
        # 完整恢复：video 产出
        assert result.get("video", {}).get("path", "")
