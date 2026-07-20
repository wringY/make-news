"""结构化日志中间件。"""
import logging
import time
from make_news.middleware.base import Middleware, NodeContext

logger = logging.getLogger("make_news")

class LoggingMiddleware(Middleware):
    async def __call__(self, ctx, call_next):
        logger.info(f"enter node={ctx.node_name} trace={ctx.trace_id}")
        start = time.perf_counter()
        try:
            result = await call_next(ctx)
            elapsed = (time.perf_counter() - start) * 1000
            logger.info(f"exit node={ctx.node_name} elapsed_ms={elapsed:.1f}")
            return result
        except Exception as e:
            logger.exception(f"error node={ctx.node_name} err={e}")
            raise
