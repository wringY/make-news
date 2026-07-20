from make_news.skills.base import Skill

class AssetDedupSkill(Skill):
    name: str = "asset_dedup_search"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]

    def __init__(self, store, **data):
        super().__init__(**data)
        self._store = store

    async def execute(self, query: str = "", k: int = 1, **kwargs) -> dict:
        results = self._store.search("materials", query, k=k)
        if not results:
            return {"hit": False, "path": None}
        top = results[0]
        return {"hit": True, "path": top.metadata.get("path"), "ref_id": top.id}
