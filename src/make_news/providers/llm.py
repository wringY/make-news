# src/make_news/providers/llm.py
"""LLM Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
import os


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, system: str, user: str, **kwargs) -> str: ...


class StubLLM(LLMProvider):
    """不联网的桩实现，回显输入用于测试。"""
    async def generate(self, system: str, user: str, **kwargs) -> str:
        return f"[stub][{system}] {user}"


class ClaudeLLM(LLMProvider):
    """Claude 实现，按需懒加载 SDK。"""
    def __init__(self, model: str = "claude-opus-4-8", api_key_env: str = "ANTHROPIC_API_KEY"):
        self.model = model
        self.api_key_env = api_key_env
        self.api_key = os.environ.get(api_key_env, "")

    async def generate(self, system: str, user: str, **kwargs) -> str:
        if not self.api_key:
            raise RuntimeError(f"环境变量 {self.api_key_env} 未设置")
        from anthropic import AsyncAnthropic
        client = AsyncAnthropic(api_key=self.api_key)
        resp = await client.messages.create(
            model=self.model, max_tokens=kwargs.get("max_tokens", 2048),
            system=system, messages=[{"role": "user", "content": user}],
        )
        return resp.content[0].text


def get_llm(config: dict | None = None) -> LLMProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["llm"]["default_provider"]
    spec = cfg["llm"]["providers"][name]
    if spec["type"] == "stub":
        return StubLLM()
    if spec["type"] == "claude":
        return ClaudeLLM(model=spec.get("model", "claude-opus-4-8"), api_key_env=spec.get("api_key_env", "ANTHROPIC_API_KEY"))
    raise ValueError(f"未知 LLM provider: {name}")
