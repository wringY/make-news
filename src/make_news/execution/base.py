"""PipelineExecutor 抽象 + get_executor 工厂。"""
from abc import ABC, abstractmethod
from make_news.schema import TaskStatus


class PipelineExecutor(ABC):
    @abstractmethod
    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        """提交生产任务，返回 task_id。"""

    @abstractmethod
    def get_status(self, task_id: str) -> TaskStatus:
        """查询任务状态。"""

    @abstractmethod
    def get_result(self, task_id: str) -> dict | None:
        """获取任务结果（成功时）。"""


def get_executor(config: dict | None = None) -> PipelineExecutor:
    from make_news.config import Config
    cfg = config or Config.pipeline()
    backend = cfg.get("execution", {}).get("backend", "inline")
    if backend == "celery":
        from make_news.execution.celery_executor import CeleryExecutor
        return CeleryExecutor()
    from make_news.execution.inline import InlineExecutor
    return InlineExecutor()
