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

    async def _role_review(self, role: RoleSpec, target: str) -> str:
        system = (f"你是脚本评审中的【{role.name}】角色，负责{role.dimension}。"
                  f"关注：{role.focus}。给该维度0-10分并指出问题。")
        try:
            return await self.llm.generate(system, target[:1500])
        except Exception as e:
            return f"[{role.name}评审失败: {e}]"

    async def run(self, state: dict) -> ReviewResult:
        script = state.get("script")
        target = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
        # 1. 并行角色评审
        opinions = await asyncio.gather(*[self._role_review(r, target) for r in self.roles])
        # 2. 汇总
        combined = "\n\n".join(f"=== {r.name} ({r.dimension}) ===\n{o}" for r, o in zip(self.roles, opinions))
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
