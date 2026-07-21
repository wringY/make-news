from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Script


class ScriptwriterAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager,
                 suggestions: str = "", registry=None):
        self.llm = llm
        self.ctx = ContextManager() if ctx_mgr is None else ctx_mgr
        self.suggestions = suggestions
        self.registry = registry

    async def run(self, state: dict) -> Script:
        skill_hint = ""
        if self.registry is not None:
            skills = self.registry.discover("撰写新闻播报脚本，把研报改写为口语化播报稿")
            if skills:
                skill_hint = "可用技能：" + "；".join(
                    f"{s.name}:{s.description}" for s in skills
                )
        ctx = self.ctx.build(
            state,
            required=["research.full"],
            optional=["news_item.summary"],
            system_prompt="你是新闻播报脚本撰写人，输出 1-2 分钟口语化播报稿。",
            suggestions=(self.suggestions + ("\n" + skill_hint if skill_hint else "")).strip(),
        )
        out = await self.llm.generate("你是新闻播报脚本撰写人，输出口语化播报稿。", ctx["messages"])
        return Script(draft=out, final=out, versions=[out])
