# src/make_news/observability/langfuse_client.py
"""Langfuse 客户端封装。凭证可选，无凭证降级 no-op。"""
import os


class _NoopSpan:
    """无凭证降级时的空 span，所有方法 no-op。"""
    def end(self, **kw): ...
    def update(self, **kw): ...


class LangfuseClient:
    def __init__(self, public_key=None, secret_key=None, host=None):
        self._enabled = bool(public_key and secret_key and host)
        self._public_key = public_key
        self._secret_key = secret_key
        self._host = host
        # SDK 懒加载：真实 Langfuse 客户端在首次 start_span 时才构造，
        # 避免无凭证或无 langfuse 包时在 __init__ 阶段报错，
        # 也允许测试通过直接覆盖 _client 注入 fake。
        self._client = None

    @classmethod
    def from_env(cls) -> "LangfuseClient":
        return cls(
            public_key=os.environ.get("LANGFUSE_PUBLIC_KEY"),
            secret_key=os.environ.get("LANGFUSE_SECRET_KEY"),
            host=os.environ.get("LANGFUSE_HOST"),
        )

    def _ensure_client(self):
        """懒加载真实 Langfuse SDK 客户端。"""
        if self._client is None:
            from langfuse import Langfuse
            self._client = Langfuse(
                public_key=self._public_key,
                secret_key=self._secret_key,
                host=self._host,
            )
        return self._client

    def start_span(self, name: str, trace_id: str = "", metadata: dict | None = None):
        """开一个 span。无凭证时返回 NoopSpan。"""
        if not self._enabled:
            return _NoopSpan()
        return self._ensure_client().span(name=name, trace_id=trace_id, metadata=metadata or {})
