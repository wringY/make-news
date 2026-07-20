"""追踪中间件：确保 trace_id/span_id 存在。"""
import uuid
from make_news.middleware.base import Middleware, NodeContext

class TracingMiddleware(Middleware):
    async def __call__(self, ctx, call_next):
        if not ctx.trace_id:
            ctx.trace_id = uuid.uuid4().hex
        if not ctx.span_id:
            ctx.span_id = uuid.uuid4().hex[:8]
        return await call_next(ctx)
