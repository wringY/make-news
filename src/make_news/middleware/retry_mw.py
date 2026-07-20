"""重试中间件：瞬时错误指数退避。"""
import asyncio
import logging
from make_news.middleware.base import Middleware

logger = logging.getLogger("make_news")

_RETRYABLE = (ConnectionError, TimeoutError)

class RetryMiddleware(Middleware):
    def __init__(self, max_retries: int = 3, base_delay: float = 0.5):
        self.max_retries = max_retries
        self.base_delay = base_delay

    async def __call__(self, ctx, call_next):
        attempt = 0
        while True:
            try:
                return await call_next(ctx)
            except _RETRYABLE as e:
                attempt += 1
                if attempt > self.max_retries:
                    raise
                delay = self.base_delay * (2 ** (attempt - 1))
                logger.warning(f"retry node={ctx.node_name} attempt={attempt} delay={delay} err={e}")
                await asyncio.sleep(delay)
            except Exception:
                raise
