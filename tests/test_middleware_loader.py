from make_news.orchestration.middleware_loader import build_middleware_chain
from make_news.middleware.logging_mw import LoggingMiddleware
from make_news.middleware.tracing_mw import TracingMiddleware
from make_news.middleware.retry_mw import RetryMiddleware
from make_news.middleware.cache_mw import CacheMiddleware
from make_news.middleware.ratelimit_mw import RateLimitMiddleware


def test_chain_from_config():
    config = {"middleware": {"script": ["logging", "tracing", "retry", "cache"]}}
    chain = build_middleware_chain("script", config)
    assert len(chain) == 4
    assert isinstance(chain[0], LoggingMiddleware)
    assert isinstance(chain[1], TracingMiddleware)
    assert isinstance(chain[2], RetryMiddleware)
    assert isinstance(chain[3], CacheMiddleware)


def test_chain_default_logging_tracing():
    # 节点未配置时默认 [logging, tracing]
    chain = build_middleware_chain("nonexistent", {})
    assert len(chain) == 2
    assert isinstance(chain[0], LoggingMiddleware)
    assert isinstance(chain[1], TracingMiddleware)


def test_chain_injects_tracing_client():
    class FakeClient:
        def start_span(self, name, trace_id="", metadata=None): pass
    config = {"middleware": {"x": ["tracing"]}}
    chain = build_middleware_chain("x", config, tracing_client=FakeClient())
    assert isinstance(chain[0], TracingMiddleware)
    assert chain[0]._client is not None  # 注入了 client


def test_chain_skips_unknown_middleware():
    config = {"middleware": {"x": ["logging", "bogus", "tracing"]}}
    chain = build_middleware_chain("x", config)
    assert len(chain) == 2  # bogus 被跳过
    assert isinstance(chain[0], LoggingMiddleware)
    assert isinstance(chain[1], TracingMiddleware)


def test_chain_ratelimit():
    config = {"middleware": {"assets": ["ratelimit"]}}
    chain = build_middleware_chain("assets", config)
    assert isinstance(chain[0], RateLimitMiddleware)
