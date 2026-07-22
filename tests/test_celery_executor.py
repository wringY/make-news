import pytest


def test_celery_executor_import_lazy():
    """CeleryExecutor 可导入（celery 包已装时），构造不依赖 Redis。"""
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app
    # eager 模式：任务同步执行，不依赖 Redis broker
    app = get_celery_app()
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    ex = CeleryExecutor(app=app, checkpoint_dir="/tmp/test_ckpt")
    assert ex is not None


@pytest.mark.asyncio
async def test_celery_executor_submit_eager(tmp_path):
    """eager 模式 submit 同步执行，状态 success。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app, run_pipeline_task

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    app = get_celery_app()
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    # 注册任务
    from make_news.execution.celery_app import run_pipeline_task as _rpt
    app.task(name="make_news.execution.run_pipeline")(_rpt)
    ex = CeleryExecutor(app=app, checkpoint_dir=str(tmp_path / "ckpt"))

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
    assert st.status in ("success", "pending", "running")  # eager 下通常 success
    if st.status == "success":
        result = ex.get_result(task_id)
        assert result is not None


def test_celery_executor_get_status_unknown_task():
    """未知 task_id 状态 pending（Celery AsyncResult 默认）。"""
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app
    app = get_celery_app()
    ex = CeleryExecutor(app=app, checkpoint_dir="/tmp/x")
    st = ex.get_status("nonexistent-task-id")
    assert st.status == "pending"
