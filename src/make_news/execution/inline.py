"""InlineExecutor：同步执行 Stub，状态存内存。不依赖 Redis/Celery。"""
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.schema import TaskStatus
from make_news.execution.serialize import serialize_state


class InlineExecutor(PipelineExecutor):
    def __init__(self):
        self._tasks: dict[str, TaskStatus] = {}

    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        import os
        from make_news.execution.channel_manager import ChannelManager
        task_id = kwargs.pop("task_id", _uuid.uuid4().hex)
        channel = kwargs.get("channel")
        # 频道隔离 checkpoint_db（若调用方未显式传 checkpoint_db）
        if "checkpoint_db" not in kwargs:
            cm = ChannelManager()
            ckpt_dir = cm.checkpoint_dir(channel)
            os.makedirs(ckpt_dir, exist_ok=True)
            kwargs["checkpoint_db"] = os.path.join(ckpt_dir, f"{task_id}.db")
        self._tasks[task_id] = TaskStatus(task_id=task_id, status="running")
        try:
            from make_news.orchestration.main_graph import run_pipeline
            result = await run_pipeline(news_raw=news_raw, url=url, task_id=task_id, **kwargs)
            self._tasks[task_id].status = "success"
            self._tasks[task_id].result = serialize_state(result)
        except Exception as e:
            self._tasks[task_id].status = "failed"
            self._tasks[task_id].error = str(e)
        return task_id

    def get_status(self, task_id: str) -> TaskStatus:
        if task_id not in self._tasks:
            return TaskStatus(task_id=task_id, status="failed", error=f"未知任务: {task_id}")
        return self._tasks[task_id]

    def get_result(self, task_id: str) -> dict | None:
        st = self.get_status(task_id)
        return st.result if st.status == "success" else None
