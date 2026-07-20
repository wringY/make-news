from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import ResearchReport


class ResearcherAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager):
        self.llm = llm
        self.ctx = ctx_mgr

    async def run(self, state: dict) -> ResearchReport:
        ctx = self.ctx.build(
            state,
            required=["news_item.raw"],
            optional=[],
            system_prompt="你是新闻研报分析师，输出结构化研报：摘要 + 关键要点。",
        )
        out = await self.llm.generate("你是新闻研报分析师，输出摘要和关键要点。", ctx["messages"])
        return ResearchReport(full=out, summary=out[:200], key_points=[out[:80]])
