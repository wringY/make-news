import pytest
from make_news.observability.langfuse_client import LangfuseClient, _NoopSpan


def test_no_credentials_returns_noop_span():
    client = LangfuseClient()  # 无凭证
    span = client.start_span(name="node1", trace_id="t1")
    assert isinstance(span, _NoopSpan)
    # no-op 方法不抛错
    span.update(status="success")
    span.end()


def test_from_env_no_credentials_disabled():
    # 确保环境变量未设置（测试环境应无）
    import os
    for k in ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"]:
        os.environ.pop(k, None)
    client = LangfuseClient.from_env()
    assert client._enabled is False
    assert isinstance(client.start_span(name="x"), _NoopSpan)


def test_with_credentials_uses_real_client():
    """有凭证时通过 fake 验证 start_span 调用真实 _client。"""
    class FakeSpan:
        def __init__(self):
            self.ended = False
            self.updates = []
        def end(self, **kw): self.ended = True
        def update(self, **kw): self.updates.append(kw)

    class FakeLangfuse:
        def __init__(self, **kw):
            self.init_kwargs = kw
            self.spans = []
        def span(self, name=None, trace_id=None, metadata=None):
            s = FakeSpan()
            self.spans.append({"span": s, "name": name, "trace_id": trace_id, "metadata": metadata})
            return s

    fake = FakeLangfuse()
    client = LangfuseClient(public_key="pk", secret_key="sk", host="http://x")
    client._client = fake  # 注入 fake 替代真实 SDK
    span = client.start_span(name="collect", trace_id="t1", metadata={"node": "collect"})
    assert client._enabled is True
    assert fake.spans[0]["name"] == "collect"
    assert fake.spans[0]["trace_id"] == "t1"
    assert fake.spans[0]["metadata"] == {"node": "collect"}
    span.update(status="success")
    span.end()
    assert span.ended is True
    assert span.updates == [{"status": "success"}]


def test_partial_credentials_disabled():
    # 只有一个凭证项应 disabled
    client = LangfuseClient(public_key="pk")  # 缺 secret_key 和 host
    assert client._enabled is False
    assert isinstance(client.start_span(name="x"), _NoopSpan)
