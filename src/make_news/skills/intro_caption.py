from make_news.skills.base import Skill

class IntroCaptionSkill(Skill):
    name: str = "intro_caption"
    description: str = "生成片头字幕文本"
    tags: list[str] = ["字幕", "片头"]

    def __init__(self, channel_name: str = "新闻频道", **data):
        super().__init__(**data)
        self._channel = channel_name

    def execute(self, topic: str = "", **kwargs) -> str:
        return f"欢迎收看{self._channel}，今日关注：{topic}"
