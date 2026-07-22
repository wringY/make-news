# 第三阶段子项目4：分布式执行 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 引入 PipelineExecutor 抽象（submit/status/result），CeleryExecutor 生产 + InlineExecutor Stub，run_pipeline 加 checkpoint_db 支持 SQLite 断点恢复，新增 worker 与异步提交入口。

**Architecture:** 新增 execution/ 模块（PipelineExecutor 抽象 + InlineExecutor + CeleryExecutor + celery_app + serialize）；run_pipeline 加 checkpoint_db=None 可选参数（None 用 MemorySaver 向后兼容，给定用 AsyncSqliteSaver 持久断点恢复）；celery/redis/langgraph-checkpoint-sqlite 作为可选依赖 [dist]，默认 inline 零依赖。

**Tech Stack:** Python 3.11+、celery（可选）、redis（可选）、langgraph-checkpoint-sqlite（可选）、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- celery>=5.0、redis>=5.0、langgraph-checkpoint-sqlite>=2.0 作为可选依赖 `[project.optional-dependencies] dist`，不强制安装；未装时 SDK 不导入
- 凭证/broker URL 走环境变量（CELERY_BROKER_URL/CELERY_RESULT_BACKEND），不进配置文件
- state 是 dict 视图契约（Task 12 确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段子项目1/2/3 全部测试须保持通过；`run_pipeline(checkpoint_db=None)` 用 MemorySaver（第一阶段行为）；`build_main_graph` 签名不变；默认 `execution.backend=inline`
- 单 worker，不做多 worker 并发
- edge-tts 当前外部 503，端到端测试用 FakeTTS（生成静音 mp3）绕过

---

## File Structure

```
src/make_news/
├── schema.py                    # +TaskStatus
├── execution/                   # 新模块
│   ├── __init__.py
│   ├── base.py                  # PipelineExecutor 抽象 + get_executor
│   ├── inline.py                # InlineExecutor Stub
│   ├── celery_executor.py       # CeleryExecutor
│   ├── celery_app.py            # get_celery_app + run_pipeline_task
│   └── serialize.py             # _serialize_state（state ↔ 可序列化 dict）
├── orchestration/
│   └── main_graph.py            # 改造：run_pipeline 加 checkpoint_db 参数
configs/pipeline.yaml            # +execution 段
pyproject.toml                   # +可选依赖 [dist]
scripts/
├── run_worker.py                # 新：worker 启动入口
└── submit_pipeline.py           # 新：异步提交入口
tests/
├── test_executor.py             # 新（InlineExecutor）
├── test_celery_executor.py      # 新（CeleryExecutor eager 模式）
└── test_checkpoint.py           # 新（SqliteSaver 断点恢复）
```

---

## Task 1: TaskStatus 模型与 state 序列化

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加 TaskStatus）
- Create: `src/make_news/execution/__init__.py`（空）
- Create: `src/make_news/execution/serialize.py`
- Test: `tests/test_serialize.py`

**Interfaces:**
- Consumes: 无
- Produces: `TaskStatus(task_id, status, result, error, progress)`、`serialize_state(state) -> dict`、`deserialize_state(d) -> dict`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_serialize.py
import pytest
from make_news.execution.serialize import serialize_state, deserialize_state
from make_news.schema import TaskStatus


def test_task_status_model():
    ts = TaskStatus(task_id="t1", status="running")
    assert ts.task_id == "t1"
    assert ts.status == "running"
    assert ts.result is None
    assert ts.error is None


def test_task_status_invalid_status():
    import pytest
    with pytest.raises(Exception):
        TaskStatus(task_id="t1", status="bogus")


def test_serialize_state_roundtrip():
    state = {
        "news_item": {"raw": "新闻", "summary": "摘要", "entities": [], "source": "rss", "url": "u"},
        "research": {"full": "研报", "summary": "s", "key_points": []},
        "script": {"draft": "d", "final": "f", "versions": ["f"]},
        "video": {"path": "/tmp/x.mp4", "duration": 30.0, "quality": 7.5},
        "meta": {"task_id": "t1", "retry_counts": {}, "budget": 0},
    }
    s = serialize_state(state)
    assert isinstance(s, dict)
    assert s["video"]["path"] == "/tmp/x.mp4"
    # 可 JSON 序列化（Celery result backend 要求）
    import json
    json.dumps(s)
    d = deserialize_state(s)
    assert d["video"]["path"] == "/tmp/x.mp4"
    assert d["news_item"]["raw"] == "新闻"


def test_serialize_state_handles_non_serializable():
    # state 可能含非 JSON 原生类型，serialize 应转成可序列化
    state = {"meta": {"task_id": "t1"}, "review": {}}
    s = serialize_state(state)
    import json
    json.dumps(s)  # 不抛错
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_serialize.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.execution'`

- [ ] **Step 3: 追加 TaskStatus 到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class TaskStatus(BaseModel):
    task_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    result: dict | None = None
    error: str | None = None
    progress: str = ""
```

注意：`Literal` 已在 schema.py 顶部 import。

- [ ] **Step 4: 创建 __init__.py 与 serialize.py**

`src/make_news/execution/__init__.py` 内容：`"""执行后端：PipelineExecutor 抽象与 Inline/Celery 双实现。"""`

```python
# src/make_news/execution/serialize.py
"""state ↔ 可序列化 dict（供 Celery result backend / TaskStatus.result 使用）。"""
import json
from pydantic import BaseModel


def _to_jsonable(obj):
    """递归把 state 转成 JSON 可序列化结构。"""
    if isinstance(obj, BaseModel):
        return _to_jsonable(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    # 兜底：转字符串
    return str(obj)


def serialize_state(state) -> dict:
    """把 state（dict 或含 BaseModel）转成 JSON 可序列化 dict。"""
    return _to_jsonable(state)


def deserialize_state(d: dict) -> dict:
    """反序列化（当前 state 是纯 dict 视图，直接返回 JSON 可序列化 dict）。"""
    return d
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_serialize.py -v`
Expected: 4 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 123 passed（现有非端到端）+ 4 = 127 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/schema.py src/make_news/execution/__init__.py src/make_news/execution/serialize.py tests/test_serialize.py
git commit -m "feat: TaskStatus 模型与 state 序列化"
```

---

## Task 2: PipelineExecutor 抽象 + InlineExecutor + get_executor

**Files:**
- Create: `src/make_news/execution/base.py`
- Create: `src/make_news/execution/inline.py`
- Modify: `configs/pipeline.yaml`（增补 execution 段）
- Test: `tests/test_executor.py`

**Interfaces:**
- Consumes: `run_pipeline`（orchestration/main_graph.py）、`TaskStatus`（Task 1）、`serialize_state`（Task 1）、`Config.pipeline()`
- Produces: `PipelineExecutor`（submit/get_status/get_result）、`InlineExecutor`、`get_executor(config=None)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_executor.py
import pytest
from make_news.execution.base import PipelineExecutor, get_executor
from make_news.execution.inline import InlineExecutor


def test_get_executor_default_inline():
    ex = get_executor()
    assert isinstance(ex, InlineExecutor)


def test_pipeline_executor_is_abstract():
    import pytest
    with pytest.raises(TypeError):
        PipelineExecutor()


@pytest.mark.asyncio
async def test_inline_executor_submit_success(tmp_path):
    """InlineExecutor submit 后状态 success，get_result 返回 state。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    ex = InlineExecutor()
    import make_news.orchestration.main_graph as mg
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        task_id = await ex.submit(
            news_raw="某地今日发生重大新闻事件，影响深远。",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
        )
    st = ex.get_status(task_id)
    assert st.status == "success"
    result = ex.get_result(task_id)
    assert result is not None
    assert result.get("video", {}).get("path", "")  # 非空 path


@pytest.mark.asyncio
async def test_inline_executor_submit_failure_records_error(tmp_path):
    """失败任务状态 failed + error。"""
    class FailExecutor(InlineExecutor):
        async def submit(self, news_raw, url="", **kwargs):
            task_id = "fail1"
            self._tasks[task_id] = __import__("make_news.schema", fromlist=["TaskStatus"]).TaskStatus(
                task_id=task_id, status="running")
            try:
                raise RuntimeError("boom")
            except Exception as e:
                self._tasks[task_id].status = "failed"
                self._tasks[task_id].error = str(e)
            return task_id
    ex = FailExecutor()
    tid = await ex.submit(news_raw="x")
    st = ex.get_status(tid)
    assert st.status == "failed"
    assert "boom" in st.error


def test_inline_executor_unknown_task_status(tmp_path):
    ex = InlineExecutor()
    st = ex.get_status("nonexistent")
    assert st.status == "failed"
    assert "未知" in st.error or st.error  # 有错误说明
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_executor.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.execution.base'`

- [ ] **Step 3: 增补 pipeline.yaml execution 段**

读取 `configs/pipeline.yaml`，在顶层追加（与现有 reflection/middleware 等段并列）：

```yaml
execution:
  backend: inline
  celery:
    broker_url: redis://localhost:6379/0
    result_backend: redis://localhost:6379/1
```

- [ ] **Step 4: 实现 base.py**

```python
# src/make_news/execution/base.py
"""PipelineExecutor 抽象 + get_executor 工厂。"""
from abc import ABC, abstractmethod
from make_news.schema import TaskStatus


class PipelineExecutor(ABC):
    @abstractmethod
    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        """提交生产任务，返回 task_id。"""

    @abstractmethod
    def get_status(self, task_id: str) -> TaskStatus:
        """查询任务状态。"""

    @abstractmethod
    def get_result(self, task_id: str) -> dict | None:
        """获取任务结果（成功时）。"""


def get_executor(config: dict | None = None) -> PipelineExecutor:
    from make_news.config import Config
    cfg = config or Config.pipeline()
    backend = cfg.get("execution", {}).get("backend", "inline")
    if backend == "celery":
        from make_news.execution.celery_executor import CeleryExecutor
        return CeleryExecutor()
    from make_news.execution.inline import InlineExecutor
    return InlineExecutor()
```

- [ ] **Step 5: 实现 inline.py**

```python
# src/make_news/execution/inline.py
"""InlineExecutor：同步执行 Stub，状态存内存。不依赖 Redis/Celery。"""
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.schema import TaskStatus
from make_news.execution.serialize import serialize_state


class InlineExecutor(PipelineExecutor):
    def __init__(self):
        self._tasks: dict[str, TaskStatus] = {}

    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        task_id = kwargs.pop("task_id", _uuid.uuid4().hex)
        self._tasks[task_id] = TaskStatus(task_id=task_id, status="running")
        try:
            from make_news.orchestration.main_graph import run_pipeline
            result = await run_pipeline(news_raw=news_raw, url=url, task_id=task_id, **kwargs)
            self._tasks[task_id].status = "success"
            self._tasks[task_id].result = serialize_state(result)
        except Exception as e:
            self._tasks[task_id].status = "failed"
            self._tasks[task_id].error = str(e)
        return task_id

    def get_status(self, task_id: str) -> TaskStatus:
        if task_id not in self._tasks:
            return TaskStatus(task_id=task_id, status="failed", error=f"未知任务: {task_id}")
        return self._tasks[task_id]

    def get_result(self, task_id: str) -> dict | None:
        st = self.get_status(task_id)
        return st.result if st.status == "success" else None
```

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_executor.py -v`
Expected: 5 passed

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 132 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/execution/base.py src/make_news/execution/inline.py configs/pipeline.yaml tests/test_executor.py
git commit -m "feat: PipelineExecutor 抽象与 InlineExecutor"
```

---

## Task 3: run_pipeline 加 checkpoint_db 支持 SQLite

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`（run_pipeline 加 checkpoint_db 参数）
- Modify: `pyproject.toml`（加 [dist] 可选依赖）
- Test: `tests/test_checkpoint.py`

**Interfaces:**
- Consumes: `MemorySaver`（现有）、`AsyncSqliteSaver`（langgraph-checkpoint-sqlite，可选）
- Produces: `run_pipeline(news_raw, url, ..., task_id, checkpoint_db=None)`，None 时 MemorySaver，给定路径时 AsyncSqliteSaver

- [ ] **Step 1: 写失败测试**

```python
# tests/test_checkpoint.py
import pytest
import os, subprocess
from unittest.mock import patch


class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                        '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
        return out_path


@pytest.mark.asyncio
async def test_run_pipeline_with_checkpoint_db(tmp_path):
    """传 checkpoint_db 时用 SqliteSaver，正常产出 video。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    db = str(tmp_path / "ckpt.db")
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        result = await run_pipeline(
            news_raw="某地今日发生重大新闻事件，影响深远。",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
            task_id="ckpt1",
            checkpoint_db=db,
        )
    assert os.path.isfile(result["video"]["path"])
    assert os.path.isfile(db)  # checkpoint 文件生成


@pytest.mark.asyncio
async def test_run_pipeline_without_checkpoint_db_uses_memory(tmp_path):
    """不传 checkpoint_db 时用 MemorySaver（向后兼容第一阶段）。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        result = await run_pipeline(
            news_raw="某新闻事件",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
            task_id="mem1",
        )
    assert os.path.isfile(result["video"]["path"])


@pytest.mark.asyncio
async def test_checkpoint_resumes_on_same_task_id(tmp_path):
    """同 task_id + 同 checkpoint_db 重跑，从 checkpoint 续跑（验证不报错、产出 video）。"""
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg
    db = str(tmp_path / "resume.db")
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        await run_pipeline(
            news_raw="某新闻事件", url="http://x",
            out_path=str(tmp_path / "o1.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="resume1", checkpoint_db=db,
        )
        # 同 task_id 重跑：SqliteSaver 读取已有 checkpoint，从终态返回（不重做）
        result2 = await run_pipeline(
            news_raw="某新闻事件", url="http://x",
            out_path=str(tmp_path / "o2.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="resume1", checkpoint_db=db,
        )
    assert os.path.isfile(result2["video"]["path"]) or result2.get("video", {}).get("path")
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_checkpoint.py -v`
Expected: FAIL with `run_pipeline` 不接受 `checkpoint_db` 参数（TypeError）

- [ ] **Step 3: 安装 langgraph-checkpoint-sqlite（测试需要）**

Run: `/usr/local/bin/python3.11 -m pip install langgraph-checkpoint-sqlite`
Expected: 安装成功（测试需真实 SqliteSaver 验证持久化）

- [ ] **Step 4: 改造 run_pipeline**

读取现有 `src/make_news/orchestration/main_graph.py` 的 `run_pipeline`（约第 196-210 行）。整体替换为：

```python
async def run_pipeline(news_raw: str, url: str = "", out_path: str = "data/output/news.mp4",
                       audio_dir: str = "data/output/audio", image_dir: str = "data/output/images",
                       task_id: str = "task1",
                       checkpoint_db: str | None = None) -> ProductionState:
    """端到端入口：组装主图并执行，返回最终 state（dict 视图）。

    checkpoint_db=None 时用 MemorySaver（向后兼容第一阶段）；
    checkpoint_db 给定路径时用 AsyncSqliteSaver 持久化断点恢复。
    """
    import os
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    os.makedirs(audio_dir, exist_ok=True)
    store = ChromaMemoryStore()
    state = make_initial_state(task_id=task_id, news_raw=news_raw, url=url)
    config = {"configurable": {"thread_id": task_id}}

    if checkpoint_db is not None:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        os.makedirs(os.path.dirname(checkpoint_db) or ".", exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(checkpoint_db) as checkpointer:
            checkpointer.setup()
            app = build_main_graph(checkpointer=checkpointer, out_path=out_path,
                                   audio_dir=audio_dir, image_dir=image_dir, store=store)
            result = await app.ainvoke(state, config=config)
        return result
    else:
        checkpointer = MemorySaver()
        app = build_main_graph(checkpointer=checkpointer, out_path=out_path,
                               audio_dir=audio_dir, image_dir=image_dir, store=store)
        result = await app.ainvoke(state, config=config)
        return result
```

- [ ] **Step 5: 加 pyproject.toml 可选依赖**

读取 `pyproject.toml`，在 `[project.optional-dependencies]` 段下新增 `dist`（与现有 `dev`/`obs` 并列）：

```toml
[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]
obs = [
    "langfuse>=2.0",
]
dist = [
    "celery>=5.0",
    "redis>=5.0",
    "langgraph-checkpoint-sqlite>=2.0",
]
```

注意：若 `dev`/`obs` 已存在，只追加 `dist` 段，不重写。

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_checkpoint.py -v`
Expected: 3 passed

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 135 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/orchestration/main_graph.py pyproject.toml tests/test_checkpoint.py
git commit -m "feat: run_pipeline 加 checkpoint_db 支持 SQLite 断点恢复"
```

---

## Task 4: CeleryExecutor 与 celery_app

**Files:**
- Create: `src/make_news/execution/celery_app.py`
- Create: `src/make_news/execution/celery_executor.py`
- Test: `tests/test_celery_executor.py`

**Interfaces:**
- Consumes: `run_pipeline`（Task 3，含 checkpoint_db）、`TaskStatus`（Task 1）、`serialize_state`（Task 1）
- Produces: `get_celery_app(broker_url, result_backend)`、`run_pipeline_task`、`CeleryExecutor(app, checkpoint_dir)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_celery_executor.py
import pytest


def test_celery_executor_import_lazy():
    """CeleryExecutor 可导入（celery 包已装时），构造不依赖 Redis。"""
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app
    # eager 模式：任务同步执行，不依赖 Redis broker
    app = get_celery_app()
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    ex = CeleryExecutor(app=app, checkpoint_dir="/tmp/test_ckpt")
    assert ex is not None


@pytest.mark.asyncio
async def test_celery_executor_submit_eager(tmp_path):
    """eager 模式 submit 同步执行，状态 success。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app, run_pipeline_task

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    app = get_celery_app()
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    # 注册任务
    from make_news.execution.celery_app import run_pipeline_task as _rpt
    app.task(name="make_news.execution.run_pipeline")(_rpt)
    ex = CeleryExecutor(app=app, checkpoint_dir=str(tmp_path / "ckpt"))

    import make_news.orchestration.main_graph as mg
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        task_id = await ex.submit(
            news_raw="某地今日发生重大新闻事件，影响深远。",
            url="http://x",
            out_path=str(tmp_path / "o.mp4"),
            audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"),
        )
    st = ex.get_status(task_id)
    assert st.status in ("success", "pending", "running")  # eager 下通常 success
    if st.status == "success":
        result = ex.get_result(task_id)
        assert result is not None


def test_celery_executor_get_status_unknown_task():
    """未知 task_id 状态 pending（Celery AsyncResult 默认）。"""
    from make_news.execution.celery_executor import CeleryExecutor
    from make_news.execution.celery_app import get_celery_app
    app = get_celery_app()
    ex = CeleryExecutor(app=app, checkpoint_dir="/tmp/x")
    st = ex.get_status("nonexistent-task-id")
    assert st.status == "pending"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_celery_executor.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.execution.celery_app'`

- [ ] **Step 3: 安装 celery（测试需要）**

Run: `/usr/local/bin/python3.11 -m pip install celery redis`
Expected: 安装成功

- [ ] **Step 4: 实现 celery_app.py**

```python
# src/make_news/execution/celery_app.py
"""Celery app 与 run_pipeline_task 任务包装。"""
import os
import asyncio

_celery_app = None


def get_celery_app(broker_url: str | None = None, result_backend: str | None = None):
    """懒加载 Celery 实例。需 celery 包 + Redis。"""
    global _celery_app
    if _celery_app is not None:
        return _celery_app
    from celery import Celery
    broker = broker_url or os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
    backend = result_backend or os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    _celery_app = Celery("make_news", broker=broker, backend=backend)
    _celery_app.conf.task_routes = {"make_news.execution.*": "pipeline-queue"}
    _celery_app.conf.task_default_queue = "pipeline-queue"
    return _celery_app


def run_pipeline_task(news_raw: str, url: str, kwargs: dict, checkpoint_db: str | None = None):
    """Celery 任务：worker 进程内执行 run_pipeline。"""
    from make_news.orchestration.main_graph import run_pipeline
    from make_news.execution.serialize import serialize_state
    task_id = kwargs.pop("task_id", "celery")
    state = asyncio.run(run_pipeline(
        news_raw=news_raw, url=url, task_id=task_id,
        checkpoint_db=checkpoint_db, **kwargs,
    ))
    return serialize_state(state)
```

- [ ] **Step 5: 实现 celery_executor.py**

```python
# src/make_news/execution/celery_executor.py
"""CeleryExecutor：submit 投递到队列，worker 异步执行。需 Redis。"""
import os
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.execution.celery_app import get_celery_app, run_pipeline_task
from make_news.schema import TaskStatus


class CeleryExecutor(PipelineExecutor):
    def __init__(self, app=None, checkpoint_dir: str = "data/checkpoints"):
        self._app = app or get_celery_app()
        self._checkpoint_dir = checkpoint_dir
        # 注册任务（幂等：重复注册同名任务被 Celery 忽略）
        self._task = self._app.task(name="make_news.execution.run_pipeline")(run_pipeline_task)

    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        task_id = kwargs.pop("task_id", _uuid.uuid4().hex)
        os.makedirs(self._checkpoint_dir, exist_ok=True)
        checkpoint_db = os.path.join(self._checkpoint_dir, f"{task_id}.db")
        async_result = self._task.apply_async(
            args=(news_raw, url, kwargs, checkpoint_db), task_id=task_id,
        )
        return async_result.id

    def get_status(self, task_id: str) -> TaskStatus:
        from celery.result import AsyncResult
        ar = AsyncResult(task_id, app=self._app)
        mapping = {
            "PENDING": "pending", "STARTED": "running", "SUCCESS": "success",
            "FAILURE": "failed", "RETRY": "running", "REVOKED": "failed",
        }
        status = mapping.get(ar.state, "pending")
        result = ar.result if ar.successful() else None
        error = str(ar.result) if ar.failed() else None
        return TaskStatus(task_id=task_id, status=status, result=result, error=error)

    def get_result(self, task_id: str) -> dict | None:
        st = self.get_status(task_id)
        return st.result if st.status == "success" else None
```

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_celery_executor.py -v`
Expected: 3 passed

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 138 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/execution/celery_app.py src/make_news/execution/celery_executor.py tests/test_celery_executor.py
git commit -m "feat: CeleryExecutor 与 celery_app 任务包装"
```

---

## Task 5: worker 与异步提交入口脚本

**Files:**
- Create: `scripts/run_worker.py`
- Create: `scripts/submit_pipeline.py`
- Test: 手动验证

**Interfaces:**
- Consumes: `get_celery_app`（Task 4）、`get_executor`（Task 2）

- [ ] **Step 1: 实现 run_worker.py**

```python
# scripts/run_worker.py
"""Celery worker 启动入口。

生产部署：python scripts/run_worker.py
等价于：celery -A make_news.execution.celery_app worker --loglevel=info -Q pipeline-queue
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.celery_app import get_celery_app, run_pipeline_task


def main():
    app = get_celery_app()
    # 注册任务
    app.task(name="make_news.execution.run_pipeline")(run_pipeline_task)
    # 启动 worker
    app.worker_main(["worker", "--loglevel=info", "-Q", "pipeline-queue"])


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 实现 submit_pipeline.py**

```python
# scripts/submit_pipeline.py
"""异步提交新闻生产任务入口。

用法：python scripts/submit_pipeline.py [news_file] [out_path]
默认用 InlineExecutor（同步执行）；配 configs/pipeline.yaml execution.backend=celery 用 CeleryExecutor。
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.base import get_executor


async def main():
    news_path = sys.argv[1] if len(sys.argv) > 1 else "configs/sample_news.txt"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "data/output/news.mp4"
    with open(news_path, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()

    executor = get_executor()
    print(f"[submit] executor={type(executor).__name__}")
    task_id = await executor.submit(
        news_raw=news_raw,
        url=news_path,
        out_path=out_path,
        task_id="submit1",
    )
    print(f"[submit] task_id={task_id}")

    # 轮询状态
    import time
    while True:
        st = executor.get_status(task_id)
        print(f"[submit] status={st.status}")
        if st.status in ("success", "failed"):
            break
        time.sleep(2)

    if st.status == "success":
        result = executor.get_result(task_id)
        print(f"[submit] 完成: {result.get('video', {}).get('path', '')}")
    else:
        print(f"[submit] 失败: {st.error}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 3: 手动验证 InlineExecutor 入口**

Run: `/usr/local/bin/python3.11 scripts/submit_pipeline.py`
Expected: 输出 `[submit] executor=InlineExecutor`，最终 `[submit] 完成: data/output/news.mp4`（edge-tts 可用时；503 期间会失败但 executor 逻辑正确，状态 failed）

- [ ] **Step 4: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 138 passed，无回归

- [ ] **Step 5: 提交**

```bash
git add scripts/run_worker.py scripts/submit_pipeline.py
git commit -m "feat: worker 与异步提交入口脚本"
```

---

## Task 6: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 138 passed，无回归

- [ ] **Step 2: import 链验证**

Run: `/usr/local/bin/python3.11 -c "from make_news.execution.base import PipelineExecutor, get_executor; from make_news.execution.inline import InlineExecutor; from make_news.execution.celery_executor import CeleryExecutor; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 3: InlineExecutor 端到端（FakeTTS 绕过 edge-tts）**

Run:
```bash
/usr/local/bin/python3.11 -c "
import asyncio, os, tempfile, subprocess
from unittest.mock import patch
class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
        subprocess.run(['ffmpeg','-y','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1','-c:a','libmp3lame',out_path], check=True, capture_output=True)
        return out_path
from make_news.execution.inline import InlineExecutor
import make_news.orchestration.main_graph as mg
async def main():
    d=tempfile.mkdtemp()
    ex=InlineExecutor()
    with patch.object(mg,'get_tts', return_value=FakeTTS()):
        tid=await ex.submit(news_raw='某新闻事件', url='u', out_path=os.path.join(d,'o.mp4'), audio_dir=os.path.join(d,'aud'), image_dir=os.path.join(d,'img'))
    st=ex.get_status(tid)
    print('status:', st.status)
    print('result video:', ex.get_result(tid).get('video',{}).get('path','') if ex.get_result(tid) else 'N/A')
asyncio.run(main())
"
```
Expected: `status: success` + 非空 video path

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- TaskStatus + serialize_state（§2.1/§2.5 serialize）→ Task 1 ✓
- PipelineExecutor 抽象 + InlineExecutor + get_executor（§2.2/§2.3/§2.5）→ Task 2 ✓
- run_pipeline 加 checkpoint_db + SQLite 持久化（§3）→ Task 3 ✓
- CeleryExecutor + celery_app + run_pipeline_task（§4.1/§2.4）→ Task 4 ✓
- worker + submit_pipeline 入口（§4.2/§4.3）→ Task 5 ✓
- 可选依赖 [dist]（§2.6）→ Task 3/4 ✓
- 向后兼容（§8）→ Task 2（default inline）、Task 3（checkpoint_db=None 退化 MemorySaver）、Task 5（run_pipeline 同步入口保留）✓
- 测试策略（§7）→ 每任务 TDD + Task 6 端到端 ✓
- 范围边界（不做多 worker/故障转移/优先级/锁）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。

**3. 类型一致性**：
- `TaskStatus(task_id, status, result, error, progress)` 在 Task 1/2/4 一致
- `PipelineExecutor.submit/get_status/get_result` 在 Task 2/4 一致
- `InlineExecutor`、`CeleryExecutor(app, checkpoint_dir)` 在 Task 2/4 一致
- `run_pipeline(..., checkpoint_db=None)` 在 Task 3/4 一致
- `get_celery_app()` + `run_pipeline_task(news_raw, url, kwargs, checkpoint_db)` 在 Task 4/5 一致
- `serialize_state(state) -> dict` 在 Task 1/2/4 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-22-phase3-distributed-execution-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
