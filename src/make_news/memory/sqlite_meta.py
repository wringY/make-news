"""结构化元数据存储（SQLite）。"""
import sqlite3
import json
from make_news.schema import MemoryItem

class SQLiteMeta:
    def __init__(self, db_path: str = "data/memory.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS memory_meta "
            "(id TEXT, namespace TEXT, content TEXT, metadata TEXT, PRIMARY KEY(namespace, id))"
        )
        self.conn.commit()

    def upsert(self, item: MemoryItem) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO memory_meta (id, namespace, content, metadata) VALUES (?,?,?,?)",
            (item.id, item.namespace, item.content, json.dumps(item.metadata, ensure_ascii=False)),
        )
        self.conn.commit()

    def get(self, namespace: str, item_id: str) -> MemoryItem | None:
        row = self.conn.execute(
            "SELECT id, namespace, content, metadata FROM memory_meta WHERE namespace=? AND id=?",
            (namespace, item_id),
        ).fetchone()
        if not row:
            return None
        return MemoryItem(id=row[0], namespace=row[1], content=row[2], metadata=json.loads(row[3]))

    def close(self):
        self.conn.close()
