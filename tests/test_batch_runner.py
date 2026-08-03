import pytest
import os, subprocess
from unittest.mock import patch
from make_news.execution.batch import BatchRunner
from make_news.execution.inline import InlineExecutor
from make_news.schema import BatchStatus


class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                        '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
        return out_path


@pytest.mark.asyncio
async def test_batch_submit_returns_batch_id(tmp_path):
    import make_news.orchestration.main_graph as mg
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": "选题一", "channel": None, "out_path": str(tmp_path / "o1.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")},
             {"news_raw": "选题二", "channel": None, "out_path": str(tmp_path / "o2.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")}]
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        batch_id = await runner.batch_submit(items, name="测试批次")
    assert batch_id.startswith("batch_")
    st = runner.get_batch_status(batch_id)
    assert st is not None
    assert st.total == 2
    assert st.name == "测试批次"


@pytest.mark.asyncio
async def test_batch_all_success(tmp_path):
    """InlineExecutor 串行执行，全部 success，progress=1.0。"""
    import make_news.orchestration.main_graph as mg
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": f"选题{i}", "channel": None, "out_path": str(tmp_path / f"o{i}.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")} for i in range(2)]
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        batch_id = await runner.batch_submit(items)
    st = runner.get_batch_status(batch_id)
    assert st.succeeded == 2
    assert st.failed == 0
    assert st.progress == 1.0
    # 每条有 video_path
    assert all(item.video_path for item in st.items)


@pytest.mark.asyncio
async def test_batch_partial_failure_continues(tmp_path):
    """单条失败记 error，仍推进后续 item。"""
    import make_news.orchestration.main_graph as mg

    class FailOnFirstTTS:
        call_count = 0
        async def generate(self, text, out_path):
            FailOnFirstTTS.call_count += 1
            if FailOnFirstTTS.call_count == 1:
                raise RuntimeError("first boom")
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": "失败选题", "channel": None, "out_path": str(tmp_path / "o0.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")},
             {"news_raw": "成功选题", "channel": None, "out_path": str(tmp_path / "o1.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")}]
    FailOnFirstTTS.call_count = 0
    with patch.object(mg, 'get_tts', return_value=FailOnFirstTTS()):
        batch_id = await runner.batch_submit(items)
    st = runner.get_batch_status(batch_id)
    assert st.succeeded == 1
    assert st.failed == 1
    assert st.progress == 1.0  # 都已结束


def test_batch_status_unknown_returns_none():
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    assert runner.get_batch_status("nonexistent") is None


@pytest.mark.asyncio
async def test_batch_empty_items(tmp_path):
    """空清单：total=0，progress=0.0。"""
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    batch_id = await runner.batch_submit([], name="空批次")
    st = runner.get_batch_status(batch_id)
    assert st.total == 0
    assert st.progress == 0.0
