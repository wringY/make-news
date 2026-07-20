# tests/test_multi_role_reviewer.py
import pytest
from make_news.agents.multi_role_reviewer import MultiRoleReviewer, build_reviewer
from make_news.agents.reviewer import ReviewerAgent
from make_news.providers.llm import StubLLM
from make_news.schema import RoleSpec


ROLES = [
    RoleSpec(name="editor", dimension="新闻价值", focus="角度"),
    RoleSpec(name="copywriter", dimension="节奏", focus="口语化"),
    RoleSpec(name="compliance", dimension="合规", focus="敏感词"),
]
SUM_PROMPT = "汇总三方意见。输出格式：SCORE:数字\nISSUES:问题\nSUGGESTIONS:建议"


@pytest.mark.asyncio
async def test_multi_role_returns_review_result():
    llm = StubLLM()
    mr = MultiRoleReviewer(llm, ROLES, SUM_PROMPT)
    state = {"script": {"final": "某脚本内容"}}
    r = await mr.run(state)
    assert hasattr(r, "score")
    assert 0 <= r.score <= 10


@pytest.mark.asyncio
async def test_build_reviewer_returns_multi_for_script():
    llm = StubLLM()
    rev = build_reviewer("script", llm)
    assert isinstance(rev, MultiRoleReviewer)


@pytest.mark.asyncio
async def test_build_reviewer_returns_single_for_storyboard():
    llm = StubLLM()
    rev = build_reviewer("storyboard", llm)
    assert isinstance(rev, ReviewerAgent)


@pytest.mark.asyncio
async def test_multi_role_fallback_on_all_failures():
    # StubLLM 不会真正失败，这里用一个总是抛异常的 LLM 验证兜底
    class FailLLM(StubLLM):
        async def generate(self, system, user, **kw):
            raise RuntimeError("boom")
    mr = MultiRoleReviewer(FailLLM(), ROLES, SUM_PROMPT)
    state = {"script": {"final": "x"}}
    r = await mr.run(state)
    assert r.score == 7.0  # 兜底分数


@pytest.mark.asyncio
async def test_multi_role_fallback_when_all_roles_fail_but_summary_succeeds():
    """所有角色评审失败但汇总 LLM 成功时，应走兜底 7.0，不解析汇总输出。"""
    class RolesFailSummaryOKLLM(StubLLM):
        def __init__(self):
            super().__init__()
            self.call_count = 0
        async def generate(self, system, user, **kw):
            self.call_count += 1
            # 角色评审（前3次调用）抛异常，汇总（第4次）返回看似正常的分数
            if self.call_count <= 3:
                raise RuntimeError("role boom")
            return "SCORE:9.9\nISSUES:无\nSUGGESTIONS:无"
    mr = MultiRoleReviewer(RolesFailSummaryOKLLM(), ROLES, SUM_PROMPT)
    state = {"script": {"final": "x"}}
    r = await mr.run(state)
    assert r.score == 7.0  # 兜底，不是 9.9
