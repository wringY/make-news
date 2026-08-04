from make_news.skills.base import Skill
from make_news.execution.channel_namespace import _namespace


class AssetDedupSkill(Skill):
    name: str = "asset_dedup_search"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]

    def __init__(self, store, channel: str | None = None, **data):
        super().__init__(**data)
        self._store = store
        self._channel = channel

    async def execute(self, query: str = "", k: int = 1, **kwargs) -> dict:
        ns = _namespace("materials", self._channel)
        results = self._store.search(ns, query, k=k)
        if not results:
            return {"hit": False, "path": None}
        top = results[0]
        return {"hit": True, "path": top.metadata.get("path"), "ref_id": top.id}
