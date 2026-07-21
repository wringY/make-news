import pytest
from make_news.schema import FlowStep


def test_flow_step_minimal():
    s = FlowStep(name="gen", action="llm", output_key="text")
    assert s.name == "gen"
    assert s.action == "llm"
    assert s.output_key == "text"
    assert s.params == {}
    assert s.input_map == {}


def test_flow_step_full_fields():
    s = FlowStep(
        name="tts",
        action="tool",
        params={"tool_name": "tts"},
        input_map={"text": "caption_text"},
        output_key="audio_path",
    )
    assert s.params["tool_name"] == "tts"
    assert s.input_map["text"] == "caption_text"


def test_flow_step_invalid_action():
    with pytest.raises(Exception):
        FlowStep(name="x", action="bogus", output_key="y")
