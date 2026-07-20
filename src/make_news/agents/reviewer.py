from make_news.providers.llm import LLMProvider
from make_news.reflection.review_parser import parse_review
from make_news.schema import ReviewResult


class ReviewerAgent:
    def __init__(self, llm: LLMProvider, stage: str):
        self.llm = llm
        self.stage = stage

    async def run(self, state: dict) -> ReviewResult:
        target = self._get_target(state)
        system = (f"你是{self.stage}环节的评审。给0-10分，指出问题。"
                  f"输出格式：SCORE:数字\nISSUES:问题列表\nSUGGESTIONS:修改建议")
        out = await self.llm.generate(system, str(target)[:2000])
        return parse_review(out, self.stage)

    def _get_target(self, state: dict) -> str:
        if self.stage == "script":
            script = state.get("script")
            if not script:
                return ""
            if isinstance(script, dict):
                return script.get("final", "")
            return getattr(script, "final", "")
        if self.stage == "storyboard":
            sb = state.get("storyboard")
            if not sb:
                return ""
            if isinstance(sb, dict):
                return str(sb.get("shots", []))
            return str(sb.shots)
        if self.stage == "assets":
            return str(state.get("assets"))
        return str(state)
