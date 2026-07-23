"""Celery app 与 run_pipeline_task 任务包装。"""
import os
import asyncio

_celery_app = None


def get_celery_app(broker_url: str | None = None, result_backend: str | None = None):
    """懒加载 Celery 实例。需 celery 包 + Redis。"""
    global _celery_app
    if _celery_app is not None:
        return _celery_app
    from celery import Celery
    broker = broker_url or os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
    backend = result_backend or os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    _celery_app = Celery("make_news", broker=broker, backend=backend)
    _celery_app.conf.task_routes = {"make_news.execution.*": "pipeline-queue"}
    _celery_app.conf.task_default_queue = "pipeline-queue"
    return _celery_app


def _run_in_thread_or_loop(coro):
    """在当前线程无运行中事件循环时直接 asyncio.run；否则开新线程跑。

    eager 模式下 apply_async 在调用方事件循环内同步执行任务，直接 asyncio.run
    会因“已有运行中事件循环”抛 RuntimeError；此时改在新线程内 asyncio.run。
    """
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is None:
        return asyncio.run(coro)
    import threading
    box: dict = {}

    def _runner():
        try:
            box["state"] = asyncio.run(coro)
        except BaseException as e:  # noqa: BLE001
            box["exc"] = e

    t = threading.Thread(target=_runner)
    t.start()
    t.join()
    if "exc" in box:
        raise box["exc"]
    return box["state"]


def run_pipeline_task(news_raw: str, url: str, kwargs: dict, checkpoint_db: str | None = None):
    """Celery 任务：worker 进程内执行 run_pipeline。

    eager 模式下 apply_async 在调用方事件循环内同步执行，此时 asyncio.run 会
    因“已有运行中事件循环”而失败；因此检测到运行中 loop 时改在新线程跑。
    """
    from make_news.orchestration.main_graph import run_pipeline
    from make_news.execution.serialize import serialize_state
    task_id = kwargs.pop("task_id", "celery")
    coro = run_pipeline(
        news_raw=news_raw, url=url, task_id=task_id,
        checkpoint_db=checkpoint_db, **kwargs,
    )
    state = _run_in_thread_or_loop(coro)
    return serialize_state(state)
