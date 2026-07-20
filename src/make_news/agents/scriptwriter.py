from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Script


class ScriptwriterAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager, suggestions: str = ""):
        self.llm = llm
        self.ctx = ContextManager() if ctx_mgr is None else ctx_mgr
        self.suggestions = suggestions

    async def run(self, state: dict) -> Script:
        ctx = self.ctx.build(
            state,
            required=["research.full"],
            optional=["news_item.summary"],
            system_prompt="你是新闻播报脚本撰写人，输出 1-2 分钟口语化播报稿。",
            suggestions=self.suggestions,
        )
        out = await self.llm.generate("你是新闻播报脚本撰写人，输出口语化播报稿。", ctx["messages"])
        return Script(draft=out, final=out, versions=[out])
