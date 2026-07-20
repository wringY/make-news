"""中间件洋葱协议。"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable


@dataclass
class NodeContext:
    node_name: str
    state: dict
    inputs: dict = field(default_factory=dict)
    trace_id: str = ""
    span_id: str = ""


NodeResult = Any
NodeFunc = Callable[[NodeContext], Awaitable[NodeResult]]


class Middleware(ABC):
    @abstractmethod
    async def __call__(self, ctx: NodeContext, call_next: Callable[[NodeContext], Awaitable[NodeResult]]) -> NodeResult:
        ...


def with_middleware(node: NodeFunc, middlewares: list[Middleware]) -> NodeFunc:
    """把节点包成洋葱：middlewares[0] 最外层。"""
    async def wrapped(ctx: NodeContext) -> NodeResult:
        async def make_next(idx: int):
            if idx >= len(middlewares):
                return await node(ctx)
            mw = middlewares[idx]
            async def next_fn(c):
                return await make_next(idx + 1)
            return await mw(ctx, next_fn)
        return await make_next(0)
    return wrapped
