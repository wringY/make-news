# 第三阶段子项目2：外部追踪（Langfuse）+ 中间件接入主图 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 TracingMiddleware 升级为可上报 Langfuse 外部追踪平台（凭证可选降级 no-op），并把中间件按 pipeline.yaml 配置真正接入主图节点，全链路可观测。

**Architecture:** 新增 LangfuseClient 封装（凭证可选 + NoopSpan + SDK 懒加载）；改造 TracingMiddleware 加 client 参数开/关 span；新增 build_middleware_chain 配置驱动挂载 + build_main_graph 用 with_middleware 包裹 7 个主图节点。向后兼容：client=None/store 未装 langfuse 退化，现有 105 测试不破。

**Tech Stack:** Python 3.11+、langfuse（可选依赖）、pydantic v2、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- langfuse 作为可选依赖（`[project.optional-dependencies] obs = ["langfuse>=2.0"]`），不强制安装；无凭证/未安装时 SDK 不导入
- 凭证走环境变量（`LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_HOST`），不进配置文件
- state 是 dict 视图契约（Task 12 确立）
- 中间件协议：`Middleware.__call__(ctx, call_next)` 洋葱模型，`with_middleware(node, chain)` 包裹（第一阶段确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段子项目1 全部 105 测试须保持通过；`TracingMiddleware(client=None)` 退化第一阶段行为；`build_main_graph` 签名不变
- 本子项目只包裹主图节点（collect/research/script/storyboard/assets/compose/review），子图内部节点不包裹

---

## File Structure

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
├── test_tracing_mw_langfuse.py  # 新（Langfuse 上报 + 向后兼容）
├── test_middleware_loader.py    # 新
└── (现有 test_logging_tracing_mw.py 回归)
```

---

## Task 1: LangfuseClient 与 NoopSpan

**Files:**
- Create: `src/make_news/observability/__init__.py`（空）
- Create: `src/make_news/observability/langfuse_client.py`
- Modify: `pyproject.toml`（加可选依赖 obs）
- Test: `tests/test_langfuse_client.py`

**Interfaces:**
- Consumes: 无（SDK 懒加载）
- Produces: `LangfuseClient(public_key=None, secret_key=None, host=None)`、`LangfuseClient.from_env() -> LangfuseClient`、`start_span(name, trace_id="", metadata=None) -> span`、`_NoopSpan`（end/update no-op）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_langfuse_client.py
import pytest
from make_news.observability.langfuse_client import LangfuseClient, _NoopSpan


def test_no_credentials_returns_noop_span():
    client = LangfuseClient()  # 无凭证
    span = client.start_span(name="node1", trace_id="t1")
    assert isinstance(span, _NoopSpan)
    # no-op 方法不抛错
    span.update(status="success")
    span.end()


def test_from_env_no_credentials_disabled():
    # 确保环境变量未设置（测试环境应无）
    import os
    for k in ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"]:
        os.environ.pop(k, None)
    client = LangfuseClient.from_env()
    assert client._enabled is False
    assert isinstance(client.start_span(name="x"), _NoopSpan)


def test_with_credentials_uses_real_client():
    """有凭证时通过 fake 验证 start_span 调用真实 _client。"""
    class FakeSpan:
        def __init__(self):
            self.ended = False
            self.updates = []
        def end(self, **kw): self.ended = True
        def update(self, **kw): self.updates.append(kw)

    class FakeLangfuse:
        def __init__(self, **kw):
            self.init_kwargs = kw
            self.spans = []
        def span(self, name=None, trace_id=None, metadata=None):
            s = FakeSpan()
            self.spans.append({"span": s, "name": name, "trace_id": trace_id, "metadata": metadata})
            return s

    fake = FakeLangfuse()
    client = LangfuseClient(public_key="pk", secret_key="sk", host="http://x")
    client._client = fake  # 注入 fake 替代真实 SDK
    span = client.start_span(name="collect", trace_id="t1", metadata={"node": "collect"})
    assert client._enabled is True
    assert fake.spans[0]["name"] == "collect"
    assert fake.spans[0]["trace_id"] == "t1"
    assert fake.spans[0]["metadata"] == {"node": "collect"}
    span.update(status="success")
    span.end()
    assert span.ended is True
    assert span.updates == [{"status": "success"}]


def test_partial_credentials_disabled():
    # 只有一个凭证项应 disabled
    client = LangfuseClient(public_key="pk")  # 缺 secret_key 和 host
    assert client._enabled is False
    assert isinstance(client.start_span(name="x"), _NoopSpan)
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_langfuse_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.observability'`

- [ ] **Step 3: 创建 __init__.py**

`src/make_news/observability/__init__.py` 内容：`"""外部可观测性：Langfuse 追踪接入。"""`

- [ ] **Step 4: 实现 langfuse_client.py**

```python
# src/make_news/observability/langfuse_client.py
"""Langfuse 客户端封装。凭证可选，无凭证降级 no-op。"""
import os


class _NoopSpan:
    """无凭证降级时的空 span，所有方法 no-op。"""
    def end(self, **kw): ...
    def update(self, **kw): ...


class LangfuseClient:
    def __init__(self, public_key=None, secret_key=None, host=None):
        self._enabled = bool(public_key and secret_key and host)
        self._client = None
        if self._enabled:
            # SDK 懒加载：无凭证时不导入，避免无 langfuse 包时报错
            from langfuse import Langfuse
            self._client = Langfuse(public_key=public_key, secret_key=secret_key, host=host)

    @classmethod
    def from_env(cls) -> "LangfuseClient":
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
```

- [ ] **Step 5: 加 pyproject.toml 可选依赖**

读取 `pyproject.toml`，在 `[project.optional-dependencies]` 段下新增 `obs`（与现有 `dev` 并列）：

```toml
[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]
obs = [
    "langfuse>=2.0",
]
```

注意：若 `[project.optional-dependencies]` 段已存在 `dev`，只追加 `obs = ["langfuse>=2.0"]`，不重写 `dev`。

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_langfuse_client.py -v`
Expected: 4 passed

注：测试不依赖真实 langfuse 包（无凭证路径 + fake 注入），无需 `pip install langfuse`。

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 105 passed（现有）+ 4 = 109 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/observability/ tests/test_langfuse_client.py pyproject.toml
git commit -m "feat: LangfuseClient 凭证可选客户端与 NoopSpan"
```

---

## Task 2: TracingMiddleware 升级上报 Langfuse

**Files:**
- Modify: `src/make_news/middleware/tracing_mw.py`
- Test: `tests/test_tracing_mw_langfuse.py`

**Interfaces:**
- Consumes: `Middleware`/`NodeContext`（middleware/base.py）、`LangfuseClient`（Task 1）
- Produces: `TracingMiddleware(client=None)`，client 注入时开/关 span 上报，client=None 退化第一阶段

- [ ] **Step 1: 写失败测试**

```python
# tests/test_tracing_mw_langfuse.py
import pytest
from make_news.middleware.base import NodeContext, with_middleware
from make_news.middleware.tracing_mw import TracingMiddleware
from make_news.observability.langfuse_client import _NoopSpan


class FakeSpan:
    def __init__(self):
        self.ended = False
        self.updates = []
        self.name = ""
    def end(self, **kw): self.ended = True
    def update(self, **kw): self.updates.append(kw)


class FakeClient:
    """记录所有 span 的 fake client。"""
    def __init__(self):
        self.spans = []
    def start_span(self, name, trace_id="", metadata=None):
        s = FakeSpan()
        s.name = name
        self.spans.append({"span": s, "name": name, "trace_id": trace_id, "metadata": metadata})
        return s


@pytest.mark.asyncio
async def test_tracing_with_client_opens_and_ends_span():
    fake = FakeClient()
    async def node(ctx):
        return {"ok": True}
    wrapped = with_middleware(node, [TracingMiddleware(client=fake)])
    await wrapped(NodeContext(node_name="collect", state={}, trace_id="T1"))
    assert len(fake.spans) == 1
    assert fake.spans[0]["name"] == "collect"
    assert fake.spans[0]["trace_id"] == "T1"
    span = fake.spans[0]["span"]
    assert span.ended is True  # finally end
    assert any(u.get("status") == "success" for u in span.updates)


@pytest.mark.asyncio
async def test_tracing_with_client_marks_error_on_exception():
    fake = FakeClient()
    async def node(ctx):
        raise RuntimeError("boom")
    wrapped = with_middleware(node, [TracingMiddleware(client=fake)])
    with pytest.raises(RuntimeError):
        await wrapped(NodeContext(node_name="script", state={}, trace_id="T1"))
    span = fake.spans[0]["span"]
    assert span.ended is True
    assert any(u.get("status") == "error" for u in span.updates)


@pytest.mark.asyncio
async def test_tracing_without_client_degrades_to_phase1():
    """client=None 时不上报，仍生成 trace_id/span_id（第一阶段行为）。"""
    async def node(ctx):
        return {"trace_id": ctx.trace_id, "span_id": ctx.span_id}
    wrapped = with_middleware(node, [TracingMiddleware()])  # client=None
    result = await wrapped(NodeContext(node_name="x", state={}))
    assert result["trace_id"]  # 非空
    assert result["span_id"]


@pytest.mark.asyncio
async def test_tracing_with_noop_client_does_not_raise():
    """无凭证 LangfuseClient 返回 NoopSpan，TracingMiddleware 不分支不抛错。"""
    from make_news.observability.langfuse_client import LangfuseClient
    client = LangfuseClient()  # 无凭证
    async def node(ctx):
        return {"ok": True}
    wrapped = with_middleware(node, [TracingMiddleware(client=client)])
    result = await wrapped(NodeContext(node_name="x", state={}))
    assert result == {"ok": True}
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_tracing_mw_langfuse.py -v`
Expected: FAIL with `TracingMiddleware` 不接受 `client` 参数（TypeError）

- [ ] **Step 3: 改造 tracing_mw.py**

```python
# src/make_news/middleware/tracing_mw.py（整体替换）
"""追踪中间件：生成 trace_id/span_id + 上报 Langfuse span（client 可选）。"""
import uuid
from make_news.middleware.base import Middleware, NodeContext


class TracingMiddleware(Middleware):
    def __init__(self, client=None):
        # client: LangfuseClient 或 None。None 时纯 id 生成（向后兼容第一阶段）。
        self._client = client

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

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_tracing_mw_langfuse.py -v`
Expected: 4 passed

- [ ] **Step 5: 回归现有 tracing 测试**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_logging_tracing_mw.py -v`
Expected: 2 passed（现有 test_tracing_propagates_trace_id 等仍通过——client=None 退化）

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 113 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/middleware/tracing_mw.py tests/test_tracing_mw_langfuse.py
git commit -m "feat: TracingMiddleware 加 client 参数上报 Langfuse span"
```

---

## Task 3: build_middleware_chain 配置驱动挂载

**Files:**
- Create: `src/make_news/orchestration/middleware_loader.py`
- Test: `tests/test_middleware_loader.py`

**Interfaces:**
- Consumes: `LoggingMiddleware`/`TracingMiddleware`/`RetryMiddleware`/`CacheMiddleware`/`RateLimitMiddleware`（middleware/）、`Config.pipeline()`
- Produces: `build_middleware_chain(node_name, config, tracing_client=None) -> list[Middleware]`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_middleware_loader.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_middleware_loader.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 middleware_loader.py**

```python
# src/make_news/orchestration/middleware_loader.py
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
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_middleware_loader.py -v`
Expected: 5 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 118 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/orchestration/middleware_loader.py tests/test_middleware_loader.py
git commit -m "feat: build_middleware_chain 配置驱动中间件挂载"
```

---

## Task 4: main_graph 接入中间件包裹节点

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`
- Modify: `tests/test_main_graph.py`（追加中间件接入验证，保留现有测试）

**Interfaces:**
- Consumes: `build_middleware_chain`（Task 3）、`with_middleware`（middleware/base）、`LangfuseClient`（Task 1）
- Produces: `build_main_graph` 内部用 `_wrap_node` 包裹 7 个主图节点；签名不变

- [ ] **Step 1: 追加失败测试（保留现有测试）**

在 `tests/test_main_graph.py` 末尾追加：

```python
# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_main_graph_wraps_nodes_with_middleware(tmp_path):
    """主图节点被中间件包裹：注入 fake tracing client，run_pipeline 后收到各节点 span。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver

    class FakeSpan:
        def __init__(self, name):
            self.name = name
            self.ended = False
        def end(self, **kw): self.ended = True
        def update(self, **kw): pass

    class FakeClient:
        def __init__(self):
            self.spans = []
        def start_span(self, name, trace_id="", metadata=None):
            s = FakeSpan(name)
            self.spans.append(s)
            return s

    fake_client = FakeClient()
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=None,
                           tracing_client=fake_client)
    state = make_initial_state("mw1", "某新闻事件", "u")
    await app.ainvoke(state, config={"configurable": {"thread_id": "mw1"}})
    # 至少 collect/research 等节点的 span 被开过
    span_names = [s.name for s in fake_client.spans]
    assert "collect" in span_names
    assert "research" in span_names
    # 所有 span 都被 end
    assert all(s.ended for s in fake_client.spans)


@pytest.mark.asyncio
async def test_main_graph_without_tracing_client_still_runs(tmp_path):
    """tracing_client=None（默认）时主图仍正常运行（向后兼容）。"""
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver
    from make_news.memory.store import ChromaMemoryStore

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=store)
    state = make_initial_state("mw2", "新闻", "u")
    result = await app.ainvoke(state, config={"configurable": {"thread_id": "mw2"}})
    assert "video" in result
```

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_main_graph_wraps_nodes_with_middleware -v`
Expected: FAIL with `build_main_graph` 不接受 `tracing_client` 参数

- [ ] **Step 3: 改造 main_graph.py**

读取现有 `src/make_news/orchestration/main_graph.py`。修改 `build_main_graph`：

1. 顶部加 import：
```python
from make_news.middleware.base import with_middleware
from make_news.orchestration.middleware_loader import build_middleware_chain
from make_news.observability.langfuse_client import LangfuseClient
```

2. `build_main_graph` 签名加 `tracing_client=None` 参数：
```python
def build_main_graph(checkpointer=None, out_path="data/output/news.mp4",
                     audio_dir="data/output/audio", image_dir="data/output/images",
                     store=None, tracing_client=None):
```

3. 在函数体内（graph = StateGraph(...) 之后、add_node 之前）加 `_wrap_node` 辅助并包裹节点。把现有的 7 个 `graph.add_node(...)` 改为包裹版本：
```python
    app_config = Config.pipeline()
    # tracing_client 未传时从环境变量创建（无凭证降级 Noop）
    if tracing_client is None:
        tracing_client = LangfuseClient.from_env()

    def _wrap(name, fn):
        return with_middleware(fn, build_middleware_chain(name, app_config, tracing_client))

    graph.add_node("collect", _wrap("collect", collect_node))
    graph.add_node("research", _wrap("research", research_node))
    graph.add_node("script", _wrap("script", script_wrapper))
    graph.add_node("storyboard", _wrap("storyboard", storyboard_node))
    graph.add_node("assets", _wrap("assets", make_assets_node(audio_dir, image_dir, store)))
    graph.add_node("compose", _wrap("compose", make_compose_node(out_path)))
    graph.add_node("review", _wrap("review", review_final_node))
```

注意：保留原有的 `set_entry_point` 和 `add_edge` 不变。`script_wrapper` 在 `build_main_graph` 内已定义（nonlocal script_sg），直接传给 `_wrap`。`Config` 已在文件顶部 import。

- [ ] **Step 4: 运行确认新测试通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py -v`
Expected: 现有测试 + 2 新测试全通过

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 120 passed，无回归

- [ ] **Step 6: 端到端手动验证**

Run: `/usr/local/bin/python3.11 scripts/run_pipeline.py`
Expected: 产出 `data/output/news.mp4`（无凭证 LangfuseClient 降级 Noop，不报错）

- [ ] **Step 7: 提交**

```bash
git add src/make_news/orchestration/main_graph.py tests/test_main_graph.py
git commit -m "feat: main_graph 用 with_middleware 包裹节点接入中间件链"
```

---

## Task 5: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量测试**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 120 passed，无回归

- [ ] **Step 2: 端到端 run_pipeline**

Run: `/usr/local/bin/python3.11 scripts/run_pipeline.py`
Expected: 产出 `data/output/news.mp4`，无异常

- [ ] **Step 3: 确认 import 链**

Run: `/usr/local/bin/python3.11 -c "from make_news.observability.langfuse_client import LangfuseClient; from make_news.orchestration.middleware_loader import build_middleware_chain; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- LangfuseClient + NoopSpan（§2）→ Task 1 ✓
- TracingMiddleware 升级（§3）→ Task 2 ✓
- build_middleware_chain（§4.1）→ Task 3 ✓
- main_graph with_middleware 包裹节点（§4.2）→ Task 4 ✓
- 向后兼容（§8）→ Task 1（凭证可选）、Task 2（client=None 退化）、Task 4（tracing_client=None 退化 + 签名兼容）✓
- 测试策略（§7）→ 每任务 TDD + Task 5 端到端 ✓
- 可选依赖 [obs]（§2.2）→ Task 1 ✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。

**3. 类型一致性**：
- `LangfuseClient(public_key, secret_key, host)` + `from_env()` + `start_span(name, trace_id, metadata)` 在 Task 1/2/4 一致
- `TracingMiddleware(client=None)` 在 Task 2/3 一致
- `build_middleware_chain(node_name, config, tracing_client=None)` 在 Task 3/4 一致
- `build_main_graph(..., tracing_client=None)` 在 Task 4 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-21-phase3-langfuse-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
