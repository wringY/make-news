# 第三阶段子项目4：分布式执行（Redis/Celery）— 设计文档

- **日期**：2026-07-22
- **状态**：已确认（待用户审阅）
- **定位**：第三阶段（扩展能力与规模）的第四个也是最后一个子项目。引入分布式执行能力：任务队列异步化 + SQLite checkpoint 断点恢复。单 worker，不做多 worker 并发。

---

## 1. 概述

### 1.1 目标

当前 run_pipeline 是单进程同步 async 执行，长任务（几分钟到几十分钟）阻塞调用方，且中途崩溃需整个重跑。本子项目：
- 引入 `PipelineExecutor` 抽象（submit/status/result），CeleryExecutor 生产实现 + InlineExecutor Stub。
- run_pipeline 包装成 Celery 任务，提交后立即返回 task_id，worker 异步执行。
- checkpoint 从 MemorySaver 升级到 SqliteSaver，worker 崩溃后从断点恢复。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 分布式深度 | D：异步化 + 持久化断点恢复，不做多 worker 并发 |
| Celery/Redis 依赖方式 | A：执行后端抽象 + Celery 实现 + Inline Stub |
| checkpoint 存储 | A：SQLite（SqliteSaver） |
| 整体方案 | A：执行后端抽象 + Celery/Inline 双实现 + SQLite checkpoint |

### 1.3 不在本子项目范围

- 多 worker 并发水平扩展（D 已排除）
- worker 故障转移/负载均衡（单 worker）
- 任务优先级/定时调度（YAGNI）
- 任务结果清理（YAGNI）
- 分布式锁/幂等性处理（单 worker 无并发，无需）

### 1.4 与前阶段的关系

- 复用第一阶段 run_pipeline / build_main_graph（checkpointer 参数已支持任意 checkpointer）。
- run_pipeline 加 `checkpoint_db=None` 可选参数，None 时 MemorySaver（向后兼容第一阶段）。
- run_pipeline 同步入口保留，新增 PipelineExecutor 异步提交/查询入口，两者共存。
- celery/redis/langgraph-checkpoint-sqlite 作为可选依赖 `.[dist]`，未装时 SDK 不导入。

---

## 2. 模块 1：PipelineExecutor 抽象与双实现

### 2.1 TaskStatus 模型

加到 `schema.py`：

```python
class TaskStatus(BaseModel):
    task_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    result: dict | None = None
    error: str | None = None
    progress: str = ""
```

### 2.2 PipelineExecutor 抽象

新建 `src/make_news/execution/base.py`：

```python
class PipelineExecutor(ABC):
    @abstractmethod
    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str: ...
    @abstractmethod
    def get_status(self, task_id: str) -> TaskStatus: ...
    @abstractmethod
    def get_result(self, task_id: str) -> dict | None: ...
```

### 2.3 InlineExecutor（开发/测试 Stub）

新建 `src/make_news/execution/inline.py`：

```python
class InlineExecutor(PipelineExecutor):
    """同步执行 Stub：submit 直接跑完，状态存内存 dict。不依赖 Redis/Celery。"""
    def __init__(self):
        self._tasks: dict[str, TaskStatus] = {}

    async def submit(self, news_raw, url="", **kwargs) -> str:
        task_id = kwargs.pop("task_id", uuid4().hex)
        self._tasks[task_id] = TaskStatus(task_id=task_id, status="running")
        try:
            result = await run_pipeline(news_raw=news_raw, url=url, task_id=task_id, **kwargs)
            self._tasks[task_id].status = "success"
            self._tasks[task_id].result = _serialize_state(result)
        except Exception as e:
            self._tasks[task_id].status = "failed"
            self._tasks[task_id].error = str(e)
        return task_id

    def get_status(self, task_id) -> TaskStatus: ...
    def get_result(self, task_id) -> dict | None: ...
```

- submit 内部 await run_pipeline（同步语义但走 async），状态存内存。
- 零外部依赖，开发/测试用。

### 2.4 CeleryExecutor（生产）

新建 `src/make_news/execution/celery_executor.py`：

```python
class CeleryExecutor(PipelineExecutor):
    """Celery 实现：submit 投递任务到队列，worker 异步执行。需 Redis。"""
    def __init__(self, app=None, checkpoint_dir="data/checkpoints"):
        self._app = app or get_celery_app()
        self._checkpoint_dir = checkpoint_dir

    async def submit(self, news_raw, url="", **kwargs) -> str:
        task_id = uuid4().hex
        checkpoint_db = os.path.join(self._checkpoint_dir, f"{task_id}.db")
        os.makedirs(self._checkpoint_dir, exist_ok=True)
        async_result = run_pipeline_task.apply_async(
            args=(news_raw, url, kwargs, checkpoint_db), task_id=task_id)
        return async_result.id

    def get_status(self, task_id) -> TaskStatus:
        from celery.result import AsyncResult
        ar = AsyncResult(task_id, app=self._app)
        mapping = {"PENDING": "pending", "STARTED": "running", "SUCCESS": "success",
                   "FAILURE": "failed", "RETRY": "running"}
        status = mapping.get(ar.state, "pending")
        result = ar.result if ar.successful() else None
        error = str(ar.result) if ar.failed() else None
        return TaskStatus(task_id=task_id, status=status, result=result, error=error)

    def get_result(self, task_id) -> dict | None:
        st = self.get_status(task_id)
        return st.result if st.status == "success" else None
```

- SDK 懒加载：`from celery import Celery` 在 get_celery_app 内，未装 celery 不导入。

### 2.5 get_executor 工厂

```python
def get_executor(config=None) -> PipelineExecutor:
    cfg = config or Config.pipeline()
    backend = cfg.get("execution", {}).get("backend", "inline")
    if backend == "celery":
        return CeleryExecutor()
    return InlineExecutor()
```

### 2.6 配置与依赖

- `pyproject.toml` 加可选依赖 `[project.optional-dependencies] dist = ["celery>=5.0", "redis>=5.0", "langgraph-checkpoint-sqlite>=2.0"]`。
- `configs/pipeline.yaml` 加 `execution` 段：
```yaml
execution:
  backend: inline  # inline | celery
  celery:
    broker_url: redis://localhost:6379/0
    result_backend: redis://localhost:6379/1
```

---

## 3. 模块 2：SQLite checkpoint 持久化

### 3.1 SqliteSaver 接入

run_pipeline 加 `checkpoint_db` 可选参数：

```python
async def run_pipeline(news_raw, url="", out_path=..., task_id="task1",
                       checkpoint_db: str | None = None) -> ProductionState:
    if checkpoint_db is not None:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        checkpointer = AsyncSqliteSaver.from_conn_string(checkpoint_db)
        async with checkpointer as cp:
            cp.setup()
            app = build_main_graph(checkpointer=cp, ...)
            return await app.ainvoke(state, config={"configurable": {"thread_id": task_id}})
    else:
        checkpointer = MemorySaver()
        app = build_main_graph(checkpointer=checkpointer, ...)
        return await app.ainvoke(state, config={"configurable": {"thread_id": task_id}})
```

- `checkpoint_db=None` 退化为第一阶段 MemorySaver（向后兼容，现有测试不变）。
- `checkpoint_db` 给定时用 AsyncSqliteSaver，checkpoint 写 SQLite 文件。

### 3.2 断点恢复机制

- 每个主图节点执行后，LangGraph 自动写 checkpoint（含完整 state）。
- worker 崩溃后重启，用相同 task_id 调 run_pipeline，SqliteSaver 读取已存的 checkpoint，从上次完成的节点续跑。
- 任务结果也存 checkpoint（终态），可被 get_result 读取。

### 3.3 CeleryExecutor 的 checkpoint 配置

- 每个任务独立 SQLite 文件（`data/checkpoints/{task_id}.db`），避免单 worker 文件锁竞争。
- task_id 作为 thread_id + db 文件名，一一对应。
- Celery RETRY（worker 崩溃重试）时用相同 task_id + checkpoint_db，从断点续跑。

### 3.4 向后兼容

- `run_pipeline()` 不传 checkpoint_db → MemorySaver（第一阶段行为，现有测试全过）。
- `build_main_graph(checkpointer=...)` 签名不变（已支持任意 checkpointer）。

---

## 4. 模块 3：Celery 任务包装与接入

### 4.1 Celery app 与任务定义

新建 `src/make_news/execution/celery_app.py`：

```python
_celery_app = None

def get_celery_app(broker_url=None, result_backend=None) -> "Celery":
    """懒加载 Celery 实例。需 celery 包 + Redis。"""
    global _celery_app
    if _celery_app is not None:
        return _celery_app
    from celery import Celery
    import os
    broker = broker_url or os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
    backend = result_backend or os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    _celery_app = Celery("make_news", broker=broker, backend=backend)
    _celery_app.conf.task_routes = {"make_news.execution.*": "pipeline-queue"}
    return _celery_app


def run_pipeline_task(news_raw, url, kwargs, checkpoint_db=None):
    """Celery 任务：worker 进程内执行 run_pipeline。"""
    import asyncio
    from make_news.orchestration.main_graph import run_pipeline
    task_id = kwargs.pop("task_id", "celery")
    state = asyncio.run(run_pipeline(
        news_raw=news_raw, url=url, task_id=task_id, checkpoint_db=checkpoint_db, **kwargs))
    return _serialize_state(state)
```

- `get_celery_app` 懒加载，broker/backend 走环境变量。
- `run_pipeline_task` 是 Celery 任务函数，worker 内 `asyncio.run` 执行 run_pipeline。
- `_serialize_state` 把 state 序列化为可存 Redis result backend 的 dict。

### 4.2 worker 启动

新增 `scripts/run_worker.py`：
```python
# celery -A make_news.execution.celery_app worker --loglevel=info -Q pipeline-queue
# 等价的 Python 入口脚本
```

- 生产部署启动 worker 进程消费 pipeline-queue 队列。

### 4.3 异步提交入口

新增 `scripts/submit_pipeline.py`：
```python
# 读新闻 → executor.submit() → 打印 task_id → 轮询 get_status 直到完成
```

- 用 get_executor() 选 backend（默认 inline，配 celery 用 CeleryExecutor）。
- InlineExecutor 下 submit 同步跑完（开发测试）；CeleryExecutor 下异步投递。

### 4.4 与现有 run_pipeline 的关系

- `run_pipeline`（同步 async 入口）保留不变——向后兼容，scripts/run_pipeline.py 仍可用。
- 新增 `PipelineExecutor` 作为异步提交/查询入口——scripts/submit_pipeline.py 用它。
- 两个入口共存：同步直接调（run_pipeline）/ 异步提交查询（executor）。

---

## 5. 文件结构（本子项目新增/修改）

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

## 6. 数据流

异步提交（CeleryExecutor）：
```
submit_pipeline.py
  → get_executor() → CeleryExecutor
  → executor.submit(news_raw) → task_id + checkpoint_db 路径
    → run_pipeline_task.apply_async(args=(news_raw, url, kwargs, checkpoint_db))
  → 返回 task_id

worker 进程（pipeline-queue 消费）
  → run_pipeline_task(news_raw, url, kwargs, checkpoint_db)
    → asyncio.run(run_pipeline(checkpoint_db=...))
      → AsyncSqliteSaver 读 checkpoint（同 task_id 已有则续跑）
      → build_main_graph → ainvoke → 每节点后写 checkpoint
      → 返回 state → _serialize_state → 存 Redis result backend

submit_pipeline.py 轮询
  → executor.get_status(task_id) → Celery AsyncResult 状态映射
  → success 时 get_result 返回 state dict
```

InlineExecutor（开发/测试）：
```
executor.submit(news_raw)
  → await run_pipeline()（checkpoint_db=None，MemorySaver）
  → 状态存内存 dict
get_status / get_result 从内存取
```

---

## 7. 测试策略

- **InlineExecutor**：submit 后状态 running→success，get_result 返回 state；失败任务状态 failed + error；零依赖可测。
- **CeleryExecutor**：celery 未装/Redis 不可用时构造/导入降级不报错（懒加载）；用 Celery eager 模式（`task_always_eager=True`，任务同步执行不依赖 Redis）测试 submit→status 链路；真实 Redis 留生产。
- **checkpoint 持久化**：run_pipeline 传 checkpoint_db（tmp_path），首次跑完；模拟"崩溃后重跑"用同 task_id 再调，验证从 checkpoint 续跑（跳过已完成节点）。
- **回归**：run_pipeline 不传 checkpoint_db 行为不变，现有测试全过；build_main_graph 签名不变。
- **端到端**：edge-tts 503 期间用 FakeTTS + InlineExecutor 验证 submit→status→result 链路。

---

## 8. 向后兼容

- `run_pipeline()` 不传 checkpoint_db → MemorySaver（第一阶段行为，现有测试全过）。
- `build_main_graph(checkpointer=...)` 签名不变。
- `scripts/run_pipeline.py` 同步入口仍可用。
- celery/redis/langgraph-checkpoint-sqlite 作为可选依赖 `.[dist]`，未装时 SDK 不导入。
- 默认 `execution.backend=inline`，不依赖 Redis。

---

## 9. 待实现计划细化

- `_serialize_state` 的具体序列化（state 含 pydantic dump + VideoArtifact 路径等）
- AsyncSqliteSaver 的 import 路径（langgraph-checkpoint-sqlite 包版本差异）
- CeleryExecutor eager 模式测试的具体配置（task_always_eager + task_eager_propagates）
- checkpoint 断点恢复测试的"模拟崩溃"方式（首次跑到某节点中断，同 task_id 重跑验证跳过）
- run_pipeline 改造对现有 test_main_graph.py 的影响核查

这些在 `writing-plans` 阶段的实现计划中细化。
