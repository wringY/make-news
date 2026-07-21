"""追踪中间件：生成 trace_id/span_id + 上报 Langfuse span（client 可选）。"""
import uuid
from make_news.middleware.base import Middleware, NodeContext


class TracingMiddleware(Middleware):
    def __init__(self, client=None):
        # client: LangfuseClient 或 None。None 时纯 id 生成（向后兼容第一阶段）。
        self._client = client

    async def __call__(self, ctx, call_next):
        if not ctx.trace_id:
            ctx.trace_id = uuid.uuid4().hex
        if not ctx.span_id:
            ctx.span_id = uuid.uuid4().hex[:8]
        span = self._start_span(ctx) if self._client is not None else None
        try:
            result = await call_next(ctx)
            if span is not None:
                span.update(status="success", metadata={"node": ctx.node_name})
            return result
        except Exception as e:
            if span is not None:
                span.update(status="error", metadata={"node": ctx.node_name, "error": str(e)})
            raise
        finally:
            if span is not None:
                span.end()

    def _start_span(self, ctx):
        return self._client.start_span(
            name=ctx.node_name, trace_id=ctx.trace_id,
            metadata={"span_id": ctx.span_id, "node": ctx.node_name},
        )
