import re
from make_news.providers.llm import LLMProvider
from make_news.schema import ReviewResult, Issue, Script


class ReviewerAgent:
    def __init__(self, llm: LLMProvider, stage: str):
        self.llm = llm
        self.stage = stage

    async def run(self, state: dict) -> ReviewResult:
        target = self._get_target(state)
        system = f"你是{self.stage}环节的评审。给0-10分，指出问题。输出格式：SCORE:数字\nISSUES:问题列表"
        out = await self.llm.generate(system, str(target)[:2000])
        return self._parse(out)

    def _get_target(self, state: dict) -> str:
        if self.stage == "script":
            script = state.get("script")
            if not script:
                return ""
            # state 是 dict 视图：script 也是 dict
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

    def _parse(self, text: str) -> ReviewResult:
        m = re.search(r"SCORE:\s*([0-9.]+)", text)
        score = float(m.group(1)) if m else 7.0
        from make_news.config import Config
        threshold = Config.pipeline().get("reflection", {}).get("thresholds", {}).get(self.stage, 7.0)
        issues = []
        im = re.search(r"ISSUES:\s*(.*)", text, re.S)
        if im and im.group(1).strip():
            issues.append(Issue(location=self.stage, severity="medium", description=im.group(1).strip()[:200]))
        return ReviewResult(score=score, passed=score >= threshold, issues=issues, suggestions=im.group(1).strip()[:300] if im else "")
