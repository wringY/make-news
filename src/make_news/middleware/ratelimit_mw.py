"""限流中间件：简单令牌桶（每秒 rate 个）。"""
import time
import logging
from make_news.middleware.base import Middleware

logger = logging.getLogger("make_news")

class RateLimitMiddleware(Middleware):
    def __init__(self, rate: float = 5.0):
        self.rate = rate
        self.capacity = rate
        self.tokens = rate
        self.last = time.monotonic()

    async def __call__(self, ctx, call_next):
        now = time.monotonic()
        elapsed = now - self.last
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.last = now
        if self.tokens < 1:
            raise RuntimeError(f"rate limit exceeded for node={ctx.node_name}")
        self.tokens -= 1
        return await call_next(ctx)
