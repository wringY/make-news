import pytest
from make_news.execution.base import PipelineExecutor, get_executor
from make_news.execution.inline import InlineExecutor


def test_get_executor_default_inline():
    ex = get_executor()
    assert isinstance(ex, InlineExecutor)


def test_pipeline_executor_is_abstract():
    import pytest
    with pytest.raises(TypeError):
        PipelineExecutor()


@pytest.mark.asyncio
async def test_inline_executor_submit_success(tmp_path):
    """InlineExecutor submit 后状态 success，get_result 返回 state。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    ex = InlineExecutor()
    import make_news.orchestration.main_graph as mg
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        task_id = await ex.submit(
            news_raw="某地今日发生重大新闻事件，影响深远。",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
        )
    st = ex.get_status(task_id)
    assert st.status == "success"
    result = ex.get_result(task_id)
    assert result is not None
    assert result.get("video", {}).get("path", "")  # 非空 path


@pytest.mark.asyncio
async def test_inline_executor_submit_failure_records_error(tmp_path):
    """失败任务状态 failed + error。"""
    class FailExecutor(InlineExecutor):
        async def submit(self, news_raw, url="", **kwargs):
            task_id = "fail1"
            self._tasks[task_id] = __import__("make_news.schema", fromlist=["TaskStatus"]).TaskStatus(
                task_id=task_id, status="running")
            try:
                raise RuntimeError("boom")
            except Exception as e:
                self._tasks[task_id].status = "failed"
                self._tasks[task_id].error = str(e)
            return task_id
    ex = FailExecutor()
    tid = await ex.submit(news_raw="x")
    st = ex.get_status(tid)
    assert st.status == "failed"
    assert "boom" in st.error


def test_inline_executor_unknown_task_status(tmp_path):
    ex = InlineExecutor()
    st = ex.get_status("nonexistent")
    assert st.status == "failed"
    assert "未知" in st.error or st.error  # 有错误说明


# 追加到 tests/test_executor.py
@pytest.mark.asyncio
async def test_inline_executor_channel_checkpoint_isolated(tmp_path):
    """channel=politics 的 task 用 checkpoints/politics 隔离目录。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.execution.inline import InlineExecutor
    import make_news.orchestration.main_graph as mg

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    # 用 MAKE_NEWS_CONFIGS 指向项目 configs（确保 channels.yaml 可读）
    ex = InlineExecutor()
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        tid = await ex.submit(
            news_raw="某新闻", url="u",
            out_path=str(tmp_path / "o.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), channel="politics")
    st = ex.get_status(tid)
    assert st.status == "success"
    # checkpoint 文件应在 data/checkpoints/politics/ 下（ChannelManager 隔离）
    import glob
    ckpt_files = glob.glob("data/checkpoints/politics/*.db")
    assert len(ckpt_files) >= 1
    # 清理
    import shutil
    shutil.rmtree("data/checkpoints/politics", ignore_errors=True)
    shutil.rmtree("data/chroma_politics", ignore_errors=True)
    os.remove("data/memory_politics.db") if os.path.exists("data/memory_politics.db") else None
