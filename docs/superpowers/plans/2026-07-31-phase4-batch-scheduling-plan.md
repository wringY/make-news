# 第四阶段子项目2：批量生产调度 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增选题清单 YAML + BatchRunner（逐条 submit + get_batch_status 汇总）+ submit_batch 入口，实现多选题批量顺序串行生产与整批进度跟踪。

**Architecture:** configs/batch_sample.yaml 选题清单（name + defaults + items）；execution/batch_loader.py 的 load_batch 应用 defaults 到每条 item；execution/batch.py 的 BatchRunner 复用 PipelineExecutor 顺序串行 batch_submit + get_batch_status 汇总派生字段；scripts/submit_batch.py 入口轮询。向后兼容：现有单任务 submit/run_pipeline 不变。

**Tech Stack:** Python 3.11+、pydantic v2、pyyaml、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：pydantic>=2.0、pyyaml（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段+第四阶段子项目1 全部测试须保持通过；现有 executor.submit（单任务）不变；BatchRunner 是增量组件
- 单 worker 顺序串行，不做并发
- edge-tts 当前外部 503，端到端测试用 FakeTTS（生成静音 mp3）绕过

---

## File Structure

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

## Task 1: BatchItemStatus 与 BatchStatus 数据模型

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加）
- Test: `tests/test_batch_schema.py`

**Interfaces:**
- Consumes: 无
- Produces: `BatchItemStatus(index, task_id, status, channel, error, video_path)`、`BatchStatus(batch_id, name, total, items, succeeded, failed, running, pending, progress)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_batch_schema.py
import pytest
from make_news.schema import BatchItemStatus, BatchStatus


def test_batch_item_status_defaults():
    item = BatchItemStatus(index=0, task_id="t1", status="pending")
    assert item.index == 0
    assert item.task_id == "t1"
    assert item.status == "pending"
    assert item.channel is None
    assert item.error is None
    assert item.video_path is None


def test_batch_status_defaults():
    items = [BatchItemStatus(index=i, task_id="", status="pending") for i in range(3)]
    bs = BatchStatus(batch_id="b1", name="批次", total=3, items=items)
    assert bs.batch_id == "b1"
    assert bs.total == 3
    assert bs.succeeded == 0
    assert bs.failed == 0
    assert bs.running == 0
    assert bs.pending == 0
    assert bs.progress == 0.0


def test_batch_item_status_invalid_status():
    with pytest.raises(Exception):
        BatchItemStatus(index=0, task_id="t1", status="bogus")
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_schema.py -v`
Expected: FAIL with `ImportError: cannot import name 'BatchItemStatus'`

- [ ] **Step 3: 追加模型到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class BatchItemStatus(BaseModel):
    index: int
    task_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    channel: str | None = None
    error: str | None = None
    video_path: str | None = None


class BatchStatus(BaseModel):
    batch_id: str
    name: str = ""
    total: int
    items: list[BatchItemStatus] = Field(default_factory=list)
    succeeded: int = 0
    failed: int = 0
    running: int = 0
    pending: int = 0
    progress: float = 0.0
```

注意：`Literal` 和 `Field` 已在 schema.py 顶部 import。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_schema.py -v`
Expected: 3 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 158 passed（现有非端到端）+ 3 = 161 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/schema.py tests/test_batch_schema.py
git commit -m "feat: BatchItemStatus 与 BatchStatus 数据模型"
```

---

## Task 2: 选题清单文件与 load_batch

**Files:**
- Create: `configs/batch_sample.yaml`
- Create: `src/make_news/execution/batch_loader.py`
- Test: `tests/test_batch_loader.py`

**Interfaces:**
- Consumes: `load_config`（config.py）
- Produces: `load_batch(path) -> dict`（含 name/defaults/items，items 已应用 defaults）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_batch_loader.py
import pytest
import os
import yaml
from make_news.execution.batch_loader import load_batch


def test_load_batch_applies_defaults(tmp_path):
    """defaults 应用到每条 item，单条覆盖默认。"""
    batch_file = tmp_path / "batch.yaml"
    batch_file.write_text("""
batch:
  name: 测试批次
  defaults:
    channel: politics
    out_dir: data/output/batch
  items:
    - news_raw: 选题一
      channel: tech
    - news_raw: 选题二
""", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["name"] == "测试批次"
    assert len(result["items"]) == 2
    # item0 覆盖 defaults.channel
    assert result["items"][0]["channel"] == "tech"
    # item1 用 defaults.channel
    assert result["items"][1]["channel"] == "politics"
    # 两条都有 news_raw
    assert result["items"][0]["news_raw"] == "选题一"
    assert result["items"][1]["news_raw"] == "选题二"


def test_load_batch_missing_news_raw_raises(tmp_path):
    batch_file = tmp_path / "bad.yaml"
    batch_file.write_text("""
batch:
  items:
    - url: http://x
""", encoding="utf-8")
    with pytest.raises(ValueError, match="news_raw"):
        load_batch(str(batch_file))


def test_load_batch_empty_items(tmp_path):
    batch_file = tmp_path / "empty.yaml"
    batch_file.write_text("batch:\n  name: 空\n  items: []\n", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["items"] == []


def test_load_batch_no_defaults(tmp_path):
    """无 defaults 段时，item 字段直接用自身值。"""
    batch_file = tmp_path / "nodesf.yaml"
    batch_file.write_text("""
batch:
  items:
    - news_raw: 选题
      channel: tech
""", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["items"][0]["channel"] == "tech"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_loader.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.execution.batch_loader'`

- [ ] **Step 3: 创建 batch_sample.yaml**

```yaml
# configs/batch_sample.yaml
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

- [ ] **Step 4: 实现 batch_loader.py**

```python
# src/make_news/execution/batch_loader.py
"""选题清单加载：读 batch.yaml 并应用 defaults 到每条 item。"""
import copy
from make_news.config import load_config


def load_batch(path: str) -> dict:
    """加载选题清单，返回 {name, defaults, items}。

    items 已应用 defaults（单条覆盖默认）。每条 item 必须含 news_raw。
    """
    import os
    # path 可能是文件路径（非 configs/<name>.yaml 标准），直接读
    if os.path.isfile(path):
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        # 尝试作为 configs 下的配置名
        data = load_config(path)
    batch = data.get("batch", {})
    name = batch.get("name", "")
    defaults = batch.get("defaults", {})
    raw_items = batch.get("items", [])
    items = []
    for i, raw in enumerate(raw_items):
        item = copy.deepcopy(defaults)
        item.update(copy.deepcopy(raw))
        if not item.get("news_raw"):
            raise ValueError(f"第 {i} 条选题缺少 news_raw")
        items.append(item)
    return {"name": name, "defaults": defaults, "items": items}
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_loader.py -v`
Expected: 4 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 165 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add configs/batch_sample.yaml src/make_news/execution/batch_loader.py tests/test_batch_loader.py
git commit -m "feat: 选题清单文件与 load_batch"
```

---

## Task 3: BatchRunner

**Files:**
- Create: `src/make_news/execution/batch.py`
- Test: `tests/test_batch_runner.py`

**Interfaces:**
- Consumes: `PipelineExecutor`（execution/base.py）、`BatchItemStatus`/`BatchStatus`（Task 1）
- Produces: `BatchRunner(executor).batch_submit(items, name) -> str`、`get_batch_status(batch_id) -> BatchStatus | None`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_batch_runner.py
import pytest
import os, subprocess
from unittest.mock import patch
from make_news.execution.batch import BatchRunner
from make_news.execution.inline import InlineExecutor
from make_news.schema import BatchStatus


class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                        '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
        return out_path


@pytest.mark.asyncio
async def test_batch_submit_returns_batch_id(tmp_path):
    import make_news.orchestration.main_graph as mg
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": "选题一", "channel": None, "out_path": str(tmp_path / "o1.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")},
             {"news_raw": "选题二", "channel": None, "out_path": str(tmp_path / "o2.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")}]
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        batch_id = await runner.batch_submit(items, name="测试批次")
    assert batch_id.startswith("batch_")
    st = runner.get_batch_status(batch_id)
    assert st is not None
    assert st.total == 2
    assert st.name == "测试批次"


@pytest.mark.asyncio
async def test_batch_all_success(tmp_path):
    """InlineExecutor 串行执行，全部 success，progress=1.0。"""
    import make_news.orchestration.main_graph as mg
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": f"选题{i}", "channel": None, "out_path": str(tmp_path / f"o{i}.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")} for i in range(2)]
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        batch_id = await runner.batch_submit(items)
    st = runner.get_batch_status(batch_id)
    assert st.succeeded == 2
    assert st.failed == 0
    assert st.progress == 1.0
    # 每条有 video_path
    assert all(item.video_path for item in st.items)


@pytest.mark.asyncio
async def test_batch_partial_failure_continues(tmp_path):
    """单条失败记 error，仍推进后续 item。"""
    import make_news.orchestration.main_graph as mg

    class FailOnFirstTTS:
        call_count = 0
        async def generate(self, text, out_path):
            FailOnFirstTTS.call_count += 1
            if FailOnFirstTTS.call_count == 1:
                raise RuntimeError("first boom")
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    ex = InlineExecutor()
    runner = BatchRunner(ex)
    items = [{"news_raw": "失败选题", "channel": None, "out_path": str(tmp_path / "o0.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")},
             {"news_raw": "成功选题", "channel": None, "out_path": str(tmp_path / "o1.mp4"),
              "audio_dir": str(tmp_path / "aud"), "image_dir": str(tmp_path / "img")}]
    FailOnFirstTTS.call_count = 0
    with patch.object(mg, 'get_tts', return_value=FailOnFirstTTS()):
        batch_id = await runner.batch_submit(items)
    st = runner.get_batch_status(batch_id)
    assert st.succeeded == 1
    assert st.failed == 1
    assert st.progress == 1.0  # 都已结束


def test_batch_status_unknown_returns_none():
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    assert runner.get_batch_status("nonexistent") is None


@pytest.mark.asyncio
async def test_batch_empty_items(tmp_path):
    """空清单：total=0，progress=0.0。"""
    ex = InlineExecutor()
    runner = BatchRunner(ex)
    batch_id = await runner.batch_submit([], name="空批次")
    st = runner.get_batch_status(batch_id)
    assert st.total == 0
    assert st.progress == 0.0
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_runner.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.execution.batch'`

- [ ] **Step 3: 实现 batch.py**

```python
# src/make_news/execution/batch.py
"""BatchRunner：批量提交与汇总。复用 PipelineExecutor，顺序串行。"""
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.schema import BatchItemStatus, BatchStatus


class BatchRunner:
    def __init__(self, executor: PipelineExecutor):
        self._executor = executor
        self._batches: dict[str, BatchStatus] = {}

    async def batch_submit(self, items: list[dict], name: str = "") -> str:
        """逐条 submit 选题清单，返回 batch_id。顺序串行。"""
        batch_id = f"batch_{_uuid.uuid4().hex[:8]}"
        item_statuses = [
            BatchItemStatus(index=i, task_id="", status="pending", channel=item.get("channel"))
            for i, item in enumerate(items)
        ]
        self._batches[batch_id] = BatchStatus(
            batch_id=batch_id, name=name, total=len(items),
            items=item_statuses, succeeded=0, failed=0, running=0,
            pending=len(items), progress=0.0,
        )
        for i, item in enumerate(items):
            item_statuses[i].status = "running"
            try:
                task_id = await self._executor.submit(
                    news_raw=item["news_raw"],
                    url=item.get("url", ""),
                    channel=item.get("channel"),
                    out_path=item.get("out_path", ""),
                    audio_dir=item.get("audio_dir", "data/output/audio"),
                    image_dir=item.get("image_dir", "data/output/images"),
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

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_batch_runner.py -v`
Expected: 5 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 170 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/execution/batch.py tests/test_batch_runner.py
git commit -m "feat: BatchRunner 批量提交与汇总"
```

---

## Task 4: submit_batch 入口脚本

**Files:**
- Create: `scripts/submit_batch.py`
- Test: 手动验证

**Interfaces:**
- Consumes: `get_executor`（execution/base.py）、`BatchRunner`（Task 3）、`load_batch`（Task 2）

- [ ] **Step 1: 实现 submit_batch.py**

```python
# scripts/submit_batch.py
"""批量提交选题清单入口。

用法：python scripts/submit_batch.py [batch_yaml]
默认用 InlineExecutor（顺序串行）；配 execution.backend=celery 用 CeleryExecutor。
"""
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.base import get_executor
from make_news.execution.batch import BatchRunner
from make_news.execution.batch_loader import load_batch


async def main():
    batch_path = sys.argv[1] if len(sys.argv) > 1 else "configs/batch_sample.yaml"
    batch = load_batch(batch_path)
    executor = get_executor()
    runner = BatchRunner(executor)
    print(f"[batch] executor={type(executor).__name__}, name={batch.get('name', '')}")
    batch_id = await runner.batch_submit(batch["items"], name=batch.get("name", ""))
    print(f"[batch] batch_id={batch_id}, total={len(batch['items'])}")
    while True:
        st = runner.get_batch_status(batch_id)
        print(f"[batch] progress={st.progress:.0%} success={st.succeeded} failed={st.failed}")
        if st.running + st.pending == 0:
            break
        time.sleep(2)
    print(f"[batch] 完成: success={st.succeeded}/{st.total}, failed={st.failed}/{st.total}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 2: 手动验证（FakeTTS 绕过 edge-tts）**

Run:
```bash
/usr/local/bin/python3.11 -c "
import asyncio, sys, os, subprocess
sys.path.insert(0, 'scripts')
from unittest.mock import patch
class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
        subprocess.run(['ffmpeg','-y','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1','-c:a','libmp3lame',out_path], check=True, capture_output=True)
        return out_path
import make_news.orchestration.main_graph as mg
from make_news.execution.base import get_executor
from make_news.execution.batch import BatchRunner
from make_news.execution.batch_loader import load_batch
async def main():
    batch = load_batch('configs/batch_sample.yaml')
    ex = get_executor()
    runner = BatchRunner(ex)
    with patch.object(mg,'get_tts', return_value=FakeTTS()):
        bid = await runner.batch_submit([{**i, 'audio_dir':'/tmp/baud', 'image_dir':'/tmp/bimg', 'out_path':'/tmp/'+str(i.get('channel','x'))+str(idx)+'.mp4'} for idx,i in enumerate(batch['items'])])
    st = runner.get_batch_status(bid)
    print('progress:', st.progress, 'success:', st.succeeded, 'failed:', st.failed)
asyncio.run(main())
"
```
Expected: `progress: 1.0 success: 3 failed: 0`

- [ ] **Step 3: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 170 passed，无回归

- [ ] **Step 4: 提交**

```bash
git add scripts/submit_batch.py
git commit -m "feat: submit_batch 批量提交入口脚本"
```

---

## Task 5: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 170 passed，无回归

- [ ] **Step 2: import 链验证**

Run: `/usr/local/bin/python3.11 -c "from make_news.execution.batch import BatchRunner; from make_news.execution.batch_loader import load_batch; from make_news.schema import BatchStatus; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 3: 端到端 FakeTTS 批量验证**

Run: 重复 Task 4 Step 2 的 FakeTTS 批量命令
Expected: `progress: 1.0 success: 3 failed: 0`

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- 选题清单文件 + load_batch（§2）→ Task 2 ✓
- BatchItemStatus/BatchStatus（§3.1）→ Task 1 ✓
- BatchRunner batch_submit + get_batch_status（§3.2）→ Task 3 ✓
- submit_batch 入口（§4）→ Task 4 ✓
- 向后兼容（§8）→ Task 3（BatchRunner 增量，不改 executor）✓
- 测试策略（§7）→ 每任务 TDD + Task 5 端到端 ✓
- 范围边界（不做并发/DB/RSS/重试/多 worker）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。

**3. 类型一致性**：
- `BatchItemStatus(index, task_id, status, channel, error, video_path)` 在 Task 1/3 一致
- `BatchStatus(batch_id, name, total, items, succeeded, failed, running, pending, progress)` 在 Task 1/3 一致
- `load_batch(path) -> dict` 在 Task 2/4 一致
- `BatchRunner(executor).batch_submit(items, name) -> str` + `get_batch_status(batch_id) -> BatchStatus | None` 在 Task 3/4 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-31-phase4-batch-scheduling-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
