import pytest
from make_news.middleware.base import Middleware, NodeContext, with_middleware

class Counter(Middleware):
    def __init__(self):
        self.calls = 0
    async def __call__(self, ctx, call_next):
        self.calls += 1
        return await call_next(ctx)

@pytest.mark.asyncio
async def test_middleware_wraps_node():
    counter = Counter()
    async def node(ctx):
        return {"done": True}
    wrapped = with_middleware(node, [counter])
    result = await wrapped(NodeContext(node_name="x", state={}))
    assert result == {"done": True}
    assert counter.calls == 1

@pytest.mark.asyncio
async def test_middleware_order_outer_to_inner():
    order = []
    class M(Middleware):
        def __init__(self, name): self.name = name
        async def __call__(self, ctx, call_next):
            order.append(f"pre-{self.name}")
            r = await call_next(ctx)
            order.append(f"post-{self.name}")
            return r
    async def node(ctx): return {}
    wrapped = with_middleware(node, [M("A"), M("B")])
    await wrapped(NodeContext(node_name="x", state={}))
    assert order == ["pre-A", "pre-B", "post-B", "post-A"]
