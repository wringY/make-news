import pytest
from make_news.skills.flow import FlowSkill
from make_news.schema import FlowStep
from make_news.providers.llm import StubLLM


class FakeTTS:
    async def generate(self, text, out_path):
        import os
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(b"\x00")
        return out_path


def test_flow_skill_runs_steps_in_order():
    steps = [
        FlowStep(name="gen", action="llm", params={"system": "生成字幕"},
                 input_map={"user": "topic"}, output_key="caption_text"),
        FlowStep(name="tts", action="tool", params={"tool_name": "tts"},
                 input_map={"text": "caption_text", "out_path": "audio_out"},
                 output_key="audio_path"),
    ]
    skill = FlowSkill(name="intro", description="片头", steps=steps,
                      llm=StubLLM(), tools={"tts": FakeTTS()})
    import asyncio
    ctx = asyncio.run(
        skill.execute(topic="今日要闻", audio_out="/tmp/test_intro.mp3")
    )
    assert "caption_text" in ctx
    assert "audio_path" in ctx
    assert "今日要闻" in ctx["caption_text"]  # StubLLM 回显 user 输入


def test_flow_skill_input_map_resolves_from_prior_step():
    steps = [
        FlowStep(name="gen", action="llm", params={"system": "s"},
                 input_map={"user": "topic"}, output_key="text"),
        FlowStep(name="echo", action="llm", params={"system": "s2"},
                 input_map={"user": "text"}, output_key="text2"),
    ]
    skill = FlowSkill(name="chain", description="链式", steps=steps, llm=StubLLM())
    import asyncio
    ctx = asyncio.run(skill.execute(topic="hello"))
    # step2 的 user 取自 step1 的输出 text
    assert "hello" in ctx["text2"]


def test_flow_skill_step_failure_raises():
    class FailLLM(StubLLM):
        async def generate(self, system, user, **kw):
            raise RuntimeError("boom")
    steps = [FlowStep(name="gen", action="llm", params={"system": "s"},
                      input_map={"user": "topic"}, output_key="text")]
    skill = FlowSkill(name="fail", description="f", steps=steps, llm=FailLLM())
    import asyncio
    with pytest.raises(RuntimeError):
        asyncio.run(skill.execute(topic="x"))


def test_flow_skill_action_skill_calls_registry():
    """action=skill 调用已注册 Skill。"""
    from make_news.skills.base import SkillRegistry
    from make_news.skills.base import Skill

    class EchoSkill(Skill):
        name: str = "echo"
        description: str = "回显"
        def execute(self, text="", **kw):
            return f"echo:{text}"

    reg = SkillRegistry()
    reg.register(EchoSkill())
    steps = [FlowStep(name="call", action="skill", params={"skill_name": "echo"},
                      input_map={"text": "topic"}, output_key="echoed")]
    skill = FlowSkill(name="caller", description="c", steps=steps, llm=StubLLM(), registry=reg)
    import asyncio
    ctx = asyncio.run(skill.execute(topic="hi"))
    assert ctx["echoed"] == "echo:hi"
