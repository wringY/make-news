import pytest
from make_news.middleware.base import NodeContext, with_middleware
from make_news.middleware.tracing_mw import TracingMiddleware
from make_news.observability.langfuse_client import _NoopSpan


class FakeSpan:
    def __init__(self):
        self.ended = False
        self.updates = []
        self.name = ""
    def end(self, **kw): self.ended = True
    def update(self, **kw): self.updates.append(kw)


class FakeClient:
    """记录所有 span 的 fake client。"""
    def __init__(self):
        self.spans = []
    def start_span(self, name, trace_id="", metadata=None):
        s = FakeSpan()
        s.name = name
        self.spans.append({"span": s, "name": name, "trace_id": trace_id, "metadata": metadata})
        return s


@pytest.mark.asyncio
async def test_tracing_with_client_opens_and_ends_span():
    fake = FakeClient()
    async def node(ctx):
        return {"ok": True}
    wrapped = with_middleware(node, [TracingMiddleware(client=fake)])
    await wrapped(NodeContext(node_name="collect", state={}, trace_id="T1"))
    assert len(fake.spans) == 1
    assert fake.spans[0]["name"] == "collect"
    assert fake.spans[0]["trace_id"] == "T1"
    span = fake.spans[0]["span"]
    assert span.ended is True  # finally end
    assert any(u.get("status") == "success" for u in span.updates)


@pytest.mark.asyncio
async def test_tracing_with_client_marks_error_on_exception():
    fake = FakeClient()
    async def node(ctx):
        raise RuntimeError("boom")
    wrapped = with_middleware(node, [TracingMiddleware(client=fake)])
    with pytest.raises(RuntimeError):
        await wrapped(NodeContext(node_name="script", state={}, trace_id="T1"))
    span = fake.spans[0]["span"]
    assert span.ended is True
    assert any(u.get("status") == "error" for u in span.updates)


@pytest.mark.asyncio
async def test_tracing_without_client_degrades_to_phase1():
    """client=None 时不上报，仍生成 trace_id/span_id（第一阶段行为）。"""
    async def node(ctx):
        return {"trace_id": ctx.trace_id, "span_id": ctx.span_id}
    wrapped = with_middleware(node, [TracingMiddleware()])  # client=None
    result = await wrapped(NodeContext(node_name="x", state={}))
    assert result["trace_id"]  # 非空
    assert result["span_id"]


@pytest.mark.asyncio
async def test_tracing_with_noop_client_does_not_raise():
    """无凭证 LangfuseClient 返回 NoopSpan，TracingMiddleware 不分支不抛错。"""
    from make_news.observability.langfuse_client import LangfuseClient
    client = LangfuseClient()  # 无凭证
    async def node(ctx):
        return {"ok": True}
    wrapped = with_middleware(node, [TracingMiddleware(client=client)])
    result = await wrapped(NodeContext(node_name="x", state={}))
    assert result == {"ok": True}
