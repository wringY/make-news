import pytest
from make_news.agents.researcher import ResearcherAgent
from make_news.agents.scriptwriter import ScriptwriterAgent
from make_news.agents.storyboard import StoryboardAgent
from make_news.agents.reviewer import ReviewerAgent
from make_news.providers.llm import StubLLM
from make_news.context.manager import ContextManager
from make_news.orchestration.state import make_initial_state


@pytest.mark.asyncio
async def test_researcher_produces_report():
    agent = ResearcherAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "某重大新闻事件", "http://x")
    report = await agent.run(state)
    assert report.full  # 非空


@pytest.mark.asyncio
async def test_scriptwriter_produces_script():
    agent = ScriptwriterAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "新闻", "http://x")
    state["research"]["full"] = "研报内容"
    script = await agent.run(state)
    assert script.draft  # 非空


@pytest.mark.asyncio
async def test_storyboard_produces_shots():
    agent = StoryboardAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "新闻", "http://x")
    state["script"]["final"] = "脚本内容"
    sb = await agent.run(state)
    assert isinstance(sb.shots, list)


@pytest.mark.asyncio
async def test_reviewer_returns_review_result():
    agent = ReviewerAgent(llm=StubLLM(), stage="script")
    state = make_initial_state("t1", "新闻", "http://x")
    state["script"]["final"] = "脚本"
    r = await agent.run(state)
    assert 0 <= r.score <= 10
    assert isinstance(r.passed, bool)


@pytest.mark.asyncio
async def test_scriptwriter_uses_discovered_skills(tmp_path):
    """注入 registry 时，ScriptwriterAgent 发现 Skill 并把描述加入上下文（不自动执行）。"""
    from make_news.skills.base import SkillRegistry, Skill
    from make_news.memory.store import ChromaMemoryStore
    from make_news.providers.llm import StubLLM

    class FakeSkill(Skill):
        name: str = "oral_rewrite"
        description: str = "把书面文本改写为播报口语"
        def execute(self, **kw):
            return None

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    reg = SkillRegistry(store=store)
    reg.register(FakeSkill())

    state = make_initial_state("t1", "新闻", "http://x")
    state["research"]["full"] = "研报内容"
    # 用一个能记录 system/user 的 LLM 验证 skill_hint 进了上下文
    captured = {"user": ""}

    class CaptureLLM(StubLLM):
        async def generate(self, system, user, **kw):
            captured["user"] = user
            captured["system"] = system
            return "脚本"
    agent = ScriptwriterAgent(llm=CaptureLLM(), ctx_mgr=ContextManager(), registry=reg)
    await agent.run(state)
    # skill 描述应出现在传给 LLM 的上下文里
    assert "oral_rewrite" in captured["user"] or "oral_rewrite" in captured.get("system", "")


@pytest.mark.asyncio
async def test_scriptwriter_without_registry_unchanged():
    """不注入 registry 时行为不变（向后兼容）。"""
    state = make_initial_state("t1", "新闻", "http://x")
    state["research"]["full"] = "研报内容"
    agent = ScriptwriterAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    script = await agent.run(state)
    assert script.draft  # 与原 test_scriptwriter_produces_script 行为一致
