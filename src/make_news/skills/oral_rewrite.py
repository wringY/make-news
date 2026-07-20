from make_news.skills.base import Skill

class OralRewriteSkill(Skill):
    name: str = "oral_rewrite"
    description: str = "把书面文本改写为播报口语"
    tags: list[str] = ["脚本", "改写"]

    def __init__(self, llm, **data):
        super().__init__(**data)
        self._llm = llm

    async def execute(self, text: str = "", **kwargs) -> str:
        system = "你是新闻播报文案编辑，把输入改写为自然口语化的播报稿，保持事实不变。"
        return await self._llm.generate(system, text)
