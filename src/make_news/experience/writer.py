"""经验库写入：反思路由决定后归档评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord, ReviewResult
from make_news.execution.channel_namespace import _namespace


class ExperienceWriter:
    def __init__(self, store: MemoryStore):
        self.store = store

    def write(self, stage: str, review: ReviewResult, outcome: str, task_id: str,
              channel: str | None = None) -> str:
        record = ExperienceRecord(stage=stage, task_id=task_id, review=review, outcome=outcome)
        return self.store.add(record.to_memory_item(namespace=_namespace("experience", channel)))
