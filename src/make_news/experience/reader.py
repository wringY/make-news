"""经验库检索：取同环节最近 N 条评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord


class ExperienceReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, stage: str, k: int = 20) -> list[ExperienceRecord]:
        # 按 stage 平铺 metadata 过滤（ChromaDB where 支持扁平字段）
        items = self.store.search("experience", query=stage, k=k, filter={"stage": stage})
        return [ExperienceRecord.from_memory_item(it) for it in items]
