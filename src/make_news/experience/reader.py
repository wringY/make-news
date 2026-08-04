"""经验库检索：取同环节最近 N 条评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord
from make_news.execution.channel_namespace import _namespace


class ExperienceReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, stage: str, channel: str | None = None, k: int = 20) -> list[ExperienceRecord]:
        ns = _namespace("experience", channel)
        items = self.store.search(ns, query=stage, k=k, filter={"stage": stage})
        return [ExperienceRecord.from_memory_item(it) for it in items]
