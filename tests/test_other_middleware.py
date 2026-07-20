import pytest
from make_news.middleware.base import NodeContext, with_middleware
from make_news.middleware.ratelimit_mw import RateLimitMiddleware
from make_news.middleware.retry_mw import RetryMiddleware
from make_news.middleware.cache_mw import CacheMiddleware

@pytest.mark.asyncio
async def test_retry_succeeds_after_transient_failure():
    calls = {"n": 0}
    async def node(ctx):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("transient")
        return {"ok": True}
    wrapped = with_middleware(node, [RetryMiddleware(max_retries=3, base_delay=0)])
    r = await wrapped(NodeContext(node_name="x", state={}))
    assert r == {"ok": True} and calls["n"] == 3

@pytest.mark.asyncio
async def test_retry_does_not_retry_non_retryable():
    calls = {"n": 0}
    async def node(ctx):
        calls["n"] += 1
        raise ValueError("non-retryable")
    wrapped = with_middleware(node, [RetryMiddleware(max_retries=3, base_delay=0)])
    with pytest.raises(ValueError):
        await wrapped(NodeContext(node_name="x", state={}))
    assert calls["n"] == 1

@pytest.mark.asyncio
async def test_cache_hits_on_same_input():
    calls = {"n": 0}
    async def node(ctx):
        calls["n"] += 1
        return {"v": ctx.inputs["q"]}
    wrapped = with_middleware(node, [CacheMiddleware()])
    ctx1 = NodeContext(node_name="x", state={}, inputs={"q": "a"})
    ctx2 = NodeContext(node_name="x", state={}, inputs={"q": "a"})
    await wrapped(ctx1)
    await wrapped(ctx2)
    assert calls["n"] == 1

@pytest.mark.asyncio
async def test_ratelimit_passes_under_limit():
    async def node(ctx): return {}
    wrapped = with_middleware(node, [RateLimitMiddleware(rate=100)])
    await wrapped(NodeContext(node_name="x", state={}))
