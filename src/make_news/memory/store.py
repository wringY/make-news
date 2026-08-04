"""记忆系统：抽象 + ChromaDB 实现。"""
from abc import ABC, abstractmethod
import uuid
from make_news.schema import MemoryItem
from make_news.memory.sqlite_meta import SQLiteMeta


class MemoryStore(ABC):
    @abstractmethod
    def add(self, item: MemoryItem) -> str: ...
    @abstractmethod
    def search(self, namespace: str, query: str, k: int = 5, filter: dict | None = None) -> list[MemoryItem]: ...
    @abstractmethod
    def get(self, namespace: str, item_id: str) -> MemoryItem | None: ...
    def update(self, namespace: str, item_id: str, patches: dict) -> None:
        raise NotImplementedError("MVP 未实现 update")


class ChromaMemoryStore(MemoryStore):
    def __init__(self, persist_dir: str = "data/chroma", meta_db: str = "data/memory.db"):
        import chromadb
        self.client = chromadb.PersistentClient(path=persist_dir)
        self.meta = SQLiteMeta(meta_db)

    def _col(self, namespace: str):
        return self.client.get_or_create_collection(name=namespace)

    def _col_name(self, namespace: str) -> str:
        """ChromaDB collection 名仅允许 [a-zA-Z0-9._-]，channel namespace（如
        experience:politics）的 ':' 替换为 '_' 以兼容。逻辑 namespace 仍保留原值
        （item.namespace / 检索参数），仅在物化 collection 名时清洗。"""
        return namespace.replace(":", "_")

    def add(self, item: MemoryItem) -> str:
        if not item.id:
            item.id = uuid.uuid4().hex
        col = self._col(self._col_name(item.namespace))
        # ChromaDB 拒绝空 dict metadata，空时传 None；MemoryItem 本身保留原始 metadata。
        chroma_meta = item.metadata if item.metadata else None
        col.add(ids=[item.id], documents=[item.content], metadatas=[chroma_meta])
        self.meta.upsert(item)
        return item.id

    def search(self, namespace: str, query: str, k: int = 5, filter: dict | None = None) -> list[MemoryItem]:
        try:
            col = self.client.get_collection(name=self._col_name(namespace))
        except Exception:
            return []
        res = col.query(query_texts=[query], n_results=k, where=filter)
        items = []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        for i, d, m in zip(ids, docs, metas):
            items.append(MemoryItem(id=i, namespace=namespace, content=d, metadata=m or {}))
        return items

    def get(self, namespace: str, item_id: str) -> MemoryItem | None:
        return self.meta.get(namespace, item_id)
