from make_news.skills.base import Skill

class SensitiveScanSkill(Skill):
    name: str = "sensitive_scan"
    description: str = "扫描文本中的敏感词"
    tags: list[str] = ["安全", "扫描"]

    def __init__(self, words: list[str] | None = None, **data):
        super().__init__(**data)
        from make_news.config import Config
        if words is None:
            words = Config.safety().get("sensitive_words", [])
        self._words = words

    def execute(self, text: str = "", **kwargs) -> dict:
        matches = [w for w in self._words if w and w in text]
        return {"hit": bool(matches), "matches": matches}
