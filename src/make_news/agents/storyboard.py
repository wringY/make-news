import json
import re
from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Storyboard, Shot


class StoryboardAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager):
        self.llm = llm
        self.ctx = ctx_mgr

    async def run(self, state: dict) -> Storyboard:
        ctx = self.ctx.build(
            state,
            required=["script.final"],
            system_prompt="把脚本切分为分镜，每个分镜含解说词和画面描述。输出 JSON 数组：[{index,narration,image_prompt,duration}]",
        )
        out = await self.llm.generate("把脚本切为分镜，输出 JSON 数组。", ctx["messages"])
        shots = self._parse(out)
        if not shots:
            # 兜底：按句子切（state 是 dict 视图，script 也是 dict）
            script = state.get("script") or {}
            text = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
            sentences = [s for s in re.split(r"[。！？]", text) if s.strip()]
            shots = [Shot(index=i, narration=s, image_prompt=s, duration=3.0) for i, s in enumerate(sentences)]
        return Storyboard(shots=shots, pace_score=7.0)

    def _parse(self, text: str) -> list[Shot]:
        try:
            m = re.search(r"\[.*\]", text, re.S)
            if not m:
                return []
            arr = json.loads(m.group())
            return [Shot(**item) for item in arr]
        except Exception:
            return []
