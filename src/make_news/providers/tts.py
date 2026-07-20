# src/make_news/providers/tts.py
"""TTS Provider 抽象 + EdgeTTS 实现。"""
from abc import ABC, abstractmethod
import os


class TTSProvider(ABC):
    @abstractmethod
    async def generate(self, text: str, out_path: str) -> str: ...


class EdgeTTSProvider(TTSProvider):
    def __init__(self, voice: str = "zh-CN-XiaoxiaoNeural"):
        self.voice = voice

    async def generate(self, text: str, out_path: str) -> str:
        import edge_tts
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        communicate = edge_tts.Communicate(text, self.voice)
        await communicate.save(out_path)
        return out_path


def get_tts(config: dict | None = None) -> TTSProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["tts"]["default_provider"]
    spec = cfg["tts"]["providers"][name]
    if spec["type"] == "edge":
        return EdgeTTSProvider(voice=spec.get("voice", "zh-CN-XiaoxiaoNeural"))
    raise ValueError(f"未知 TTS provider: {name}")
