# 第三阶段子项目2：外部追踪（Langfuse）— 设计文档

- **日期**：2026-07-21
- **状态**：已确认（待用户审阅）
- **定位**：第三阶段（扩展能力与规模）的第二个子项目。把追踪中间件升级为可上报 Langfuse 外部平台，同时让中间件真正接入主图节点（解决第一阶段遗留 follow-up）。

---

## 1. 概述

### 1.1 目标

第一阶段 TracingMiddleware 只生成 trace_id/span_id 挂在 NodeContext 上，不实际上报到外部系统，且中间件未接入主图真实链路。本子项目：
- 引入 Langfuse SDK，封装凭证可选的客户端（无凭证降级 no-op）。
- 升级 TracingMiddleware，开/关 Langfuse span 上报节点执行。
- 把中间件按 pipeline.yaml 配置真正包裹主图节点，全链路可观测。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| Langfuse 依赖方式 | A：SDK 接入 + 凭证可选 + 无凭证降级 no-op |
| 追踪上报接入点 | A：改造 TracingMiddleware 上报 span |
| 中间件接入主图方式 | A：节点执行器包装（with_middleware），配置驱动 |
| 整体方案 | A：追踪中间件升级 + 接入主图配套做 |

### 1.3 不在本子项目范围

- 子图内部节点（execute/review/increment/archive）包裹中间件（粒度到主图节点已够，留后续）
- Langfuse 的 score/evaluation 上报（只做 trace/span，YAGNI）
- 本地 mock Langfuse 服务（无凭证降级 + fake client 已够验证）
- OpenTelemetry 适配（Langfuse SDK 已够，YAGNI）
- 第三阶段其余子项（第三方审核、分布式执行）各自独立 spec

### 1.4 与前阶段的关系

- 复用第一阶段 `Middleware` 协议、`with_middleware`、`NodeContext`、`TracingMiddleware`/`LoggingMiddleware`。
- 复用第一阶段 `pipeline.yaml` 的 `middleware` 段（已声明每节点挂载，本子项目真正用起来）。
- `TracingMiddleware(client=None)` 默认 None 退化为第一阶段行为——现有测试不变。
- `build_main_graph` 签名不变，中间件包装是内部实现。

---

## 2. 模块 1：Langfuse 客户端抽象

### 2.1 LangfuseClient 封装

新建 `src/make_news/observability/langfuse_client.py`：

```python
class LangfuseClient:
    """Langfuse 客户端封装。凭证可选，无凭证降级 no-op。"""
    def __init__(self, public_key=None, secret_key=None, host=None):
        self._enabled = bool(public_key and secret_key and host)
        self._client = None
        if self._enabled:
            from langfuse import Langfuse
            self._client = Langfuse(public_key=public_key, secret_key=secret_key, host=host)

    @classmethod
    def from_env(cls) -> "LangfuseClient":
        import os
        return cls(
            public_key=os.environ.get("LANGFUSE_PUBLIC_KEY"),
            secret_key=os.environ.get("LANGFUSE_SECRET_KEY"),
            host=os.environ.get("LANGFUSE_HOST"),
        )

    def start_span(self, name: str, trace_id: str = "", metadata: dict | None = None):
        """开一个 span。无凭证时返回 NoopSpan。"""
        if not self._enabled:
            return _NoopSpan()
        return self._client.span(name=name, trace_id=trace_id, metadata=metadata or {})


class _NoopSpan:
    """无凭证降级时的空 span，所有方法 no-op。"""
    def end(self, **kw): ...
    def update(self, **kw): ...
```

- `from_env` 从环境变量读凭证，缺任意一个则 `_enabled=False`，`start_span` 返回 `_NoopSpan`。
- `_NoopSpan` 实现 `end`/`update` no-op，调用方代码不分支（统一 `span.end()`）。
- Langfuse SDK 在 `__init__` 内懒加载，无凭证时不导入。

### 2.2 配置与依赖

- `pyproject.toml` 加 `langfuse` 到可选依赖 `[project.optional-dependencies] obs = ["langfuse>=2.0"]`（非主依赖）。
- 凭证走环境变量（`LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_HOST`），不进配置文件以免泄露。
- 生产启用：`pip install -e ".[obs]"` + 配三个环境变量。

---

## 3. 模块 2：TracingMiddleware 升级

### 3.1 改造后的 TracingMiddleware

```python
class TracingMiddleware(Middleware):
    def __init__(self, client: LangfuseClient | None = None):
        self._client = client  # None 时纯 id 生成（向后兼容第一阶段行为）

    async def __call__(self, ctx, call_next):
        if not ctx.trace_id:
            ctx.trace_id = uuid.uuid4().hex
        if not ctx.span_id:
            ctx.span_id = uuid.uuid4().hex[:8]
        span = self._start_span(ctx) if self._client is not None else None
        try:
            result = await call_next(ctx)
            if span is not None:
                span.update(status="success", metadata={"node": ctx.node_name})
            return result
        except Exception as e:
            if span is not None:
                span.update(status="error", metadata={"node": ctx.node_name, "error": str(e)})
            raise
        finally:
            if span is not None:
                span.end()

    def _start_span(self, ctx):
        return self._client.start_span(
            name=ctx.node_name, trace_id=ctx.trace_id,
            metadata={"span_id": ctx.span_id, "node": ctx.node_name},
        )
```

- `client=None`（默认）退化为第一阶段行为（只生成 id 不上报）——向后兼容。
- `client` 注入时开 span，成功/失败 update 状态，finally 结束。
- span 是 `_NoopSpan` 或真实 Langfuse span，调用方统一 `update`/`end`，不分支。
- 异常时 span 标 error 再 raise，不影响异常传播。

### 3.2 与 LoggingMiddleware 的关系

- LoggingMiddleware 记本地结构化日志（不变），TracingMiddleware 上报 Langfuse span。两者正交，可同时挂在节点上。
- 本地日志是开发期可观测、Langfuse 是生产期跨任务可观测，互补。

---

## 4. 模块 3：中间件接入主图

### 4.1 配置驱动挂载

pipeline.yaml 已有 `middleware` 段。新增中间件工厂 `src/make_news/orchestration/middleware_loader.py`：

```python
def build_middleware_chain(node_name: str, config: dict, tracing_client=None) -> list[Middleware]:
    """按 pipeline.yaml 的 middleware.<node> 配置实例化中间件链。"""
    names = config.get("middleware", {}).get(node_name, ["logging", "tracing"])
    chain = []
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
    return chain
```

- `tracing_client` 注入到 TracingMiddleware（来自 `LangfuseClient.from_env()`）。
- 默认 `[logging, tracing]`，未配置的节点也有基础可观测性。
- 未知中间件名跳过不报错。

### 4.2 节点执行器包装

在 `build_main_graph` 中用 `with_middleware` 包裹节点：

```python
def _wrap_node(node_name, node_func, config, tracing_client):
    chain = build_middleware_chain(node_name, config, tracing_client)
    return with_middleware(node_func, chain)

# build_main_graph 内：
tracing_client = LangfuseClient.from_env()
app_config = Config.pipeline()
graph.add_node("collect", _wrap_node("collect", collect_node, app_config, tracing_client))
# ... 其余节点同样包装
```

- 每个主图节点经 `with_middleware` 包裹，中间件链按配置挂载。
- `tracing_client` 在 build_main_graph 时创建一次，所有节点共享（同一 trace 贯穿）。

### 4.3 子图内部节点

本子项目只包裹主图节点（collect/research/script/storyboard/assets/compose/review）。子图内部三段式节点暂不包裹中间件——粒度到主图节点已足够可观测，子图内部包裹需改造 subgraphs.py，留后续。

---

## 5. 文件结构（本子项目新增/修改）

```
src/make_news/
├── observability/               # 新模块
│   ├── __init__.py
│   └── langfuse_client.py       # LangfuseClient + NoopSpan
├── middleware/
│   └── tracing_mw.py            # 改造：加 client 参数，开/关 span 上报
├── orchestration/
│   ├── middleware_loader.py     # 新：build_middleware_chain
│   └── main_graph.py            # 改造：with_middleware 包裹节点 + tracing_client
└── pyproject.toml               # 加 langfuse 可选依赖 [obs]
tests/
├── test_langfuse_client.py      # 新
├── test_tracing_mw.py           # 新（Langfuse 上报 + 向后兼容）
├── test_middleware_loader.py    # 新
└── test_logging_tracing_mw.py   # 回归（现有 TracingMiddleware() 无 client 行为不变）
```

---

## 6. 数据流全景

```
run_pipeline
  → build_main_graph: LangfuseClient.from_env()（无凭证→Noop）
  → 每个主图节点经 with_middleware([Logging, Tracing(client), ...]) 包裹
    → Logging 记本地日志
    → Tracing 生成 trace_id + 开 Langfuse span（Noop 或真实）
      → 节点执行
    → Tracing span update(end) + Logging log exit
  → 全链路 trace_id 贯穿，Langfuse 可视化（生产）
```

---

## 7. 测试策略

- **LangfuseClient**：无凭证 `start_span` 返回 NoopSpan、end/update 不抛；有凭证用 fake `_client` 验证 start_span 调用参数（name/trace_id/metadata）；SDK 懒加载（无凭证不 import langfuse）。
- **TracingMiddleware**：client=None 退化（trace_id 生成、不上报，现有测试通过）；client 注入时开 span、成功 update(status=success)、异常 update(status=error) 后 raise、finally end；用 fake client 验证 span 调用序列。
- **build_middleware_chain**：按配置返回正确链；未知名跳过；默认 [logging, tracing]；tracing_client 注入到 TracingMiddleware。
- **主图节点包装**：节点被中间件包裹（fake middleware 验证调用顺序）；端到端 run_pipeline 不受影响；注入 fake LangfuseClient 验证 run_pipeline 后收到各节点 span 且 trace_id 一致。
- **回归**：第一/二/三阶段子项目1 全部 105 测试保持通过。

---

## 8. 向后兼容

- `LangfuseClient.from_env()` 无凭证时 `_enabled=False`，`start_span` 返回 `_NoopSpan`。
- `TracingMiddleware(client=None)` 默认 None 退化为第一阶段行为——现有 `test_logging_tracing_mw.py` 不变。
- `build_main_graph` 签名不变，中间件包装是内部实现。
- 无 `middleware` 配置时默认 `[logging, tracing]`。
- `langfuse` 作为可选依赖 `.[obs]`，无凭证/未安装时 SDK 不导入。

---

## 9. 待实现计划细化

- `LangfuseClient` 的 fake client 测试构造（验证 start_span 参数）
- `TracingMiddleware` 的 span 调用序列断言（update/finally end 顺序）
- `build_main_graph` 改造中如何对每个节点应用 `_wrap_node` 而不破坏现有节点定义
- 注入 fake LangfuseClient 的端到端测试（run_pipeline 后验证 span 收集）
- `pyproject.toml` 可选依赖声明

这些在 `writing-plans` 阶段的实现计划中细化。
