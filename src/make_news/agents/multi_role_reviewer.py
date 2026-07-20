# src/make_news/agents/multi_role_reviewer.py
"""多角色讨论评审：三方并行 → 汇总 Agent 综合。"""
import asyncio
from make_news.providers.llm import LLMProvider
from make_news.reflection.review_parser import parse_review
from make_news.schema import RoleSpec, ReviewResult


class MultiRoleReviewer:
    def __init__(self, llm: LLMProvider, roles: list[RoleSpec], summarize_prompt: str):
        self.llm = llm
        self.roles = roles
        self.summarize_prompt = summarize_prompt

    async def _role_review(self, role: RoleSpec, target: str) -> str | None:
        system = (f"你是脚本评审中的【{role.name}】角色，负责{role.dimension}。"
                  f"关注：{role.focus}。给该维度0-10分并指出问题。")
        try:
            return await self.llm.generate(system, target[:1500])
        except Exception:
            # 失败返回 None，由 run 统一兜底，避免失败标记混入汇总文本被误解析
            return None

    async def run(self, state: dict) -> ReviewResult:
        script = state.get("script")
        target = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
        # 1. 并行角色评审
        opinions = await asyncio.gather(*[self._role_review(r, target) for r in self.roles])
        # 混合兜底：若所有角色评审都失败，直接返回兜底，不调汇总（避免解析含失败标记的汇总输出）
        opinions_clean = [o for o in opinions if o is not None]
        if not opinions_clean:
            return ReviewResult(score=7.0, passed=False, issues=[],
                                suggestions="所有角色评审均失败，兜底评分")
        # 2. 汇总
        combined = "\n\n".join(f"=== {r.name} ({r.dimension}) ===\n{o}"
                               for r, o in zip(self.roles, opinions) if o is not None)
        try:
            summary = await self.llm.generate(self.summarize_prompt, combined)
            return parse_review(summary, "script")
        except Exception:
            # 全部失败兜底
            return ReviewResult(score=7.0, passed=False, issues=[], suggestions="")


def build_reviewer(stage: str, llm: LLMProvider, config: dict | None = None):
    """按配置选择单评审员或多角色评审器。无配置时退化为单评审员。"""
    from make_news.config import Config
    from make_news.agents.reviewer import ReviewerAgent
    cfg = config or Config.pipeline()
    reflection = cfg.get("reflection", {})
    mr = reflection.get("multi_role", {}).get(stage, {})
    if mr.get("enabled"):
        roles = [RoleSpec(**r) for r in mr["roles"]]
        return MultiRoleReviewer(llm, roles, mr["summarize_prompt"])
    return ReviewerAgent(llm, stage)
