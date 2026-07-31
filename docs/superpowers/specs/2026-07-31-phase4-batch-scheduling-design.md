# 第四阶段子项目2：批量生产调度 — 设计文档

- **日期**：2026-07-31
- **状态**：已确认（待用户审阅）
- **定位**：第四阶段（运营化）的第二个子项目。在第三阶段 PipelineExecutor 基础上实现批量生产——选题清单批量提交、顺序串行调度、批量进度汇总。单 worker，不做并发。

---

## 1. 概述

### 1.1 目标

当前 run_pipeline/executor.submit 是单选题生产。运营需要"一批选题 → 批量提交 → 整批进度可见"。本子项目：
- 新增选题清单 YAML（多条选题 + 批次默认）。
- 新增 `BatchRunner`（batch_submit 逐条 submit + get_batch_status 汇总）。
- 顺序串行调度（复用 PipelineExecutor，单 worker）。
- 批量进度跟踪（BatchStatus 含每任务状态 + 整体进度/成功率）。
- 新增 submit_batch 入口脚本。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 批量来源 | A：选题清单文件（YAML） |
| 调度模型 | A：顺序串行（单 worker） |
| 结果汇总 | A：BatchRunner 汇总（BatchStatus） |
| 整体方案 | A：BatchRunner + 选题清单 + 顺序串行 |

### 1.3 不在本子项目范围

- 并发限流（单 worker 串行，YAGNI）
- 批量结果 DB 持久化（同进程内存够，YAGNI）
- RSS 自动采集（属选题来源增强，后续）
- 批量失败重试策略（单条失败记 error 不阻断，重试属后续）
- 多 worker 分布式批量（第三阶段 D 已排除多 worker）
- 第四阶段其余子项（多频道多风格运行时、分发与数据回收）各自独立 spec

### 1.4 与前阶段的关系

- 复用第三阶段 `PipelineExecutor`（submit/get_status/get_result）+ InlineExecutor/CeleryExecutor。
- 复用第四阶段子项目1 `channel`（清单每条可指定 channel）。
- BatchRunner 持有 executor，逐条调 submit/get_status，不改执行层。
- 现有单任务 submit/run_pipeline 不变（向后兼容）。

---

## 2. 模块 1：选题清单文件

### 2.1 清单结构

`configs/batch_sample.yaml`（示例）：

```yaml
batch:
  name: 2026-07-31 日常批次
  defaults:
    channel: politics
    out_dir: data/output/batch
  items:
    - news_raw: 某地今日发布科技创新扶持政策，重点支持人工智能与新能源领域。
      url: http://example.com/news1
      channel: politics
    - news_raw: 某科技公司发布新一代芯片，性能提升三倍。
      channel: tech
    - news_raw: 某地今日发生重大新闻事件，影响深远。
```

- `batch.name`：批次名（batch_id 命名/可观测）。
- `batch.defaults`：批次级默认（channel/out_dir），单条可覆盖。
- `batch.items`：选题列表，每条 news_raw 必需，url/channel/out_path 可选。

### 2.2 字段语义

- `news_raw`：选题原文（必需）。
- `url`：来源 URL（可选，默认空）。
- `channel`：频道（可选，回退 defaults）。
- `out_path`：输出路径（可选，默认按 out_dir + task_id 生成）。

### 2.3 加载

`load_batch(path) -> dict` 读清单 + 应用 defaults 到每条 item（单条覆盖默认）。返回 `{"name":..., "defaults":..., "items":[标准化 item 列表]}`。

---

## 3. 模块 2：BatchRunner

### 3.1 数据模型

加到 `schema.py`：

```python
class BatchItemStatus(BaseModel):
    index: int
    task_id: str
    status: str             # pending/running/success/failed
    channel: str | None = None
    error: str | None = None
    video_path: str | None = None

class BatchStatus(BaseModel):
    batch_id: str
    name: str
    total: int
    items: list[BatchItemStatus]
    succeeded: int
    failed: int
    running: int
    pending: int
    progress: float         # 0.0-1.0
```

### 3.2 BatchRunner 接口

新建 `src/make_news/execution/batch.py`：

```python
class BatchRunner:
    """批量提交与汇总。复用 PipelineExecutor，顺序串行。"""
    def __init__(self, executor: PipelineExecutor):
        self._executor = executor
        self._batches: dict[str, BatchStatus] = {}

    async def batch_submit(self, items: list[dict], name: str = "") -> str:
        """逐条 submit 选题清单，返回 batch_id。"""
        batch_id = f"batch_{uuid4().hex[:8]}"
        item_statuses = [BatchItemStatus(index=i, task_id="", status="pending",
                                          channel=item.get("channel")) for i, item in enumerate(items)]
        self._batches[batch_id] = BatchStatus(batch_id=batch_id, name=name, total=len(items),
                                               items=item_statuses, succeeded=0, failed=0,
                                               running=0, pending=len(items), progress=0.0)
        for i, item in enumerate(items):
            item_statuses[i].status = "running"
            try:
                task_id = await self._executor.submit(
                    news_raw=item["news_raw"],
                    url=item.get("url", ""),
                    channel=item.get("channel"),
                    out_path=item.get("out_path", ""),
                    task_id=f"{batch_id}_{i}",
                )
                item_statuses[i].task_id = task_id
            except Exception as e:
                item_statuses[i].status = "failed"
                item_statuses[i].error = str(e)
        return batch_id

    def get_batch_status(self, batch_id: str) -> BatchStatus | None:
        """汇总每任务状态 + 整体进度。"""
        if batch_id not in self._batches:
            return None
        batch = self._batches[batch_id]
        for item in batch.items:
            if item.task_id:
                st = self._executor.get_status(item.task_id)
                item.status = st.status
                item.error = st.error
                if st.result:
                    item.video_path = st.result.get("video", {}).get("path")
        batch.succeeded = sum(1 for i in batch.items if i.status == "success")
        batch.failed = sum(1 for i in batch.items if i.status == "failed")
        batch.running = sum(1 for i in batch.items if i.status == "running")
        batch.pending = sum(1 for i in batch.items if i.status == "pending")
        batch.progress = (batch.succeeded + batch.failed) / batch.total if batch.total else 0.0
        return batch
```

### 3.3 执行模型

- **顺序串行**：`batch_submit` 内 for 循环 await 每条 submit。InlineExecutor 下 submit 阻塞到任务完成，提交完即全部完成；CeleryExecutor 下 submit 立即返回 task_id，任务在 worker 异步执行，`get_batch_status` 轮询。
- **批量进度**：`get_batch_status` 汇总每任务状态，算 succeeded/failed/running/pending/progress。

### 3.4 与 PipelineExecutor 的关系

- BatchRunner 持有 executor，逐条调 submit/get_status。
- 不改 PipelineExecutor（复用第三阶段）。
- InlineExecutor：submit 同步完成，get_batch_status 立即返回最终状态。
- CeleryExecutor：submit 投递，get_batch_status 轮询。

### 3.5 向后兼容

- 现有 `executor.submit`（单任务）不变。
- BatchRunner 是增量组件，不影响单任务路径。

---

## 4. 模块 3：入口脚本

新建 `scripts/submit_batch.py`：

```python
"""批量提交选题清单入口。"""
import asyncio, sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from make_news.execution.base import get_executor
from make_news.execution.batch import BatchRunner
from make_news.execution.batch_loader import load_batch

async def main():
    batch_path = sys.argv[1] if len(sys.argv) > 1 else "configs/batch_sample.yaml"
    batch = load_batch(batch_path)
    executor = get_executor()
    runner = BatchRunner(executor)
    batch_id = await runner.batch_submit(batch["items"], name=batch.get("name", ""))
    print(f"[batch] batch_id={batch_id}, total={len(batch['items'])}")
    while True:
        st = runner.get_batch_status(batch_id)
        print(f"[batch] progress={st.progress:.0%} success={st.succeeded} failed={st.failed}")
        if st.running + st.pending == 0:
            break
        time.sleep(2)
    print(f"[batch] 完成: success={st.succeeded}/{st.total}")

if __name__ == "__main__":
    asyncio.run(main())
```

- 读清单 → BatchRunner.batch_submit → 轮询 get_batch_status 直到全部完成。
- InlineExecutor 下 batch_submit 同步完成，轮询立即退出。

---

## 5. 文件结构（本子项目新增/修改）

```
src/make_news/
├── schema.py                    # +BatchItemStatus, +BatchStatus
├── execution/
│   ├── batch.py                 # 新：BatchRunner
│   └── batch_loader.py          # 新：load_batch
configs/
└── batch_sample.yaml            # 新：示例选题清单
scripts/
└── submit_batch.py              # 新：批量提交入口
tests/
├── test_batch_loader.py         # 新
└── test_batch_runner.py         # 新
```

---

## 6. 数据流

```
submit_batch.py
  → load_batch(batch.yaml) → items 列表（应用 defaults）
  → BatchRunner(get_executor())
  → batch_submit(items) → 逐条 executor.submit → batch_id
    InlineExecutor: submit 同步完成
    CeleryExecutor: submit 投递，worker 异步
  → 轮询 get_batch_status(batch_id)
    → 汇总每任务 get_status → BatchStatus（progress/success/failed）
  → 全部完成打印汇总
```

---

## 7. 测试策略

- **load_batch**：读清单 + 应用 defaults 到每条 item；单条覆盖 defaults；缺失 news_raw 报错；空清单。
- **BatchRunner**：
  - batch_submit 返回 batch_id，items 数 = total；
  - InlineExecutor 下提交后 get_batch_status 各 item success/failed 正确，progress=1.0；
  - 失败 item 记 error，仍推进后续 item；
  - get_batch_status 未知 batch_id 返回 None；
  - 派生字段（succeeded/failed/progress）正确。
- **端到端**：FakeTTS + InlineExecutor + batch_sample.yaml，批量产出多个 video，progress=1.0。
- **回归**：现有测试不传批量路径，行为不变；现有单任务 submit/run_pipeline 不变。

---

## 8. 向后兼容

- 现有 `executor.submit`（单任务）不变。
- BatchRunner 是增量组件，不影响单任务路径。
- 现有测试不传批量路径，行为不变。

---

## 9. 待实现计划细化

- `load_batch` 的 defaults 应用逻辑（深拷贝 item 后覆盖）
- `out_path` 默认生成（out_dir + task_id）
- BatchItemStatus/BatchStatus 的派生字段计算时机
- submit_batch 轮询的 InlineExecutor 立即退出
- 批量端到端测试的 FakeTTS + 多选题清单

这些在 `writing-plans` 阶段的实现计划中细化。
