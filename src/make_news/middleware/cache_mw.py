"""缓存中间件：按 (node_name, inputs 哈希) 缓存结果。"""
import hashlib
import json
import logging
from make_news.middleware.base import Middleware

logger = logging.getLogger("make_news")

class CacheMiddleware(Middleware):
    def __init__(self):
        self._store: dict[str, object] = {}

    def _key(self, ctx):
        payload = json.dumps({"n": ctx.node_name, "i": ctx.inputs}, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()

    async def __call__(self, ctx, call_next):
        key = self._key(ctx)
        if key in self._store:
            logger.info(f"cache hit node={ctx.node_name}")
            return self._store[key]
        result = await call_next(ctx)
        self._store[key] = result
        return result
