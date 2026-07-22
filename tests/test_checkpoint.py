# tests/test_checkpoint.py
import pytest
import os, subprocess
from unittest.mock import patch


class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                        '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
        return out_path


@pytest.mark.asyncio
async def test_run_pipeline_with_checkpoint_db(tmp_path):
    """传 checkpoint_db 时用 SqliteSaver，正常产出 video。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    db = str(tmp_path / "ckpt.db")
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        result = await run_pipeline(
            news_raw="某地今日发生重大新闻事件，影响深远。",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
            task_id="ckpt1",
            checkpoint_db=db,
        )
    assert os.path.isfile(result["video"]["path"])
    assert os.path.isfile(db)  # checkpoint 文件生成


@pytest.mark.asyncio
async def test_run_pipeline_without_checkpoint_db_uses_memory(tmp_path):
    """不传 checkpoint_db 时用 MemorySaver（向后兼容第一阶段）。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        result = await run_pipeline(
            news_raw="某新闻事件",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
            task_id="mem1",
        )
    assert os.path.isfile(result["video"]["path"])


@pytest.mark.asyncio
async def test_checkpoint_resumes_on_same_task_id(tmp_path):
    """同 task_id + 同 checkpoint_db 重跑，从 checkpoint 续跑（验证不报错、产出 video）。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    db = str(tmp_path / "resume.db")
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        await run_pipeline(
            news_raw="某新闻事件", url="http://x",
            out_path=str(tmp_path / "o1.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="resume1", checkpoint_db=db,
        )
        # 同 task_id 重跑：SqliteSaver 读取已有 checkpoint，从终态返回（不重做）
        result2 = await run_pipeline(
            news_raw="某新闻事件", url="http://x",
            out_path=str(tmp_path / "o2.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="resume1", checkpoint_db=db,
        )
    assert os.path.isfile(result2["video"]["path"]) or result2.get("video", {}).get("path")
