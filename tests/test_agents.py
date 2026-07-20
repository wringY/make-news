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
