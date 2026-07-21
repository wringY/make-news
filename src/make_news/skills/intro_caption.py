"""片头字幕 Skill：流程型（LLM 生成字幕文本 + TTS 合成语音）。"""
from make_news.skills.flow import FlowSkill
from make_news.schema import FlowStep


class _ChannelTTS:
    """把 TTSProvider 包装成 FlowSkill tool 接口（generate(text, out_path)）。"""
    def __init__(self, tts):
        self._tts = tts

    async def generate(self, text, out_path):
        return await self._tts.generate(text, out_path)


class IntroCaptionFlowSkill(FlowSkill):
    """片头字幕流程：step1 LLM 生成字幕文本，step2 TTS 合成语音。"""

    def __init__(self, channel_name: str = "新闻频道", llm=None, tts=None, **kw):
        from make_news.schema import FlowStep
        steps = [
            FlowStep(
                name="generate_caption",
                action="llm",
                params={"system": f"你是片头字幕撰写人。为频道【{channel_name}】生成一句片头字幕，包含用户给的主题。直接输出字幕文本。"},
                input_map={"user": "topic"},
                output_key="caption_text",
            ),
            FlowStep(
                name="tts_caption",
                action="tool",
                params={"tool_name": "tts"},
                input_map={"text": "caption_text", "out_path": "audio_out"},
                output_key="audio_path",
            ),
        ]
        tools = {"tts": _ChannelTTS(tts)} if tts is not None else {}
        super().__init__(
            name="intro_caption",
            description="生成片头字幕文本并合成语音",
            steps=steps,
            llm=llm,
            tools=tools,
            tags=["字幕", "片头"],
            **kw,
        )
        self._channel = channel_name
