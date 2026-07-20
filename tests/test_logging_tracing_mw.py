import pytest, logging, io
from make_news.middleware.base import NodeContext, with_middleware
from make_news.middleware.logging_mw import LoggingMiddleware
from make_news.middleware.tracing_mw import TracingMiddleware

@pytest.mark.asyncio
async def test_logging_emits_entry_and_exit(caplog):
    caplog.set_level(logging.INFO)
    async def node(ctx): return {"ok": 1}
    wrapped = with_middleware(node, [LoggingMiddleware()])
    await wrapped(NodeContext(node_name="script", state={}))
    msgs = " ".join(r.message for r in caplog.records)
    assert "enter" in msgs and "exit" in msgs and "script" in msgs

@pytest.mark.asyncio
async def test_tracing_propagates_trace_id():
    captured = {}
    async def node(ctx):
        captured["trace_id"] = ctx.trace_id
        captured["span_id"] = ctx.span_id
        return {}
    wrapped = with_middleware(node, [TracingMiddleware()])
    await wrapped(NodeContext(node_name="x", state={}, trace_id="T1"))
    assert captured["trace_id"] == "T1"
    assert captured["span_id"]  # 非空
