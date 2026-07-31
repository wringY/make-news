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


def get_llm(config: dict | None = None, channel: str | None = None) -> LLMProvider:
    """选型 LLM provider。

    channel 优先于 config：channel 给定时用 Config.pipeline(channel) 读合并配置的
    llm.provider（频道级模型选择，覆盖 models.yaml 的 default_provider）；否则用
    config 或 Config.models()（向后兼容）。

    合并配置的 llm 结构（见 channels.yaml default 段 llm: provider: <name>）：
    - llm.provider: 频道覆盖的 provider 名（优先于 default_provider）
    - llm.default_provider: models.yaml 全局默认（无覆盖时回退）
    - llm.providers: provider spec 字典；频道配置若不提供则回退到 models.yaml
    """
    from make_news.config import Config
    if channel is not None:
        cfg = Config.pipeline(channel)
    else:
        cfg = config or Config.models()
    llm_cfg = cfg.get("llm") or {}
    models_cfg = Config.models().get("llm", {})
    # 频道覆盖优先（llm.provider）；无覆盖时回退 models.yaml 的 default_provider
    name = llm_cfg.get("provider") or llm_cfg.get("default_provider") or models_cfg.get("default_provider")
    if name is None:
        raise ValueError("llm 配置缺失 provider/default_provider")
    # providers spec 优先频道自带，否则回退 models.yaml（spec 集中维护）
    providers = llm_cfg.get("providers") or models_cfg.get("providers", {})
    spec = providers[name]
    if spec["type"] == "stub":
        return StubLLM()
    if spec["type"] == "claude":
        return ClaudeLLM(model=spec.get("model", "claude-opus-4-8"), api_key_env=spec.get("api_key_env", "ANTHROPIC_API_KEY"))
    raise ValueError(f"未知 LLM provider: {name}")
