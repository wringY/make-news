"""按 pipeline.yaml 配置实例化中间件链。"""
from make_news.middleware.base import Middleware
from make_news.middleware.logging_mw import LoggingMiddleware
from make_news.middleware.tracing_mw import TracingMiddleware
from make_news.middleware.retry_mw import RetryMiddleware
from make_news.middleware.cache_mw import CacheMiddleware
from make_news.middleware.ratelimit_mw import RateLimitMiddleware


def build_middleware_chain(node_name: str, config: dict, tracing_client=None) -> list[Middleware]:
    """按 pipeline.yaml 的 middleware.<node> 配置实例化中间件链。

    未配置的节点默认 [logging, tracing]。未知中间件名跳过。
    """
    names = config.get("middleware", {}).get(node_name, ["logging", "tracing"])
    chain: list[Middleware] = []
    for n in names:
        if n == "logging":
            chain.append(LoggingMiddleware())
        elif n == "tracing":
            chain.append(TracingMiddleware(client=tracing_client))
        elif n == "retry":
            chain.append(RetryMiddleware())
        elif n == "cache":
            chain.append(CacheMiddleware())
        elif n == "ratelimit":
            chain.append(RateLimitMiddleware())
        # 未知名称跳过
    return chain
