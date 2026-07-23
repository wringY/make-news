"""CeleryExecutor：submit 投递到队列，worker 异步执行。需 Redis。"""
import os
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.execution.celery_app import get_celery_app, run_pipeline_task
from make_news.schema import TaskStatus


class CeleryExecutor(PipelineExecutor):
    def __init__(self, app=None, checkpoint_dir: str = "data/checkpoints"):
        self._app = app or get_celery_app()
        self._checkpoint_dir = checkpoint_dir
        # 注册任务（幂等：重复注册同名任务被 Celery 忽略）
        self._task = self._app.task(name="make_news.execution.run_pipeline")(run_pipeline_task)

    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        task_id = kwargs.pop("task_id", _uuid.uuid4().hex)
        os.makedirs(self._checkpoint_dir, exist_ok=True)
        checkpoint_db = os.path.join(self._checkpoint_dir, f"{task_id}.db")
        async_result = self._task.apply_async(
            args=(news_raw, url, kwargs, checkpoint_db), task_id=task_id,
        )
        return async_result.id

    def get_status(self, task_id: str) -> TaskStatus:
        from celery.result import AsyncResult
        ar = AsyncResult(task_id, app=self._app)
        mapping = {
            "PENDING": "pending", "STARTED": "running", "SUCCESS": "success",
            "FAILURE": "failed", "RETRY": "running", "REVOKED": "failed",
        }
        status = mapping.get(ar.state, "pending")
        result = ar.result if ar.successful() else None
        error = str(ar.result) if ar.failed() else None
        return TaskStatus(task_id=task_id, status=status, result=result, error=error)

    def get_result(self, task_id: str) -> dict | None:
        st = self.get_status(task_id)
        return st.result if st.status == "success" else None
