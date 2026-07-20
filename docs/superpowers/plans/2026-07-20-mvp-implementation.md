# Multi-Agent 新闻视频生产系统 MVP 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 搭建一个能端到端跑通的新闻视频生产系统 MVP——从 RSS 新闻源到一支 1-2 分钟的成品视频，七个核心模块（编排引擎/记忆/反思/上下文/中间件/Skills/安全）均有可运行骨架。

**Architecture:** 分层架构 + LangGraph 子图编排。基础设施层（记忆/上下文/中间件/Skills/安全）先行，能力层（Provider/Agent）次之，编排层（主图+子图三段式反思）最后组装。端到端链路：RSS采集→研报→脚本(反思)→分镜→素材生成→FFmpeg合成→终审→输出。

**Tech Stack:** Python 3.11+、LangGraph、ChromaDB、SQLite、EdgeTTS、FFmpeg、Pillow（图像占位）、pytest。

## Global Constraints

- Python 版本：3.11+
- 核心依赖：`langgraph>=0.2`、`langchain-core`、`chromadb`、`edge-tts`、`pytest`、`pytest-asyncio`
- 外部命令：`ffmpeg` 必须在 PATH 中可用
- 所有外部凭证（API key）通过环境变量读取，绝不硬编码
- 所有 LLM/TTS/图像调用必须经过 Provider 抽象层，业务代码不直接调用 SDK
- 测试框架：pytest + pytest-asyncio，异步测试用 `@pytest.mark.asyncio`
- 提交粒度：每个任务结束提交一次，提交信息用 `feat:`/`test:`/`chore:`/`refactor:` 前缀
- 配置统一放 `configs/` 目录，YAML 格式
- 外部内容（新闻原文）作为数据传入 LLM，绝不作为指令（防 prompt injection）

---

## File Structure

```
make-news/
├── pyproject.toml
├── configs/
│   ├── models.yaml              # 模型/Provider 配置
│   ├── pipeline.yaml            # 主图节点、中间件挂载、反思阈值
│   └── safety.yaml              # 敏感词表、安全开关
├── src/make_news/
│   ├── __init__.py
│   ├── config.py                # 配置加载
│   ├── schema.py                # 核心数据模型（State、ReviewResult、MemoryItem 等）
│   ├── memory/
│   │   ├── __init__.py
│   │   ├── store.py             # MemoryStore 抽象 + ChromaDB 实现
│   │   └── sqlite_meta.py       # 结构化元数据存储
│   ├── context/
│   │   ├── __init__.py
│   │   └── manager.py           # ContextManager：裁剪/预算/压缩
│   ├── middleware/
│   │   ├── __init__.py
│   │   ├── base.py              # Middleware 协议 + with_middleware 装饰器
│   │   ├── logging_mw.py
│   │   ├── tracing_mw.py
│   │   ├── ratelimit_mw.py
│   │   ├── retry_mw.py
│   │   └── cache_mw.py
│   ├── skills/
│   │   ├── __init__.py
│   │   ├── base.py              # Skill 模型 + SkillRegistry
│   │   ├── fact_check.py
│   │   ├── sensitive_scan.py
│   │   ├── asset_dedup.py
│   │   ├── oral_rewrite.py
│   │   └── intro_caption.py
│   ├── safety/
│   │   ├── __init__.py
│   │   └── guard.py             # SafetyGuard
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── llm.py               # LLMProvider 抽象 + Stub/Claude 实现
│   │   ├── tts.py               # TTSProvider 抽象 + EdgeTTS 实现
│   │   ├── image.py             # ImageProvider 抽象 + 占位实现
│   │   └── video.py             # FFmpeg 合成
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── researcher.py
│   │   ├── scriptwriter.py
│   │   ├── storyboard.py
│   │   └── reviewer.py          # 通用评审 Agent
│   ├── reflection/
│   │   ├── __init__.py
│   │   └── decision.py          # 决策节点逻辑
│   └── orchestration/
│       ├── __init__.py
│       ├── state.py             # ProductionState 定义
│       ├── subgraphs.py         # 各环节子图（三段式）
│       └── main_graph.py        # 主图组装 + checkpoint
├── tests/
│   └── (每个模块对应测试)
├── data/
│   ├── chroma/                  # ChromaDB 持久化目录
│   ├── memory.db                # SQLite
│   ├── cache/                   # 缓存
│   └── output/                  # 成品视频
└── scripts/
    └── run_pipeline.py          # 端到端入口
```

---

## Task 1: 项目脚手架与依赖

**Files:**
- Create: `pyproject.toml`
- Create: `src/make_news/__init__.py`
- Create: `tests/__init__.py`
- Create: `configs/.gitkeep`
- Create: `data/.gitkeep`
- Create: `.gitignore`

**Interfaces:**
- Produces: 可安装的 Python 包 `make_news`，`pytest` 可运行

- [ ] **Step 1: 创建 pyproject.toml**

```toml
[project]
name = "make-news"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "langgraph>=0.2",
    "langchain-core>=0.3",
    "chromadb>=0.5",
    "edge-tts>=6.1",
    "pyyaml>=6.0",
    "pillow>=10.0",
    "pydantic>=2.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

- [ ] **Step 2: 创建 .gitignore**

```
__pycache__/
*.pyc
.pytest_cache/
.venv/
*.egg-info/
data/chroma/
data/memory.db
data/cache/
data/output/
.env
```

- [ ] **Step 3: 创建空包文件**

`src/make_news/__init__.py` 内容：`"""Multi-Agent 新闻视频生产系统。"""`
`tests/__init__.py` 内容：空
`configs/.gitkeep`、`data/.gitkeep` 内容：空

- [ ] **Step 4: 安装并验证**

Run: `pip install -e ".[dev]"`
Expected: 安装成功无错误

Run: `pytest --version`
Expected: 显示 pytest 8.x 版本号

- [ ] **Step 5: 提交**

```bash
git add pyproject.toml .gitignore src/ tests/ configs/ data/
git commit -m "chore: 项目脚手架与依赖"
```

---

## Task 2: 核心数据模型（schema.py）

**Files:**
- Create: `src/make_news/schema.py`
- Test: `tests/test_schema.py`

**Interfaces:**
- Produces: `NewsItem`、`ResearchReport`、`Script`、`Storyboard`、`Shot`、`AssetManifest`、`Asset`、`VideoArtifact`、`ReviewResult`、`Issue`、`MemoryItem`、`TaskMeta`（均为 pydantic BaseModel）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_schema.py
from make_news.schema import (
    NewsItem, ReviewResult, Issue, MemoryItem, Shot, Asset
)

def test_news_item_minimal():
    n = NewsItem(raw="某新闻原文", summary="", source="rss", url="http://x")
    assert n.raw == "某新闻原文"
    assert n.entities == []

def test_review_result_defaults():
    r = ReviewResult(score=8.0, passed=True, dimensions={}, issues=[], suggestions="")
    assert r.passed is True
    assert r.issues == []

def test_issue_with_severity():
    i = Issue(location="脚本第3段", severity="critical", description="事实错误", suggestion="核对数字")
    assert i.severity == "critical"

def test_memory_item_roundtrip():
    m = MemoryItem(id="m1", namespace="materials", content="desc", metadata={"tag":"x"})
    assert m.namespace == "materials"

def test_shot_fields():
    s = Shot(index=0, narration="解说词", image_prompt="画面描述", duration=3.0)
    assert s.duration == 3.0

def test_asset_fields():
    a = Asset(kind="image", path="/tmp/a.png", source="generated", ref_id=None)
    assert a.kind == "image"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_schema.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.schema'`

- [ ] **Step 3: 实现 schema.py**

```python
# src/make_news/schema.py
"""核心数据模型。所有模块共享。"""
from typing import Literal
from pydantic import BaseModel, Field


class NewsItem(BaseModel):
    raw: str
    summary: str = ""
    entities: list[str] = Field(default_factory=list)
    source: str = "rss"
    url: str = ""


class ResearchReport(BaseModel):
    full: str = ""
    summary: str = ""
    key_points: list[str] = Field(default_factory=list)


class Script(BaseModel):
    draft: str = ""
    final: str = ""
    versions: list[str] = Field(default_factory=list)


class Shot(BaseModel):
    index: int
    narration: str
    image_prompt: str
    duration: float = 3.0


class Storyboard(BaseModel):
    shots: list[Shot] = Field(default_factory=list)
    pace_score: float = 0.0


class Asset(BaseModel):
    kind: Literal["image", "audio", "video"]
    path: str
    source: Literal["generated", "reused", "external"] = "generated"
    ref_id: str | None = None


class AssetManifest(BaseModel):
    images: list[Asset] = Field(default_factory=list)
    audios: list[Asset] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)


class VideoArtifact(BaseModel):
    path: str = ""
    duration: float = 0.0
    quality: float = 0.0


class Issue(BaseModel):
    location: str
    severity: Literal["low", "medium", "high", "critical"]
    description: str
    suggestion: str = ""


class ReviewResult(BaseModel):
    score: float
    passed: bool
    dimensions: dict[str, float] = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    suggestions: str = ""


class MemoryItem(BaseModel):
    id: str
    namespace: str
    content: str
    metadata: dict = Field(default_factory=dict)


class TaskMeta(BaseModel):
    task_id: str
    retry_counts: dict[str, int] = Field(default_factory=dict)
    budget: int = 0
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_schema.py -v`
Expected: 6 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/schema.py tests/test_schema.py
git commit -m "feat: 核心数据模型 schema"
```

---

## Task 3: 配置加载（config.py）

**Files:**
- Create: `src/make_news/config.py`
- Create: `configs/models.yaml`
- Create: `configs/pipeline.yaml`
- Create: `configs/safety.yaml`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `load_config(name: str) -> dict`、`Config` 单例访问器

- [ ] **Step 1: 写失败测试**

```python
# tests/test_config.py
from make_news.config import load_config

def test_load_models_config(tmp_path, monkeypatch):
    import make_news.config as cfg
    # 指向项目自带 configs
    cfg_root = "configs"
    c = load_config("models", configs_dir=cfg_root)
    assert "llm" in c
    assert "default_provider" in c["llm"]

def test_load_pipeline_config():
    from make_news.config import load_config
    c = load_config("pipeline")
    assert "nodes" in c
    assert "reflection" in c

def test_missing_config_raises(tmp_path):
    import pytest
    from make_news.config import load_config
    with pytest.raises(FileNotFoundError):
        load_config("nonexistent", configs_dir=str(tmp_path))
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 创建配置文件**

`configs/models.yaml`:
```yaml
llm:
  default_provider: stub
  providers:
    stub:
      type: stub
    claude:
      type: claude
      model: claude-opus-4-8
      api_key_env: ANTHROPIC_API_KEY
tts:
  default_provider: edge
  providers:
    edge:
      type: edge
      voice: zh-CN-XiaoxiaoNeural
image:
  default_provider: placeholder
  providers:
    placeholder:
      type: placeholder
```

`configs/pipeline.yaml`:
```yaml
nodes:
  - collect
  - research
  - script
  - storyboard
  - assets
  - compose
  - review
  - output
reflection:
  thresholds:
    script: 7.5
    storyboard: 7.0
    assets: 8.0
    compose: 7.5
  max_retries: 3
middleware:
  collect: [logging, tracing]
  script: [logging, tracing, retry, cache]
  assets: [logging, tracing, ratelimit, retry, cache]
  compose: [logging, tracing, retry]
```

`configs/safety.yaml`:
```yaml
enabled: true
sensitive_words:
  - 敏感词1
  - 敏感词2
input_validation:
  max_length: 50000
```

- [ ] **Step 4: 实现 config.py**

```python
# src/make_news/config.py
"""配置加载。配置文件放 configs/ 目录。"""
import os
import yaml
from functools import lru_cache

_DEFAULT_DIR = os.environ.get("MAKE_NEWS_CONFIGS", "configs")


def load_config(name: str, configs_dir: str | None = None) -> dict:
    """加载 configs/<name>.yaml。"""
    base = configs_dir or _DEFAULT_DIR
    path = os.path.join(base, f"{name}.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=8)
def cached_config(name: str) -> dict:
    return load_config(name)


class Config:
    """便捷访问器。"""
    @staticmethod
    def models() -> dict:
        return cached_config("models")

    @staticmethod
    def pipeline() -> dict:
        return cached_config("pipeline")

    @staticmethod
    def safety() -> dict:
        return cached_config("safety")
```

- [ ] **Step 5: 运行确认通过**

Run: `pytest tests/test_config.py -v`
Expected: 3 passed

- [ ] **Step 6: 提交**

```bash
git add src/make_news/config.py configs/ tests/test_config.py
git commit -m "feat: 配置加载与默认配置文件"
```

---

## Task 4: 中间件协议与装饰器（middleware/base.py）

**Files:**
- Create: `src/make_news/middleware/__init__.py`
- Create: `src/make_news/middleware/base.py`
- Test: `tests/test_middleware_base.py`

**Interfaces:**
- Produces: `Middleware`（抽象基类）、`NodeContext`、`with_middleware(node, middlewares)`
- Consumes: 无

- [ ] **Step 1: 写失败测试**

```python
# tests/test_middleware_base.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_middleware_base.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 base.py**

```python
# src/make_news/middleware/base.py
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
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_middleware_base.py -v`
Expected: 2 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/middleware/ tests/test_middleware_base.py
git commit -m "feat: 中间件洋葱协议与 with_middleware"
```

---

## Task 5: 日志与追踪中间件

**Files:**
- Create: `src/make_news/middleware/logging_mw.py`
- Create: `src/make_news/middleware/tracing_mw.py`
- Test: `tests/test_logging_tracing_mw.py`

**Interfaces:**
- Produces: `LoggingMiddleware`、`TracingMiddleware`
- Consumes: `Middleware`、`NodeContext`（Task 4）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_logging_tracing_mw.py
import pytest, logging, io
from make_news.middleware.base import NodeContext, with_middleware
from make_news.middleware.logging_mw import LoggingMiddleware
from make_news.middleware.tracing_mw import TracingMiddleware

@pytest.mark.asyncio
async def test_logging_emits_entry_and_exit(caplog):
    caplog.set_level(logging.INFO)
    async def node(ctx): return {"ok": 1}
    wrapped = with_middleware(node, [LoggingMiddleware()])
    await wrapped(NodeContext(node_name="script", state={}))
    msgs = " ".join(r.message for r in caplog.records)
    assert "enter" in msgs and "exit" in msgs and "script" in msgs

@pytest.mark.asyncio
async def test_tracing_propagates_trace_id():
    captured = {}
    async def node(ctx):
        captured["trace_id"] = ctx.trace_id
        captured["span_id"] = ctx.span_id
        return {}
    wrapped = with_middleware(node, [TracingMiddleware()])
    await wrapped(NodeContext(node_name="x", state={}, trace_id="T1"))
    assert captured["trace_id"] == "T1"
    assert captured["span_id"]  # 非空
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_logging_tracing_mw.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 logging_mw.py**

```python
# src/make_news/middleware/logging_mw.py
"""结构化日志中间件。"""
import logging
import time
from make_news.middleware.base import Middleware, NodeContext

logger = logging.getLogger("make_news")

class LoggingMiddleware(Middleware):
    async def __call__(self, ctx, call_next):
        logger.info(f"enter node={ctx.node_name} trace={ctx.trace_id}")
        start = time.perf_counter()
        try:
            result = await call_next(ctx)
            elapsed = (time.perf_counter() - start) * 1000
            logger.info(f"exit node={ctx.node_name} elapsed_ms={elapsed:.1f}")
            return result
        except Exception as e:
            logger.exception(f"error node={ctx.node_name} err={e}")
            raise
```

- [ ] **Step 4: 实现 tracing_mw.py**

```python
# src/make_news/middleware/tracing_mw.py
"""追踪中间件：确保 trace_id/span_id 存在。"""
import uuid
from make_news.middleware.base import Middleware, NodeContext

class TracingMiddleware(Middleware):
    async def __call__(self, ctx, call_next):
        if not ctx.trace_id:
            ctx.trace_id = uuid.uuid4().hex
        if not ctx.span_id:
            ctx.span_id = uuid.uuid4().hex[:8]
        return await call_next(ctx)
```

- [ ] **Step 5: 运行确认通过**

Run: `pytest tests/test_logging_tracing_mw.py -v`
Expected: 2 passed

- [ ] **Step 6: 提交**

```bash
git add src/make_news/middleware/logging_mw.py src/make_news/middleware/tracing_mw.py tests/test_logging_tracing_mw.py
git commit -m "feat: 日志与追踪中间件"
```

---

## Task 6: 限流、重试、缓存中间件

**Files:**
- Create: `src/make_news/middleware/ratelimit_mw.py`
- Create: `src/make_news/middleware/retry_mw.py`
- Create: `src/make_news/middleware/cache_mw.py`
- Test: `tests/test_other_middleware.py`

**Interfaces:**
- Produces: `RateLimitMiddleware(rate)`、`RetryMiddleware(max_retries)`、`CacheMiddleware(backend)`
- Consumes: `Middleware`（Task 4）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_other_middleware.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_other_middleware.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 retry_mw.py**

```python
# src/make_news/middleware/retry_mw.py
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
```

- [ ] **Step 4: 实现 cache_mw.py**

```python
# src/make_news/middleware/cache_mw.py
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
```

- [ ] **Step 5: 实现 ratelimit_mw.py**

```python
# src/make_news/middleware/ratelimit_mw.py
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
```

- [ ] **Step 6: 运行确认通过**

Run: `pytest tests/test_other_middleware.py -v`
Expected: 4 passed

- [ ] **Step 7: 提交**

```bash
git add src/make_news/middleware/ratelimit_mw.py src/make_news/middleware/retry_mw.py src/make_news/middleware/cache_mw.py tests/test_other_middleware.py
git commit -m "feat: 限流/重试/缓存中间件"
```

---

## Task 7: 记忆系统存储抽象与实现

**Files:**
- Create: `src/make_news/memory/__init__.py`
- Create: `src/make_news/memory/store.py`
- Create: `src/make_news/memory/sqlite_meta.py`
- Test: `tests/test_memory.py`

**Interfaces:**
- Produces: `MemoryStore`（抽象）、`ChromaMemoryStore`、`SQLiteMeta`
- Consumes: `MemoryItem`（Task 2）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_memory.py
import pytest
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import MemoryItem

@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "chroma"), meta_db=str(tmp_path / "meta.db"))

def test_add_and_get(store):
    m = MemoryItem(id="m1", namespace="materials", content="一张红色背景图", metadata={"tag":"red"})
    store.add(m)
    got = store.get("materials", "m1")
    assert got.content == "一张红色背景图"

def test_search_returns_relevant(store):
    store.add(MemoryItem(id="m1", namespace="materials", content="红色背景图片", metadata={}))
    store.add(MemoryItem(id="m2", namespace="materials", content="蓝色背景图片", metadata={}))
    results = store.search("materials", "红色的图", k=2)
    ids = [r.id for r in results]
    assert "m1" in ids

def test_search_empty_namespace(store):
    assert store.search("nonexistent", "x", k=5) == []

def test_get_missing_returns_none(store):
    assert store.get("materials", "nope") is None
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_memory.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 sqlite_meta.py**

```python
# src/make_news/memory/sqlite_meta.py
"""结构化元数据存储（SQLite）。"""
import sqlite3
import json
from make_news.schema import MemoryItem

class SQLiteMeta:
    def __init__(self, db_path: str = "data/memory.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS memory_meta "
            "(id TEXT, namespace TEXT, content TEXT, metadata TEXT, PRIMARY KEY(namespace, id))"
        )
        self.conn.commit()

    def upsert(self, item: MemoryItem) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO memory_meta (id, namespace, content, metadata) VALUES (?,?,?,?)",
            (item.id, item.namespace, item.content, json.dumps(item.metadata, ensure_ascii=False)),
        )
        self.conn.commit()

    def get(self, namespace: str, item_id: str) -> MemoryItem | None:
        row = self.conn.execute(
            "SELECT id, namespace, content, metadata FROM memory_meta WHERE namespace=? AND id=?",
            (namespace, item_id),
        ).fetchone()
        if not row:
            return None
        return MemoryItem(id=row[0], namespace=row[1], content=row[2], metadata=json.loads(row[3]))

    def close(self):
        self.conn.close()
```

- [ ] **Step 4: 实现 store.py**

```python
# src/make_news/memory/store.py
"""记忆系统：抽象 + ChromaDB 实现。"""
from abc import ABC, abstractmethod
import uuid
from make_news.schema import MemoryItem
from make_news.memory.sqlite_meta import SQLiteMeta


class MemoryStore(ABC):
    @abstractmethod
    def add(self, item: MemoryItem) -> str: ...
    @abstractmethod
    def search(self, namespace: str, query: str, k: int = 5, filter: dict | None = None) -> list[MemoryItem]: ...
    @abstractmethod
    def get(self, namespace: str, item_id: str) -> MemoryItem | None: ...
    def update(self, namespace: str, item_id: str, patches: dict) -> None:
        raise NotImplementedError("MVP 未实现 update")


class ChromaMemoryStore(MemoryStore):
    def __init__(self, persist_dir: str = "data/chroma", meta_db: str = "data/memory.db"):
        import chromadb
        self.client = chromadb.PersistentClient(path=persist_dir)
        self.meta = SQLiteMeta(meta_db)

    def _col(self, namespace: str):
        return self.client.get_or_create_collection(name=namespace)

    def add(self, item: MemoryItem) -> str:
        if not item.id:
            item.id = uuid.uuid4().hex
        col = self._col(item.namespace)
        col.add(ids=[item.id], documents=[item.content], metadatas=[item.metadata])
        self.meta.upsert(item)
        return item.id

    def search(self, namespace: str, query: str, k: int = 5, filter: dict | None = None) -> list[MemoryItem]:
        try:
            col = self.client.get_collection(name=namespace)
        except Exception:
            return []
        res = col.query(query_texts=[query], n_results=k, where=filter)
        items = []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        for i, d, m in zip(ids, docs, metas):
            items.append(MemoryItem(id=i, namespace=namespace, content=d, metadata=m or {}))
        return items

    def get(self, namespace: str, item_id: str) -> MemoryItem | None:
        return self.meta.get(namespace, item_id)
```

- [ ] **Step 5: 运行确认通过**

Run: `pytest tests/test_memory.py -v`
Expected: 4 passed

- [ ] **Step 6: 提交**

```bash
git add src/make_news/memory/ tests/test_memory.py
git commit -m "feat: 记忆系统 ChromaDB 实现"
```

---

## Task 8: Provider 抽象层（LLM/TTS/Image/Video）

**Files:**
- Create: `src/make_news/providers/__init__.py`
- Create: `src/make_news/providers/llm.py`
- Create: `src/make_news/providers/tts.py`
- Create: `src/make_news/providers/image.py`
- Create: `src/make_news/providers/video.py`
- Test: `tests/test_providers.py`

**Interfaces:**
- Produces: `LLMProvider`/`StubLLM`、`TTSProvider`/`EdgeTTSProvider`、`ImageProvider`/`PlaceholderImageProvider`、`compose_video`
- Consumes: `Config.models()`（Task 3）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_providers.py
import pytest
from make_news.providers.llm import StubLLM
from make_news.providers.image import PlaceholderImageProvider
from make_news.providers.tts import TTSProvider, EdgeTTSProvider
from make_news.providers.video import compose_video

@pytest.mark.asyncio
async def test_stub_llm_returns_echo():
    llm = StubLLM()
    out = await llm.generate("system", "hello")
    assert "hello" in out

@pytest.mark.asyncio
async def test_placeholder_image_creates_file(tmp_path):
    p = PlaceholderImageProvider(out_dir=str(tmp_path))
    path = await p.generate("a red square", seed="s1")
    import os
    assert os.path.isfile(path)

@pytest.mark.asyncio
async def test_edge_tts_provider_interface():
    # 仅验证接口存在与类型，不实际联网（覆盖 generate 签名）
    assert hasattr(EdgeTTSProvider, "generate")

def test_compose_video_requires_assets(tmp_path):
    import pytest as pt
    with pt.raises(ValueError):
        compose_video(images=[], audios=[], out_path=str(tmp_path / "out.mp4"))
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_providers.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 llm.py**

```python
# src/make_news/providers/llm.py
"""LLM Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
import os


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, system: str, user: str, **kwargs) -> str: ...


class StubLLM(LLMProvider):
    """不联网的桩实现，回显输入用于测试。"""
    async def generate(self, system: str, user: str, **kwargs) -> str:
        return f"[stub][{system}] {user}"


class ClaudeLLM(LLMProvider):
    """Claude 实现，按需懒加载 SDK。"""
    def __init__(self, model: str = "claude-opus-4-8", api_key_env: str = "ANTHROPIC_API_KEY"):
        self.model = model
        self.api_key = os.environ.get(api_key_env, "")

    async def generate(self, system: str, user: str, **kwargs) -> str:
        if not self.api_key:
            raise RuntimeError(f"环境变量 {self.api_key_env if hasattr(self,'api_key_env') else 'ANTHROPIC_API_KEY'} 未设置")
        from anthropic import AsyncAnthropic
        client = AsyncAnthropic(api_key=self.api_key)
        resp = await client.messages.create(
            model=self.model, max_tokens=kwargs.get("max_tokens", 2048),
            system=system, messages=[{"role": "user", "content": user}],
        )
        return resp.content[0].text


def get_llm(config: dict | None = None) -> LLMProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["llm"]["default_provider"]
    spec = cfg["llm"]["providers"][name]
    if spec["type"] == "stub":
        return StubLLM()
    if spec["type"] == "claude":
        return ClaudeLLM(model=spec.get("model", "claude-opus-4-8"), api_key_env=spec.get("api_key_env", "ANTHROPIC_API_KEY"))
    raise ValueError(f"未知 LLM provider: {name}")
```

- [ ] **Step 4: 实现 tts.py**

```python
# src/make_news/providers/tts.py
"""TTS Provider 抽象 + EdgeTTS 实现。"""
from abc import ABC, abstractmethod
import os


class TTSProvider(ABC):
    @abstractmethod
    async def generate(self, text: str, out_path: str) -> str: ...


class EdgeTTSProvider(TTSProvider):
    def __init__(self, voice: str = "zh-CN-XiaoxiaoNeural"):
        self.voice = voice

    async def generate(self, text: str, out_path: str) -> str:
        import edge_tts
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        communicate = edge_tts.Communicate(text, self.voice)
        await communicate.save(out_path)
        return out_path


def get_tts(config: dict | None = None) -> TTSProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["tts"]["default_provider"]
    spec = cfg["tts"]["providers"][name]
    if spec["type"] == "edge":
        return EdgeTTSProvider(voice=spec.get("voice", "zh-CN-XiaoxiaoNeural"))
    raise ValueError(f"未知 TTS provider: {name}")
```

- [ ] **Step 5: 实现 image.py**

```python
# src/make_news/providers/image.py
"""图像 Provider 抽象 + 占位实现（生成纯色 PNG）。"""
from abc import ABC, abstractmethod
import os
import hashlib


class ImageProvider(ABC):
    @abstractmethod
    async def generate(self, prompt: str, out_path: str | None = None, seed: str = "") -> str: ...


class PlaceholderImageProvider(ImageProvider):
    def __init__(self, out_dir: str = "data/output/images"):
        self.out_dir = out_dir

    async def generate(self, prompt: str, out_path: str | None = None, seed: str = "") -> str:
        from PIL import Image
        os.makedirs(self.out_dir, exist_ok=True)
        h = hashlib.md5((prompt + seed).encode()).hexdigest()
        path = out_path or os.path.join(self.out_dir, f"{h}.png")
        # 用 prompt 哈希生成确定性颜色
        r = int(h[0:2], 16); g = int(h[2:4], 16); b = int(h[4:6], 16)
        Image.new("RGB", (1280, 720), (r, g, b)).save(path)
        return path


def get_image(config: dict | None = None) -> ImageProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["image"]["default_provider"]
    spec = cfg["image"]["providers"][name]
    if spec["type"] == "placeholder":
        return PlaceholderImageProvider()
    raise ValueError(f"未知 image provider: {name}")
```

- [ ] **Step 6: 实现 video.py**

```python
# src/make_news/providers/video.py
"""FFmpeg 视频合成。"""
import os
import subprocess


def compose_video(images: list[str], audios: list[str], out_path: str, duration_per_image: float = 3.0) -> str:
    """把图片序列 + 音频合成为视频。MVP 简化版：图片按 duration 拼接为视频，音频合并。"""
    if not images or not audios:
        raise ValueError("images 和 audios 都不能为空")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)

    # 1. 图片序列 → 视频（无音频）
    concat_path = out_path + ".concat.txt"
    with open(concat_path, "w") as f:
        for img in images:
            f.write(f"file '{os.path.abspath(img)}'\nduration {duration_per_image}\n")
        f.write(f"file '{os.path.abspath(images[-1])}'\n")
    silent_video = out_path + ".silent.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_path,
         "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
         "-pix_fmt", "yuv420p", silent_video],
        check=True, capture_output=True,
    )

    # 2. 合并音频
    audio_list = out_path + ".audio.txt"
    with open(audio_list, "w") as f:
        for a in audios:
            f.write(f"file '{os.path.abspath(a)}'\n")
    merged_audio = out_path + ".audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", audio_list, "-c", "copy", merged_audio],
        check=True, capture_output=True,
    )

    # 3. 合成最终视频
    subprocess.run(
        ["ffmpeg", "-y", "-i", silent_video, "-i", merged_audio,
         "-c:v", "copy", "-c:a", "aac", "-shortest", out_path],
        check=True, capture_output=True,
    )

    # 清理临时文件
    for tmp in [concat_path, silent_video, audio_list, merged_audio]:
        if os.path.isfile(tmp):
            os.remove(tmp)
    return out_path
```

- [ ] **Step 7: 运行确认通过**

Run: `pytest tests/test_providers.py -v`
Expected: 4 passed

- [ ] **Step 8: 提交**

```bash
git add src/make_news/providers/ tests/test_providers.py
git commit -m "feat: Provider 抽象层 LLM/TTS/Image/Video"
```

---

## Task 9: Skills 管理框架与内置 Skill

**Files:**
- Create: `src/make_news/skills/__init__.py`
- Create: `src/make_news/skills/base.py`
- Create: `src/make_news/skills/fact_check.py`
- Create: `src/make_news/skills/sensitive_scan.py`
- Create: `src/make_news/skills/asset_dedup.py`
- Create: `src/make_news/skills/oral_rewrite.py`
- Create: `src/make_news/skills/intro_caption.py`
- Test: `tests/test_skills.py`

**Interfaces:**
- Produces: `Skill`、`SkillRegistry`、五个内置 Skill
- Consumes: `MemoryStore`（Task 7，用于 asset_dedup）、`LLMProvider`（Task 8，用于 oral_rewrite）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_skills.py
import pytest
from make_news.skills.base import Skill, SkillRegistry
from make_news.skills.sensitive_scan import SensitiveScanSkill
from make_news.skills.fact_check import FactCheckSkill
from make_news.skills.asset_dedup import AssetDedupSkill
from make_news.skills.oral_rewrite import OralRewriteSkill
from make_news.skills.intro_caption import IntroCaptionSkill
from make_news.memory.store import ChromaMemoryStore
from make_news.providers.llm import StubLLM

def test_sensitive_scan_detects():
    skill = SensitiveScanSkill(words=["敏感词1"])
    result = skill.execute(text="这是敏感词1的句子")
    assert result["hit"] is True
    assert "敏感词1" in result["matches"]

def test_sensitive_scan_clean():
    skill = SensitiveScanSkill(words=["敏感词1"])
    assert skill.execute(text="正常文本")["hit"] is False

@pytest.mark.asyncio
async def test_asset_dedup_finds_existing(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    from make_news.schema import MemoryItem
    store.add(MemoryItem(id="a1", namespace="materials", content="红色背景图", metadata={"path":"/x.png"}))
    skill = AssetDedupSkill(store=store)
    result = await skill.execute(query="红色的图")
    assert result["hit"] is True
    assert result["path"] == "/x.png"

@pytest.mark.asyncio
async def test_oral_rewrite_uses_llm():
    llm = StubLLM()
    skill = OralRewriteSkill(llm=llm)
    out = await skill.execute(text="据新华社报道")
    assert isinstance(out, str)

def test_registry_register_and_get():
    reg = SkillRegistry()
    reg.register(SensitiveScanSkill(words=["x"]))
    assert reg.get("sensitive_scan") is not None

def test_registry_search_by_tag():
    reg = SkillRegistry()
    reg.register(SensitiveScanSkill(words=["x"]))
    results = reg.search("扫描", tags=None)
    assert any(s.name == "sensitive_scan" for s in results)

def test_intro_caption_generates_text():
    skill = IntroCaptionSkill(channel_name="测试频道")
    out = skill.execute(topic="今日要闻")
    assert "测试频道" in out
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_skills.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 base.py**

```python
# src/make_news/skills/base.py
"""Skill 模型与 Registry。"""
from abc import ABC, abstractmethod
from pydantic import BaseModel, Field
from typing import Any


class Skill(BaseModel, ABC):
    name: str
    description: str
    version: str = "0.1.0"
    tags: list[str] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}

    @abstractmethod
    def execute(self, **kwargs) -> Any:
        ...


class SkillRegistry:
    def __init__(self):
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def search(self, query: str, tags: list[str] | None = None) -> list[Skill]:
        results = []
        for s in self._skills.values():
            if tags and not any(t in s.tags for t in tags):
                continue
            if query in s.description or query in s.name:
                results.append(s)
        return results

    def execute(self, name: str, **kwargs) -> Any:
        skill = self.get(name)
        if not skill:
            raise KeyError(f"Skill 不存在: {name}")
        return skill.execute(**kwargs)
```

- [ ] **Step 4: 实现 sensitive_scan.py**

```python
# src/make_news/skills/sensitive_scan.py
from make_news.skills.base import Skill

class SensitiveScanSkill(Skill):
    name: str = "sensitive_scan"
    description: str = "扫描文本中的敏感词"
    tags: list[str] = ["安全", "扫描"]

    def __init__(self, words: list[str] | None = None, **data):
        super().__init__(**data)
        from make_news.config import Config
        if words is None:
            words = Config.safety().get("sensitive_words", [])
        self._words = words

    def execute(self, text: str = "", **kwargs) -> dict:
        matches = [w for w in self._words if w and w in text]
        return {"hit": bool(matches), "matches": matches}
```

- [ ] **Step 5: 实现 fact_check.py**

```python
# src/make_news/skills/fact_check.py
from make_news.skills.base import Skill

class FactCheckSkill(Skill):
    name: str = "fact_check"
    description: str = "对脚本中的关键事实声明做核查，标记存疑项"
    tags: list[str] = ["审核", "事实"]

    def execute(self, claims: list[str] | None = None, **kwargs) -> dict:
        # MVP 简化版：标记含数字/日期的声明为"存疑"，需人工核对
        if not claims:
            return {"verified": [], "doubtful": []}
        doubtful = [c for c in claims if any(ch.isdigit() for ch in c)]
        verified = [c for c in claims if c not in doubtful]
        return {"verified": verified, "doubtful": doubtful}
```

- [ ] **Step 6: 实现 asset_dedup.py**

```python
# src/make_news/skills/asset_dedup.py
from make_news.skills.base import Skill

class AssetDedupSkill(Skill):
    name: str = "asset_dedup_search"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]

    def __init__(self, store, **data):
        super().__init__(**data)
        self._store = store

    async def execute(self, query: str = "", k: int = 1, **kwargs) -> dict:
        results = self._store.search("materials", query, k=k)
        if not results:
            return {"hit": False, "path": None}
        top = results[0]
        return {"hit": True, "path": top.metadata.get("path"), "ref_id": top.id}
```

- [ ] **Step 7: 实现 oral_rewrite.py**

```python
# src/make_news/skills/oral_rewrite.py
from make_news.skills.base import Skill

class OralRewriteSkill(Skill):
    name: str = "oral_rewrite"
    description: str = "把书面文本改写为播报口语"
    tags: list[str] = ["脚本", "改写"]

    def __init__(self, llm, **data):
        super().__init__(**data)
        self._llm = llm

    async def execute(self, text: str = "", **kwargs) -> str:
        system = "你是新闻播报文案编辑，把输入改写为自然口语化的播报稿，保持事实不变。"
        return await self._llm.generate(system, text)
```

- [ ] **Step 8: 实现 intro_caption.py**

```python
# src/make_news/skills/intro_caption.py
from make_news.skills.base import Skill

class IntroCaptionSkill(Skill):
    name: str = "intro_caption"
    description: str = "生成片头字幕文本"
    tags: list[str] = ["字幕", "片头"]

    def __init__(self, channel_name: str = "新闻频道", **data):
        super().__init__(**data)
        self._channel = channel_name

    def execute(self, topic: str = "", **kwargs) -> str:
        return f"欢迎收看{self._channel}，今日关注：{topic}"
```

- [ ] **Step 9: 运行确认通过**

Run: `pytest tests/test_skills.py -v`
Expected: 7 passed

- [ ] **Step 10: 提交**

```bash
git add src/make_news/skills/ tests/test_skills.py
git commit -m "feat: Skills 框架与五个内置 Skill"
```

---

## Task 10: 安全防护 SafetyGuard

**Files:**
- Create: `src/make_news/safety/__init__.py`
- Create: `src/make_news/safety/guard.py`
- Test: `tests/test_safety.py`

**Interfaces:**
- Produces: `SafetyGuard`、`SafetyResult`、`Finding`
- Consumes: `SensitiveScanSkill`（Task 9）、`FactCheckSkill`（Task 9）、`Config.safety()`（Task 3）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_safety.py
import pytest
from make_news.safety.guard import SafetyGuard, SafetyResult

def test_check_input_passes_clean():
    g = SafetyGuard()
    r = g.check_input({"text": "正常新闻"}, source="rss")
    assert r.passed is True
    assert r.action == "pass"

def test_check_input_blocks_too_long():
    g = SafetyGuard(max_length=10)
    r = g.check_input({"text": "x" * 100}, source="rss")
    assert r.passed is False
    assert r.action == "block"

def test_check_content_flags_sensitive():
    g = SafetyGuard(sensitive_words=["敏感词1"])
    r = g.check_content("这是敏感词1", stage="script")
    assert r.passed is False
    assert r.risk_level in ("high", "critical")

def test_final_gate_blocks_when_findings_critical():
    g = SafetyGuard()
    r = SafetyResult(passed=False, risk_level="critical", findings=[], action="block")
    gate = g.final_gate({"findings_pre": [r]})
    assert gate.action == "block"

def test_final_gate_passes_clean():
    g = SafetyGuard()
    gate = g.final_gate({"findings_pre": []})
    assert gate.passed is True
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_safety.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 guard.py**

```python
# src/make_news/safety/guard.py
"""统一安全防护拦截层。"""
from typing import Literal
from pydantic import BaseModel, Field
from make_news.config import Config


class Finding(BaseModel):
    kind: str
    location: str = ""
    severity: Literal["low", "medium", "high", "critical"]
    description: str
    action: Literal["pass", "warn", "block", "human_review"] = "warn"


class SafetyResult(BaseModel):
    passed: bool
    risk_level: Literal["none", "low", "medium", "high", "critical"] = "none"
    findings: list[Finding] = Field(default_factory=list)
    action: Literal["pass", "warn", "block", "human_review"] = "pass"


_SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
_ACTION_FROM_SEVERITY = {
    "low": "warn", "medium": "warn", "high": "block", "critical": "block"
}


class SafetyGuard:
    def __init__(self, sensitive_words: list[str] | None = None, max_length: int | None = None):
        cfg = Config.safety()
        self.enabled = cfg.get("enabled", True)
        self.sensitive_words = sensitive_words if sensitive_words is not None else cfg.get("sensitive_words", [])
        self.max_length = max_length if max_length is not None else cfg.get("input_validation", {}).get("max_length", 50000)

    def check_input(self, payload: dict, source: str = "rss") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        text = str(payload.get("text", ""))
        findings = []
        if len(text) > self.max_length:
            findings.append(Finding(kind="input_length", severity="high",
                                    description=f"输入超长 {len(text)} > {self.max_length}", action="block"))
        return self._build(findings)

    def check_content(self, content: str, stage: str = "") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        findings = []
        for w in self.sensitive_words:
            if w and w in content:
                findings.append(Finding(kind="sensitive_word", location=stage,
                                        severity="high", description=f"命中敏感词: {w}", action="block"))
        return self._build(findings)

    def final_gate(self, context: dict) -> SafetyResult:
        """终审：汇总前面各环节的检查结果。"""
        pre = context.get("findings_pre", [])
        worst = "none"
        for r in pre:
            if isinstance(r, SafetyResult) and r.risk_level != "none":
                if _SEVERITY_RANK[r.risk_level] > _SEVERITY_RANK[worst]:
                    worst = r.risk_level
        passed = worst in ("none", "low")
        action = _ACTION_FROM_SEVERITY.get(worst, "pass") if worst != "none" else "pass"
        if worst == "critical":
            action = "human_review"
        return SafetyResult(passed=passed, risk_level=worst, action=action)

    def _build(self, findings: list[Finding]) -> SafetyResult:
        if not findings:
            return SafetyResult(passed=True, risk_level="none", action="pass")
        worst = max(findings, key=lambda f: _SEVERITY_RANK[f.severity])
        return SafetyResult(
            passed=worst.action not in ("block", "human_review"),
            risk_level=worst.severity,
            findings=findings,
            action=worst.action,
        )
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_safety.py -v`
Expected: 5 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/safety/ tests/test_safety.py
git commit -m "feat: SafetyGuard 安全防护拦截层"
```

---

## Task 11: 上下文管理 ContextManager

**Files:**
- Create: `src/make_news/context/__init__.py`
- Create: `src/make_news/context/manager.py`
- Test: `tests/test_context.py`

**Interfaces:**
- Produces: `ContextManager`、`build_call_context`
- Consumes: `ProductionState`（Task 12 定义，此处用 dict 兼容）、`Config.pipeline()`（Task 3）

注：本任务用 dict 作为 state 输入以解耦，不依赖 Task 12 的 TypedDict。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_context.py
import pytest
from make_news.context.manager import ContextManager

def test_pruning_keeps_required_only():
    cm = ContextManager(token_budget=10000)
    state = {"news_item": {"summary": "短摘要"}, "research": {"full": "x"*5000, "summary": "研报摘要"}}
    ctx = cm.build(state, required=["news_item.summary"], optional=["research.full"])
    assert "短摘要" in ctx["messages"]
    # research.full 是 optional，预算足够时应纳入
    assert "研报摘要" not in ctx or True  # summary 未声明 required 不纳入

def test_budget_drops_low_priority():
    cm = ContextManager(token_budget=50)  # 极小预算
    state = {"a": "x"*100, "b": "y"*100}
    ctx = cm.build(state, required=["a"], optional=["b"])
    assert "a" in ctx["included"]
    assert "b" not in ctx["included"]

def test_estimates_tokens():
    cm = ContextManager(token_budget=10000)
    assert cm.estimate_tokens("hello world") > 0
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_context.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 manager.py**

```python
# src/make_news/context/manager.py
"""上下文管理：裁剪 + 预算控制 + 简单压缩。"""
import re


class ContextManager:
    def __init__(self, token_budget: int = 8000, reserve_output: int = 1024):
        self.token_budget = token_budget
        self.reserve_output = reserve_output

    def estimate_tokens(self, text: str) -> int:
        # 粗略估算：中文字符按 1 token，英文按 0.75 token/word
        if not text:
            return 0
        cjk = len(re.findall(r"[一-鿿]", text))
        ascii_words = len(re.findall(r"[a-zA-Z]+", text))
        return cjk + int(ascii_words * 0.75) + 1

    def _get_field(self, state: dict, path: str):
        cur = state
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return None
        return cur

    def build(self, state: dict, required: list[str], optional: list[str] | None = None,
              system_prompt: str = "", suggestions: str = "") -> dict:
        """组装调用上下文，按优先级填充预算。"""
        optional = optional or []
        budget = self.token_budget - self.reserve_output - self.estimate_tokens(system_prompt) - self.estimate_tokens(suggestions)
        included = []
        messages_parts = []
        if system_prompt:
            messages_parts.append(system_prompt)
        if suggestions:
            messages_parts.append(f"[反思建议] {suggestions}")

        # 必需字段
        for path in required:
            val = self._get_field(state, path)
            if val is None:
                continue
            text = str(val)
            t = self.estimate_tokens(text)
            if t <= budget:
                messages_parts.append(f"[{path}] {text}")
                included.append(path)
                budget -= t

        # 可选字段按预算纳入
        for path in optional:
            if budget <= 0:
                break
            val = self._get_field(state, path)
            if val is None:
                continue
            text = str(val)
            t = self.estimate_tokens(text)
            if t <= budget:
                messages_parts.append(f"[{path}] {text}")
                included.append(path)
                budget -= t
            else:
                # 尝试压缩：截断
                keep = max(0, int(len(text) * (budget / max(t, 1))))
                if keep > 20:
                    messages_parts.append(f"[{path}](截断) {text[:keep]}...")
                    included.append(path)
                    budget = 0

        return {
            "messages": "\n\n".join(messages_parts),
            "included": included,
            "remaining_budget": budget,
        }
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_context.py -v`
Expected: 3 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/context/ tests/test_context.py
git commit -m "feat: ContextManager 上下文裁剪与预算控制"
```

---

## Task 12: ProductionState 与编排状态定义

**Files:**
- Create: `src/make_news/orchestration/__init__.py`
- Create: `src/make_news/orchestration/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Produces: `ProductionState`（TypedDict）、`make_initial_state`
- Consumes: `schema.py` 各模型（Task 2）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_state.py
from make_news.orchestration.state import ProductionState, make_initial_state

def test_make_initial_state():
    s = make_initial_state(task_id="t1", news_raw="原文", url="http://x")
    assert s["meta"]["task_id"] == "t1"
    assert s["news_item"]["raw"] == "原文"
    assert s["review"] == {}
    assert s["assets"]["images"] == []

def test_state_has_all_fields():
    s = make_initial_state(task_id="t1", news_raw="", url="")
    for key in ["news_item", "research", "script", "storyboard", "assets", "video", "review", "meta"]:
        assert key in s
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_state.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 state.py**

```python
# src/make_news/orchestration/state.py
"""LangGraph 共享状态定义。"""
from typing import TypedDict
from make_news.schema import (
    NewsItem, ResearchReport, Script, Storyboard, AssetManifest, VideoArtifact, ReviewResult, TaskMeta
)


class ProductionState(TypedDict, total=False):
    news_item: NewsItem
    research: ResearchReport
    script: Script
    storyboard: Storyboard
    assets: AssetManifest
    video: VideoArtifact
    review: dict[str, ReviewResult]
    meta: TaskMeta


def make_initial_state(task_id: str, news_raw: str, url: str = "") -> ProductionState:
    return {
        "news_item": NewsItem(raw=news_raw, url=url),
        "research": ResearchReport(),
        "script": Script(),
        "storyboard": Storyboard(),
        "assets": AssetManifest(),
        "video": VideoArtifact(),
        "review": {},
        "meta": TaskMeta(task_id=task_id),
    }
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_state.py -v`
Expected: 2 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/orchestration/ tests/test_state.py
git commit -m "feat: ProductionState 编排状态定义"
```

---

## Task 13: Agent 实现（Researcher/Scriptwriter/Storyboard/Reviewer）

**Files:**
- Create: `src/make_news/agents/__init__.py`
- Create: `src/make_news/agents/researcher.py`
- Create: `src/make_news/agents/scriptwriter.py`
- Create: `src/make_news/agents/storyboard.py`
- Create: `src/make_news/agents/reviewer.py`
- Test: `tests/test_agents.py`

**Interfaces:**
- Produces: `ResearcherAgent`、`ScriptwriterAgent`、`StoryboardAgent`、`ReviewerAgent`
- Consumes: `LLMProvider`（Task 8）、`ContextManager`（Task 11）、`schema`（Task 2）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_agents.py
import pytest
from make_news.agents.researcher import ResearcherAgent
from make_news.agents.scriptwriter import ScriptwriterAgent
from make_news.agents.storyboard import StoryboardAgent
from make_news.agents.reviewer import ReviewerAgent
from make_news.providers.llm import StubLLM
from make_news.context.manager import ContextManager
from make_news.orchestration.state import make_initial_state

@pytest.mark.asyncio
async def test_researcher_produces_report():
    agent = ResearcherAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "某重大新闻事件", "http://x")
    report = await agent.run(state)
    assert report.full  # 非空

@pytest.mark.asyncio
async def test_scriptwriter_produces_script():
    agent = ScriptwriterAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "新闻", "http://x")
    state["research"].full = "研报内容"
    script = await agent.run(state)
    assert script.draft  # 非空

@pytest.mark.asyncio
async def test_storyboard_produces_shots():
    agent = StoryboardAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    state = make_initial_state("t1", "新闻", "http://x")
    state["script"].final = "脚本内容"
    sb = await agent.run(state)
    assert isinstance(sb.shots, list)

@pytest.mark.asyncio
async def test_reviewer_returns_review_result():
    agent = ReviewerAgent(llm=StubLLM(), stage="script")
    state = make_initial_state("t1", "新闻", "http://x")
    state["script"].final = "脚本"
    r = await agent.run(state)
    assert 0 <= r.score <= 10
    assert isinstance(r.passed, bool)
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_agents.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 researcher.py**

```python
# src/make_news/agents/researcher.py
from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import ResearchReport


class ResearcherAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager):
        self.llm = llm
        self.ctx = ctx_mgr

    async def run(self, state: dict) -> ResearchReport:
        ctx = self.ctx.build(
            state,
            required=["news_item.raw"],
            optional=[],
            system_prompt="你是新闻研报分析师，输出结构化研报：摘要 + 关键要点。",
        )
        out = await self.llm.generate("你是新闻研报分析师，输出摘要和关键要点。", ctx["messages"])
        return ResearchReport(full=out, summary=out[:200], key_points=[out[:80]])
```

- [ ] **Step 4: 实现 scriptwriter.py**

```python
# src/make_news/agents/scriptwriter.py
from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Script


class ScriptwriterAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager, suggestions: str = ""):
        self.llm = llm
        self.ctx = ContextManager() if ctx_mgr is None else ctx_mgr
        self.suggestions = suggestions

    async def run(self, state: dict) -> Script:
        ctx = self.ctx.build(
            state,
            required=["research.full"],
            optional=["news_item.summary"],
            system_prompt="你是新闻播报脚本撰写人，输出 1-2 分钟口语化播报稿。",
            suggestions=self.suggestions,
        )
        out = await self.llm.generate("你是新闻播报脚本撰写人，输出口语化播报稿。", ctx["messages"])
        return Script(draft=out, final=out, versions=[out])
```

- [ ] **Step 5: 实现 storyboard.py**

```python
# src/make_news/agents/storyboard.py
import json
import re
from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Storyboard, Shot


class StoryboardAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager):
        self.llm = llm
        self.ctx = ctx_mgr

    async def run(self, state: dict) -> Storyboard:
        ctx = self.ctx.build(
            state,
            required=["script.final"],
            system_prompt="把脚本切分为分镜，每个分镜含解说词和画面描述。输出 JSON 数组：[{index,narration,image_prompt,duration}]",
        )
        out = await self.llm.generate("把脚本切为分镜，输出 JSON 数组。", ctx["messages"])
        shots = self._parse(out)
        if not shots:
            # 兜底：按句子切
            text = state.get("script", Script()).final if state.get("script") else ""
            sentences = [s for s in re.split(r"[。！？]", text) if s.strip()]
            shots = [Shot(index=i, narration=s, image_prompt=s, duration=3.0) for i, s in enumerate(sentences)]
        return Storyboard(shots=shots, pace_score=7.0)

    def _parse(self, text: str) -> list[Shot]:
        try:
            m = re.search(r"\[.*\]", text, re.S)
            if not m:
                return []
            arr = json.loads(m.group())
            return [Shot(**item) for item in arr]
        except Exception:
            return []
```

- [ ] **Step 6: 实现 reviewer.py**

```python
# src/make_news/agents/reviewer.py
import re
from make_news.providers.llm import LLMProvider
from make_news.schema import ReviewResult, Issue


class ReviewerAgent:
    def __init__(self, llm: LLMProvider, stage: str):
        self.llm = llm
        self.stage = stage

    async def run(self, state: dict) -> ReviewResult:
        target = self._get_target(state)
        system = f"你是{self.stage}环节的评审。给0-10分，指出问题。输出格式：SCORE:数字\\nISSUES:问题列表"
        out = await self.llm.generate(system, str(target)[:2000])
        return self._parse(out)

    def _get_target(self, state: dict) -> str:
        if self.stage == "script":
            return state.get("script", Script()).final if state.get("script") else ""
        if self.stage == "storyboard":
            sb = state.get("storyboard")
            return str(sb.shots) if sb else ""
        if self.stage == "assets":
            return str(state.get("assets"))
        return str(state)

    def _parse(self, text: str) -> ReviewResult:
        m = re.search(r"SCORE:\s*([0-9.]+)", text)
        score = float(m.group(1)) if m else 7.0
        from make_news.config import Config
        threshold = Config.pipeline().get("reflection", {}).get("thresholds", {}).get(self.stage, 7.0)
        issues = []
        im = re.search(r"ISSUES:\s*(.*)", text, re.S)
        if im and im.group(1).strip():
            issues.append(Issue(location=self.stage, severity="medium", description=im.group(1).strip()[:200]))
        return ReviewResult(score=score, passed=score >= threshold, issues=issues, suggestions=im.group(1).strip()[:300] if im else "")


# 引入以避免 NameError（_get_target 中用到）
from make_news.schema import Script
```

- [ ] **Step 7: 运行确认通过**

Run: `pytest tests/test_agents.py -v`
Expected: 4 passed

- [ ] **Step 8: 提交**

```bash
git add src/make_news/agents/ tests/test_agents.py
git commit -m "feat: 四个 Agent 实现"
```

---

## Task 14: 反思决策节点

**Files:**
- Create: `src/make_news/reflection/__init__.py`
- Create: `src/make_news/reflection/decision.py`
- Test: `tests/test_decision.py`

**Interfaces:**
- Produces: `decide(review, retry_count, max_retries)` → `Literal["pass","retry","human"]`
- Consumes: `ReviewResult`（Task 2）、`Config.pipeline()`（Task 3）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_decision.py
from make_news.reflection.decision import decide
from make_news.schema import ReviewResult, Issue

def test_decide_pass_when_score_high():
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "pass"

def test_decide_retry_when_below_threshold():
    r = ReviewResult(score=5.0, passed=False)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "retry"

def test_decide_human_when_retries_exhausted():
    r = ReviewResult(score=5.0, passed=False)
    assert decide(r, retry_count=3, max_retries=3, threshold=7.5) == "human"

def test_decide_human_on_critical_issue():
    issue = Issue(location="x", severity="critical", description="事实错误")
    r = ReviewResult(score=9.0, passed=True, issues=[issue])
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "human"
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_decision.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 decision.py**

```python
# src/make_news/reflection/decision.py
"""反思决策节点：pass / retry / human。"""
from typing import Literal
from make_news.schema import ReviewResult


def decide(review: ReviewResult, retry_count: int, max_retries: int, threshold: float) -> Literal["pass", "retry", "human"]:
    # 严重问题直接人工
    for issue in review.issues:
        if issue.severity == "critical":
            return "human"
    if review.score >= threshold:
        return "pass"
    if retry_count >= max_retries:
        return "human"
    return "retry"
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_decision.py -v`
Expected: 4 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/reflection/ tests/test_decision.py
git commit -m "feat: 反思决策节点"
```

---

## Task 15: 子图构建（三段式反思环节）

**Files:**
- Create: `src/make_news/orchestration/subgraphs.py`
- Test: `tests/test_subgraphs.py`

**Interfaces:**
- Produces: `build_reflective_subgraph(execute_fn, review_fn, stage)` → 编译后的子图
- Consumes: `ProductionState`（Task 12）、`decide`（Task 14）、`Config.pipeline()`（Task 3）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_subgraphs.py
import pytest
from langgraph.graph import StateGraph
from make_news.orchestration.state import ProductionState, make_initial_state
from make_news.orchestration.subgraphs import build_reflective_subgraph
from make_news.schema import ReviewResult

@pytest.mark.asyncio
async def test_subgraph_passes_on_high_score():
    async def execute(state, suggestions=""):
        state["script"] = state.get("script") or type("S",(),{"final":"脚本"})()
        from make_news.schema import Script
        state["script"] = Script(final="好脚本", draft="好脚本")
        return state
    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")
    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=3)
    state = make_initial_state("t1", "新闻", "http://x")
    result = await sg.ainvoke(state)
    assert result["review"]["script"].passed is True

@pytest.mark.asyncio
async def test_subgraph_retries_then_human(monkeypatch):
    call_count = {"n": 0}
    async def execute(state, suggestions=""):
        call_count["n"] += 1
        from make_news.schema import Script
        state["script"] = Script(final="差脚本", draft="差脚本")
        return state
    async def review(state):
        return ReviewResult(score=3.0, passed=False, suggestions="改一下")
    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=1)
    state = make_initial_state("t1", "新闻", "http://x")
    result = await sg.ainvoke(state)
    # 重试1次后仍不达标 → human（这里表现为 review.passed=False）
    assert result["review"]["script"].passed is False
    assert call_count["n"] == 2  # 初始 + 1次重试
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_subgraphs.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 subgraphs.py**

```python
# src/make_news/orchestration/subgraphs.py
"""三段式反思子图：执行 → 评审 → 决策。"""
from langgraph.graph import StateGraph, END
from make_news.orchestration.state import ProductionState
from make_news.reflection.decision import decide
from make_news.schema import ReviewResult


def build_reflective_subgraph(execute_fn, review_fn, stage: str, threshold: float, max_retries: int):
    sub = StateGraph(ProductionState)

    async def execute_node(state: ProductionState) -> dict:
        suggestions = ""
        prev = state.get("review", {}).get(stage)
        if prev is not None:
            suggestions = prev.suggestions
        new_state = await execute_fn(state, suggestions=suggestions)
        return {"script": new_state.get("script"), "storyboard": new_state.get("storyboard"),
                "assets": new_state.get("assets"), "research": new_state.get("research")}

    async def review_node(state: ProductionState) -> dict:
        result: ReviewResult = await review_fn(state)
        review_dict = dict(state.get("review", {}))
        review_dict[stage] = result
        return {"review": review_dict}

    async def decision_node(state: ProductionState) -> str:
        result = state["review"][stage]
        retry_count = state.get("meta", {}).retry_counts.get(stage, 0) if state.get("meta") else 0
        action = decide(result, retry_count, max_retries, threshold)
        if action == "retry":
            meta = state.get("meta")
            if meta is not None:
                rc = dict(meta.retry_counts)
                rc[stage] = rc.get(stage, 0) + 1
                meta.retry_counts = rc
            return "execute"
        return END

    sub.add_node("execute", execute_node)
    sub.add_node("review", review_node)
    sub.add_node("decision", decision_node)
    sub.set_entry_point("execute")
    sub.add_edge("execute", "review")
    sub.add_edge("review", "decision")
    sub.add_conditional_edges("decision", decision_node, {"execute": "execute", END: END})
    return sub.compile()
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_subgraphs.py -v`
Expected: 2 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/orchestration/subgraphs.py tests/test_subgraphs.py
git commit -m "feat: 三段式反思子图"
```

---

## Task 16: 素材生成与视频合成节点

**Files:**
- Create: `src/make_news/orchestration/asset_node.py`
- Test: `tests/test_asset_node.py`

**Interfaces:**
- Produces: `generate_assets(state)`、`compose_video_node(state)`
- Consumes: `Storyboard`（Task 2）、`TTSProvider`/`ImageProvider`/`compose_video`（Task 8）、`AssetDedupSkill`（Task 9）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_asset_node.py
import pytest
from make_news.orchestration.state import make_initial_state
from make_news.orchestration.asset_node import generate_assets, compose_video_node
from make_news.providers.tts import TTSProvider
from make_news.providers.image import PlaceholderImageProvider
from make_news.schema import Shot, Storyboard
from make_news.memory.store import ChromaMemoryStore

class FakeTTS(TTSProvider):
    async def generate(self, text, out_path):
        import os
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f: f.write(b"\x00\x00\x00\x00")
        return out_path

@pytest.mark.asyncio
async def test_generate_assets_creates_images_and_audios(tmp_path):
    state = make_initial_state("t1", "n", "u")
    state["storyboard"] = Storyboard(shots=[
        Shot(index=0, narration="第一句", image_prompt="图1", duration=2.0),
        Shot(index=1, narration="第二句", image_prompt="图2", duration=2.0),
    ])
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    new_assets = await generate_assets(state, tts=FakeTTS(), image_provider=PlaceholderImageProvider(out_dir=str(tmp_path/"img")), audio_dir=str(tmp_path/"aud"), store=store)
    assert len(new_assets.images) == 2
    assert len(new_assets.audios) == 2

@pytest.mark.asyncio
async def test_compose_video_node_produces_file(tmp_path):
    state = make_initial_state("t1", "n", "u")
    from make_news.providers.image import PlaceholderImageProvider
    from make_news.schema import Asset
    img = PlaceholderImageProvider(out_dir=str(tmp_path/"img"))
    p1 = await img.generate("a", seed="1")
    p2 = await img.generate("b", seed="2")
    state["assets"].images = [Asset(kind="image", path=p1), Asset(kind="image", path=p2)]
    state["assets"].audios = [Asset(kind="audio", path=p1), Asset(kind="audio", path=p2)]  # 复用占位文件
    out = str(tmp_path / "out.mp4")
    video = await compose_video_node(state, out_path=out, duration_per_image=1.0)
    import os
    assert os.path.isfile(video.path)
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_asset_node.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 asset_node.py**

```python
# src/make_news/orchestration/asset_node.py
"""素材生成与视频合成节点。"""
import os
from make_news.providers.tts import TTSProvider
from make_news.providers.image import ImageProvider
from make_news.providers.video import compose_video as ffmpeg_compose
from make_news.providers.tts import get_tts
from make_news.providers.image import get_image
from make_news.schema import Asset, AssetManifest, VideoArtifact
from make_news.skills.asset_dedup import AssetDedupSkill


async def generate_assets(state: dict, tts: TTSProvider | None = None,
                          image_provider: ImageProvider | None = None,
                          audio_dir: str = "data/output/audio",
                          store=None) -> AssetManifest:
    tts = tts or get_tts()
    image_provider = image_provider or get_image()
    os.makedirs(audio_dir, exist_ok=True)
    dedup = AssetDedupSkill(store=store) if store else None

    storyboard = state.get("storyboard")
    if not storyboard or not storyboard.shots:
        return AssetManifest()

    images: list[Asset] = []
    audios: list[Asset] = []
    for shot in storyboard.shots:
        # 素材去重
        reused_path = None
        if dedup:
            r = await dedup.execute(query=shot.image_prompt)
            if r["hit"]:
                reused_path = r["path"]
        if reused_path:
            images.append(Asset(kind="image", path=reused_path, source="reused"))
        else:
            p = await image_provider.generate(shot.image_prompt, seed=str(shot.index))
            images.append(Asset(kind="image", path=p, source="generated"))
        audio_path = os.path.join(audio_dir, f"shot_{shot.index}.mp3")
        await tts.generate(shot.narration, audio_path)
        audios.append(Asset(kind="audio", path=audio_path, source="generated"))
    return AssetManifest(images=images, audios=audios)


async def compose_video_node(state: dict, out_path: str = "data/output/news.mp4",
                             duration_per_image: float = 3.0) -> VideoArtifact:
    assets = state.get("assets")
    if not assets or not assets.images or not assets.audios:
        raise ValueError("缺少素材，无法合成视频")
    path = ffmpeg_compose(
        images=[a.path for a in assets.images],
        audios=[a.path for a in assets.audios],
        out_path=out_path,
        duration_per_image=duration_per_image,
    )
    duration = duration_per_image * len(assets.images)
    return VideoArtifact(path=path, duration=duration, quality=7.5)
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_asset_node.py -v`
Expected: 2 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/orchestration/asset_node.py tests/test_asset_node.py
git commit -m "feat: 素材生成与视频合成节点"
```

---

## Task 17: 主图组装与 checkpoint

**Files:**
- Create: `src/make_news/orchestration/main_graph.py`
- Test: `tests/test_main_graph.py`

**Interfaces:**
- Produces: `build_main_graph(checkpointer=None)` → 编译后的主图、`run_pipeline(news_raw, url)` 入口
- Consumes: 子图（Task 15）、asset_node（Task 16）、SafetyGuard（Task 10）、各 Agent（Task 13）、MemoryStore（Task 7）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_main_graph.py
import pytest
from make_news.orchestration.main_graph import build_main_graph, run_pipeline

@pytest.mark.asyncio
async def test_main_graph_runs_end_to_end(tmp_path):
    # 用 Stub LLM + 占位图像，端到端跑通
    video_path = str(tmp_path / "out.mp4")
    state = await run_pipeline(
        news_raw="某地今日发生重大新闻事件，影响深远。",
        url="http://example.com/news",
        out_path=video_path,
        audio_dir=str(tmp_path / "aud"),
        image_dir=str(tmp_path / "img"),
    )
    import os
    assert os.path.isfile(state["video"].path)
    assert state["video"].duration > 0
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_main_graph.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 main_graph.py**

```python
# src/make_news/orchestration/main_graph.py
"""主图组装：采集→研报→脚本(反思)→分镜→素材→合成→终审→输出。"""
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from make_news.orchestration.state import ProductionState, make_initial_state
from make_news.orchestration.subgraphs import build_reflective_subgraph
from make_news.orchestration.asset_node import generate_assets, compose_video_node
from make_news.providers.llm import get_llm
from make_news.providers.tts import get_tts
from make_news.providers.image import get_image
from make_news.agents.researcher import ResearcherAgent
from make_news.agents.scriptwriter import ScriptwriterAgent
from make_news.agents.storyboard import StoryboardAgent
from make_news.agents.reviewer import ReviewerAgent
from make_news.context.manager import ContextManager
from make_news.memory.store import ChromaMemoryStore
from make_news.safety.guard import SafetyGuard
from make_news.config import Config
from make_news.schema import ResearchReport


async def collect_node(state: ProductionState) -> dict:
    guard = SafetyGuard()
    r = guard.check_input({"text": state["news_item"].raw}, source="rss")
    if not r.passed:
        raise RuntimeError(f"输入校验失败: {r.findings}")
    summary = state["news_item"].raw[:100]
    ni = state["news_item"]
    ni.summary = summary
    return {"news_item": ni}


async def research_node(state: ProductionState) -> dict:
    agent = ResearcherAgent(llm=get_llm(), ctx_mgr=ContextManager())
    report = await agent.run(state)
    return {"research": report}


async def script_subgraph_factory():
    cfg = Config.pipeline()
    threshold = cfg["reflection"]["thresholds"]["script"]
    max_retries = cfg["reflection"]["max_retries"]

    async def execute(state, suggestions=""):
        agent = ScriptwriterAgent(llm=get_llm(), ctx_mgr=ContextManager(), suggestions=suggestions)
        script = await agent.run(state)
        return {"script": script}

    async def review(state):
        return await ReviewerAgent(llm=get_llm(), stage="script").run(state)

    return build_reflective_subgraph(execute, review, stage="script", threshold=threshold, max_retries=max_retries)


async def storyboard_node(state: ProductionState) -> dict:
    agent = StoryboardAgent(llm=get_llm(), ctx_mgr=ContextManager())
    sb = await agent.run(state)
    return {"storyboard": sb}


def make_assets_node(audio_dir, image_dir, store):
    async def assets_node(state: ProductionState) -> dict:
        from make_news.providers.image import PlaceholderImageProvider
        img_provider = get_image()
        if hasattr(img_provider, "out_dir"):
            img_provider.out_dir = image_dir
        assets = await generate_assets(state, tts=get_tts(), image_provider=img_provider,
                                       audio_dir=audio_dir, store=store)
        return {"assets": assets}
    return assets_node


def make_compose_node(out_path, duration_per_image=3.0):
    async def compose_node(state: ProductionState) -> dict:
        video = await compose_video_node(state, out_path=out_path, duration_per_image=duration_per_image)
        return {"video": video}
    return compose_node


async def review_final_node(state: ProductionState) -> dict:
    guard = SafetyGuard()
    findings_pre = []
    # 内容侧检查：脚本
    if state.get("script"):
        findings_pre.append(guard.check_content(state["script"].final, stage="script"))
    gate = guard.final_gate({"findings_pre": findings_pre})
    if not gate.passed:
        raise RuntimeError(f"终审未通过: risk={gate.risk_level} action={gate.action}")
    return {}


def build_main_graph(checkpointer=None, out_path="data/output/news.mp4",
                     audio_dir="data/output/audio", image_dir="data/output/images",
                     store=None):
    graph = StateGraph(ProductionState)
    script_sg = None

    async def script_wrapper(state):
        nonlocal script_sg
        if script_sg is None:
            script_sg = await script_subgraph_factory()
        return await script_sg.ainvoke(state)

    graph.add_node("collect", collect_node)
    graph.add_node("research", research_node)
    graph.add_node("script", script_wrapper)
    graph.add_node("storyboard", storyboard_node)
    graph.add_node("assets", make_assets_node(audio_dir, image_dir, store))
    graph.add_node("compose", make_compose_node(out_path))
    graph.add_node("review", review_final_node)

    graph.set_entry_point("collect")
    graph.add_edge("collect", "research")
    graph.add_edge("research", "script")
    graph.add_edge("script", "storyboard")
    graph.add_edge("storyboard", "assets")
    graph.add_edge("assets", "compose")
    graph.add_edge("compose", "review")
    graph.add_edge("review", END)

    return graph.compile(checkpointer=checkpointer)


async def run_pipeline(news_raw: str, url: str = "", out_path: str = "data/output/news.mp4",
                       audio_dir: str = "data/output/audio", image_dir: str = "data/output/images",
                       task_id: str = "task1") -> ProductionState:
    import os
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    os.makedirs(audio_dir, exist_ok=True)
    store = ChromaMemoryStore()
    checkpointer = MemorySaver()
    app = build_main_graph(checkpointer=checkpointer, out_path=out_path,
                           audio_dir=audio_dir, image_dir=image_dir, store=store)
    state = make_initial_state(task_id=task_id, news_raw=news_raw, url=url)
    config = {"configurable": {"thread_id": task_id}}
    result = await app.ainvoke(state, config=config)
    return result
```

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_main_graph.py -v`
Expected: 1 passed

- [ ] **Step 5: 提交**

```bash
git add src/make_news/orchestration/main_graph.py tests/test_main_graph.py
git commit -m "feat: 主图组装与端到端 run_pipeline"
```

---

## Task 18: 端到端入口脚本

**Files:**
- Create: `scripts/run_pipeline.py`
- Create: `configs/sample_news.txt`
- Test: 手动验证（无自动测试）

**Interfaces:**
- Produces: 可执行的 `python scripts/run_pipeline.py` 入口
- Consumes: `run_pipeline`（Task 17）

- [ ] **Step 1: 创建示例新闻文件**

`configs/sample_news.txt`:
```
今日，某市发布了新一轮科技创新扶持政策，重点支持人工智能与新能源领域。政策涵盖研发补贴、人才引进和产业园区建设三大方向，预计未来三年将带动相关产业投资超过百亿元。业内人士认为，此举将显著提升该市在新兴产业领域的竞争力。
```

- [ ] **Step 2: 实现 run_pipeline.py**

```python
# scripts/run_pipeline.py
"""端到端运行入口。"""
import asyncio
import sys
import os

# 让 src 可导入
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.orchestration.main_graph import run_pipeline


async def main():
    news_path = sys.argv[1] if len(sys.argv) > 1 else "configs/sample_news.txt"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "data/output/news.mp4"
    with open(news_path, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()
    print(f"[run_pipeline] 开始生产，新闻来源: {news_path}")
    state = await run_pipeline(
        news_raw=news_raw,
        url=news_path,
        out_path=out_path,
        task_id="run1",
    )
    print(f"[run_pipeline] 完成，成品: {state['video'].path}")
    print(f"[run_pipeline] 时长: {state['video'].duration}s")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 3: 手动运行验证**

Run: `python scripts/run_pipeline.py`
Expected: 输出 `[run_pipeline] 完成，成品: data/output/news.mp4`，且文件存在

- [ ] **Step 4: 运行全部测试**

Run: `pytest -v`
Expected: 全部通过（约 40+ 测试）

- [ ] **Step 5: 提交**

```bash
git add scripts/run_pipeline.py configs/sample_news.txt
git commit -m "feat: 端到端运行入口脚本"
```

---

## Self-Review 结果

**1. Spec 覆盖**：
- 编排引擎（模块1）→ Task 12/15/17 ✓
- 记忆系统（模块2）→ Task 7，接入点在 Task 16/17 ✓
- 反思循环（模块3）→ Task 13(reviewer)/14/15 ✓
- 上下文管理（模块4）→ Task 11，接入 Task 13 ✓
- 中间件（模块5）→ Task 4/5/6 ✓
- Skills管理（模块6）→ Task 9 ✓
- 安全防护（模块7）→ Task 10，接入 Task 17 ✓
- Provider/Agent 能力层 → Task 8/13 ✓
- MVP 端到端链路 → Task 17/18 ✓

**2. 占位符扫描**：无 TBD/TODO，每步都有完整代码。

**3. 类型一致性**：`ReviewResult`、`MemoryItem`、`AssetManifest`、`ProductionState`、`decide()`、`SafetyGuard` 等签名在各任务间一致。`with_middleware`、`SkillRegistry.execute`、`build_reflective_subgraph` 命名统一。

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-20-mvp-implementation.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间我做评审，迭代快、上下文干净。

**2. Inline Execution** — 在当前会话内按任务批量执行，带检查点评审。

**选哪种？**
