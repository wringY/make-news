# 第四阶段子项目3：多频道多风格运行时 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把"频道"作为运行时一等概念——记忆 namespace 按频道隔离（experience/materials 隔离，skills 全局）+ ChannelManager 频道级 store/checkpoint 路径管理，频道间数据不串。

**Architecture:** 新建 execution/channel_namespace.py 的 _namespace（频道相关 namespace 加前缀，channel=None 无前缀向后兼容）+ execution/channel_manager.py 的 ChannelManager（list_channels + memory_paths + checkpoint_dir）；改造 ExperienceWriter/Reader/AssetDedupSkill 加 channel 透传 _namespace；build_reflective_subgraph/generate_assets 透传 channel；run_pipeline 用 ChannelManager.memory_paths 创建隔离 store，executor.submit 用 ChannelManager.checkpoint_dir 生成 task 级 checkpoint_db。

**Tech Stack:** Python 3.11+、pydantic v2、ChromaDB、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：pydantic>=2.0、chromadb（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段+第四阶段子项目1/2 全部测试须保持通过；`_namespace` channel=None 无前缀；ChannelManager 是增量；run_pipeline 不传 channel 用全局默认路径；MemoryStore 不改；skills 全局共享不变
- 记忆测试用 tmp_path 隔离 store（避免全局 data/chroma 污染）
- edge-tts 当前外部 503，端到端测试用 FakeTTS（生成静音 mp3）绕过

---

## File Structure

```
src/make_news/
├── memory/store.py             # 不改
├── experience/
│   ├── writer.py               # 改造：write 加 channel，_namespace
│   └── reader.py               # 改造：recent 加 channel，_namespace
├── skills/asset_dedup.py       # 改造：接收 channel，_namespace("materials")
├── execution/
│   ├── channel_namespace.py    # 新：_namespace
│   └── channel_manager.py      # 新：ChannelManager
├── orchestration/
│   ├── subgraphs.py            # 改造：build_reflective_subgraph 加 channel，透传给 comparator/writer
│   ├── asset_node.py           # 改造：generate_assets 传 channel 给 dedup
│   └── main_graph.py           # 改造：run_pipeline 用 ChannelManager.memory_paths；script_subgraph_factory/make_assets_node/make_review_node 透传 channel
└── execution/inline.py         # 改造：submit 用 ChannelManager.checkpoint_dir 生成 checkpoint_db
tests/
├── test_channel_namespace.py   # 新
├── test_channel_manager.py     # 新
├── test_channel_isolation.py   # 新（记忆隔离端到端）
└── (现有测试回归)
```

---

## Task 1: _namespace 函数

**Files:**
- Create: `src/make_news/execution/channel_namespace.py`
- Test: `tests/test_channel_namespace.py`

**Interfaces:**
- Consumes: 无
- Produces: `_namespace(namespace: str, channel: str | None) -> str`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_channel_namespace.py
from make_news.execution.channel_namespace import _namespace


def test_experience_adds_channel_prefix():
    assert _namespace("experience", "politics") == "experience:politics"
    assert _namespace("materials", "tech") == "materials:tech"


def test_skills_global_no_prefix():
    assert _namespace("skills", "politics") == "skills"


def test_channel_none_no_prefix():
    assert _namespace("experience", None) == "experience"
    assert _namespace("materials", None) == "materials"
    assert _namespace("skills", None) == "skills"


def test_unknown_namespace_no_prefix():
    assert _namespace("episodes", "politics") == "episodes"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_namespace.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 channel_namespace.py**

```python
# src/make_news/execution/channel_namespace.py
"""记忆 namespace 按频道隔离：频道相关 namespace 加前缀，全局 namespace 不变。"""


def _namespace(namespace: str, channel: str | None) -> str:
    """频道相关 namespace 加频道前缀，全局 namespace 不变。

    experience/materials 按频道隔离；skills 等全局共享。
    channel=None 时无前缀（向后兼容）。
    """
    if namespace in ("experience", "materials"):
        return f"{namespace}:{channel}" if channel else namespace
    return namespace
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_namespace.py -v`
Expected: 4 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 170 passed + 4 = 174 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/execution/channel_namespace.py tests/test_channel_namespace.py
git commit -m "feat: _namespace 记忆按频道隔离"
```

---

## Task 2: ChannelManager

**Files:**
- Create: `src/make_news/execution/channel_manager.py`
- Test: `tests/test_channel_manager.py`

**Interfaces:**
- Consumes: `_safe_load`（config.py）
- Produces: `ChannelManager(base_dir="data")` + `list_channels()` + `is_registered(channel)` + `memory_paths(channel)` + `checkpoint_dir(channel)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_channel_manager.py
import pytest
from make_news.execution.channel_manager import ChannelManager


def test_list_channels_from_yaml():
    cm = ChannelManager()
    channels = cm.list_channels()
    assert "politics" in channels
    assert "tech" in channels


def test_is_registered():
    cm = ChannelManager()
    assert cm.is_registered("politics") is True
    assert cm.is_registered("nonexistent") is False


def test_memory_paths_channel_isolated():
    cm = ChannelManager(base_dir="data")
    paths = cm.memory_paths("politics")
    assert paths["chroma"] == "data/chroma_politics"
    assert paths["meta_db"] == "data/memory_politics.db"


def test_memory_paths_none_global():
    cm = ChannelManager(base_dir="data")
    paths = cm.memory_paths(None)
    assert paths["chroma"] == "data/chroma"
    assert paths["meta_db"] == "data/memory.db"


def test_checkpoint_dir_channel_isolated():
    cm = ChannelManager(base_dir="data")
    assert cm.checkpoint_dir("politics") == "data/checkpoints/politics"


def test_checkpoint_dir_none_global():
    cm = ChannelManager(base_dir="data")
    assert cm.checkpoint_dir(None) == "data/checkpoints"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_manager.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 channel_manager.py**

```python
# src/make_news/execution/channel_manager.py
"""多频道运行时管理：活跃频道列表 + 频道级资源路径。"""
from make_news.config import _safe_load


class ChannelManager:
    def __init__(self, base_dir: str = "data"):
        self._base_dir = base_dir
        self._channels = self._load_channels()

    def _load_channels(self) -> list[str]:
        """从 channels.yaml 加载所有已定义频道名。"""
        cfg = _safe_load("channels")
        return list(cfg.get("channels", {}).keys())

    def list_channels(self) -> list[str]:
        """所有已定义频道。"""
        return list(self._channels)

    def is_registered(self, channel: str) -> bool:
        """频道是否在 channels.yaml 中定义。"""
        return channel in self._channels

    def memory_paths(self, channel: str | None) -> dict:
        """频道的记忆 store 隔离路径。channel=None 用全局默认。"""
        if channel is None:
            return {"chroma": f"{self._base_dir}/chroma", "meta_db": f"{self._base_dir}/memory.db"}
        return {"chroma": f"{self._base_dir}/chroma_{channel}",
                "meta_db": f"{self._base_dir}/memory_{channel}.db"}

    def checkpoint_dir(self, channel: str | None) -> str:
        """频道的 checkpoint 隔离目录。channel=None 用全局默认。"""
        if channel is None:
            return f"{self._base_dir}/checkpoints"
        return f"{self._base_dir}/checkpoints/{channel}"
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_manager.py -v`
Expected: 6 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 180 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/execution/channel_manager.py tests/test_channel_manager.py
git commit -m "feat: ChannelManager 频道级资源路径管理"
```

---

## Task 3: ExperienceWriter/Reader 加 channel

**Files:**
- Modify: `src/make_news/experience/writer.py`
- Modify: `src/make_news/experience/reader.py`
- Modify: `tests/test_experience_rw.py`（追加 channel 隔离测试，保留现有）

**Interfaces:**
- Consumes: `_namespace`（Task 1）、`MemoryStore`
- Produces: `ExperienceWriter.write(stage, review, outcome, task_id, channel=None)`、`ExperienceReader.recent(stage, channel=None, k=20)`

- [ ] **Step 1: 追加失败测试（保留现有）**

在 `tests/test_experience_rw.py` 末尾追加：

```python
# 追加到 tests/test_experience_rw.py
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult


def _review_channel(score=8.0):
    return ReviewResult(score=score, passed=True, dimensions={}, issues=[], suggestions="x")


def test_writer_reader_channel_isolation(tmp_path):
    """politics 写 experience，tech 检索不到（隔离）。"""
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review_channel(), "passed", "t1", channel="politics")
    w.write("script", _review_channel(), "passed", "t2", channel="tech")
    pol = r.recent("script", channel="politics")
    tech = r.recent("script", channel="tech")
    assert len(pol) == 1
    assert len(tech) == 1
    assert pol[0].task_id == "t1"
    assert tech[0].task_id == "t2"


def test_writer_reader_channel_none_global(tmp_path):
    """channel=None 用全局 experience（向后兼容）。"""
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review_channel(), "passed", "t1", channel=None)
    records = r.recent("script", channel=None)
    assert len(records) == 1
    assert records[0].task_id == "t1"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_rw.py -v`
Expected: 原 3 PASS，新 2 FAIL（write/recent 不接受 channel）

- [ ] **Step 3: 改造 writer.py**

```python
# src/make_news/experience/writer.py（整体替换）
"""经验库写入：反思路由决定后归档评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord, ReviewResult
from make_news.execution.channel_namespace import _namespace


class ExperienceWriter:
    def __init__(self, store: MemoryStore):
        self.store = store

    def write(self, stage: str, review: ReviewResult, outcome: str, task_id: str,
              channel: str | None = None) -> str:
        record = ExperienceRecord(stage=stage, task_id=task_id, review=review, outcome=outcome)
        return self.store.add(record.to_memory_item(namespace=_namespace("experience", channel)))
```

注意：`ExperienceRecord.to_memory_item()` 当前无 namespace 参数，写死 `namespace="experience"`。需改造 `to_memory_item` 接受 namespace 参数：

读取 `src/make_news/schema.py` 的 `ExperienceRecord.to_memory_item`，把 `namespace="experience"` 改为 `namespace` 参数（默认 "experience" 向后兼容）：
```python
    def to_memory_item(self, namespace: str = "experience") -> "MemoryItem":
        # ... 原逻辑不变，只是 namespace 用参数
        return MemoryItem(id=self.id, namespace=namespace, content=content, metadata=metadata)
```

- [ ] **Step 4: 改造 reader.py**

```python
# src/make_news/experience/reader.py（整体替换）
"""经验库检索：取同环节最近 N 条评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord
from make_news.execution.channel_namespace import _namespace


class ExperienceReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, stage: str, channel: str | None = None, k: int = 20) -> list[ExperienceRecord]:
        ns = _namespace("experience", channel)
        items = self.store.search(ns, query=stage, k=k, filter={"stage": stage})
        return [ExperienceRecord.from_memory_item(it) for it in items]
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_rw.py tests/test_experience_schema.py -v`
Expected: 全部通过（含新 channel 隔离 + 现有 schema 往返）

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 182 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/experience/writer.py src/make_news/experience/reader.py src/make_news/schema.py tests/test_experience_rw.py
git commit -m "feat: ExperienceWriter/Reader 加 channel 隔离"
```

---

## Task 4: AssetDedupSkill + generate_assets 加 channel

**Files:**
- Modify: `src/make_news/skills/asset_dedup.py`
- Modify: `src/make_news/orchestration/asset_node.py`
- Modify: `tests/test_skills.py`（追加 AssetDedup channel 测试，保留现有）

**Interfaces:**
- Consumes: `_namespace`（Task 1）、`MemoryStore`
- Produces: `AssetDedupSkill(store, channel=None)`、`generate_assets(..., channel=None)`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_skills.py` 末尾追加：

```python
# 追加到 tests/test_skills.py
@pytest.mark.asyncio
async def test_asset_dedup_channel_isolation(tmp_path):
    """politics 写 materials，tech 检索不到（隔离）。"""
    from make_news.skills.asset_dedup import AssetDedupSkill
    from make_news.memory.store import ChromaMemoryStore
    from make_news.schema import MemoryItem
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    store.add(MemoryItem(id="m1", namespace="materials:politics", content="红色图", metadata={"path": "/p.png"}))
    pol = AssetDedupSkill(store=store, channel="politics")
    tech = AssetDedupSkill(store=store, channel="tech")
    r_pol = await pol.execute(query="红色")
    r_tech = await tech.execute(query="红色")
    assert r_pol["hit"] is True
    assert r_tech["hit"] is False
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py::test_asset_dedup_channel_isolation -v`
Expected: FAIL——AssetDedupSkill 不接受 channel

- [ ] **Step 3: 改造 asset_dedup.py**

```python
# src/make_news/skills/asset_dedup.py（整体替换）
from make_news.skills.base import Skill
from make_news.execution.channel_namespace import _namespace


class AssetDedupSkill(Skill):
    name: str = "asset_dedup_search"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]

    def __init__(self, store, channel: str | None = None, **data):
        super().__init__(**data)
        self._store = store
        self._channel = channel

    async def execute(self, query: str = "", k: int = 1, **kwargs) -> dict:
        ns = _namespace("materials", self._channel)
        results = self._store.search(ns, query, k=k)
        if not results:
            return {"hit": False, "path": None}
        top = results[0]
        return {"hit": True, "path": top.metadata.get("path"), "ref_id": top.id}
```

- [ ] **Step 4: 改造 asset_node.py 的 generate_assets 加 channel**

读取 `src/make_news/orchestration/asset_node.py`。`generate_assets` 签名加 `channel=None`，`AssetDedupSkill(store=store)` 改为 `AssetDedupSkill(store=store, channel=channel)`，写入素材时 namespace 也用 `_namespace("materials", channel)`：

找到 `dedup = AssetDedupSkill(store=store) if store else None`，改为：
```python
    dedup = AssetDedupSkill(store=store, channel=channel) if store else None
```

找到素材写回 store 的逻辑（`store.add(MemoryItem(namespace="materials", ...))`），namespace 改为 `_namespace("materials", channel)`（需 import `_namespace`）。具体实现者读 asset_node.py 定位写回点。

generate_assets 签名：
```python
async def generate_assets(state: dict, tts=None, image_provider=None,
                          audio_dir="data/output/audio", store=None,
                          channel: str | None = None) -> AssetManifest:
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py tests/test_asset_node.py -v`
Expected: 全部通过（含新 channel 隔离 + 现有 asset_node 测试）

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 183 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/skills/asset_dedup.py src/make_news/orchestration/asset_node.py tests/test_skills.py
git commit -m "feat: AssetDedupSkill + generate_assets 加 channel 隔离"
```

---

## Task 5: subgraphs + main_graph 透传 channel

**Files:**
- Modify: `src/make_news/orchestration/subgraphs.py`
- Modify: `src/make_news/orchestration/main_graph.py`
- Modify: `tests/test_subgraphs.py`（追加 channel 隔离测试，保留现有）

**Interfaces:**
- Consumes: Task 3/4 的 channel 参数
- Produces: `build_reflective_subgraph(..., channel=None)`、run_pipeline 用 ChannelManager.memory_paths

- [ ] **Step 1: 追加失败测试（保留现有）**

在 `tests/test_subgraphs.py` 末尾追加：

```python
# 追加到 tests/test_subgraphs.py
@pytest.mark.asyncio
async def test_subgraph_writes_experience_to_channel_namespace(tmp_path):
    """子图归档经验到频道隔离 namespace（experience:politics）。"""
    from make_news.orchestration.subgraphs import build_reflective_subgraph
    from make_news.orchestration.state import make_initial_state
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.writer import ExperienceWriter
    from make_news.experience.reader import ExperienceReader
    from make_news.memory.store import ChromaMemoryStore
    from make_news.schema import ReviewResult, Script

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)

    async def execute(state, suggestions=""):
        return {"script": Script(final="s", draft="s").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, writer=writer, channel="politics")
    state = make_initial_state("t1", "新闻", "u")
    state["meta"]["task_id"] = "t1"
    await sg.ainvoke(state)
    records = ExperienceReader(store).recent("script", channel="politics")
    assert len(records) == 1
    assert records[0].task_id == "t1"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_subgraphs.py::test_subgraph_writes_experience_to_channel_namespace -v`
Expected: FAIL——build_reflective_subgraph 不接受 channel 或归档未用 channel namespace

- [ ] **Step 3: 改造 subgraphs.py**

读取 `src/make_news/orchestration/subgraphs.py`。`build_reflective_subgraph` 签名加 `channel=None`。archive_node 调 `writer.write(stage, result, outcome, task_id, channel=channel)`。route_after_review 的 decide 不变。

注意：archive_node 内的 `writer.write` 当前是 `writer.write(stage, result, outcome, task_id)`，改为 `writer.write(stage, result, outcome, task_id, channel=channel)`。需把 channel 从 build_reflective_subgraph 参数传到 archive_node 闭包。

- [ ] **Step 4: 改造 main_graph.py**

读取 `src/make_news/orchestration/main_graph.py`。

1. `run_pipeline` 内 `store = ChromaMemoryStore()` 改为用 ChannelManager 隔离路径：
```python
    from make_news.execution.channel_manager import ChannelManager
    cm = ChannelManager()
    paths = cm.memory_paths(channel)
    store = ChromaMemoryStore(persist_dir=paths["chroma"], meta_db=paths["meta_db"])
```

2. `script_subgraph_factory(store, channel)` 内 build_reflective_subgraph 调用加 `channel=channel`：
```python
    return build_reflective_subgraph(..., channel=channel)
```

3. `make_assets_node(audio_dir, image_dir, store, channel)` 内 generate_assets 调用加 `channel=channel`。

实现者读 main_graph.py 定位这三处，保留 checkpoint_db 的 aget_state+ainvoke(None) 逻辑不变。

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_subgraphs.py -v`
Expected: 全部通过（含新 channel namespace + 现有子图测试）

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 184 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/orchestration/subgraphs.py src/make_news/orchestration/main_graph.py tests/test_subgraphs.py
git commit -m "feat: subgraphs/main_graph 透传 channel 隔离记忆与 store 路径"
```

---

## Task 6: InlineExecutor 用 ChannelManager.checkpoint_dir

**Files:**
- Modify: `src/make_news/execution/inline.py`
- Modify: `tests/test_executor.py`（追加 channel checkpoint 隔离测试，保留现有）

**Interfaces:**
- Consumes: `ChannelManager`（Task 2）
- Produces: `InlineExecutor.submit` 用 `ChannelManager.checkpoint_dir(channel)` 生成 task 级 checkpoint_db 透传给 run_pipeline

- [ ] **Step 1: 追加失败测试（保留现有）**

在 `tests/test_executor.py` 末尾追加：

```python
# 追加到 tests/test_executor.py
@pytest.mark.asyncio
async def test_inline_executor_channel_checkpoint_isolated(tmp_path):
    """channel=politics 的 task 用 checkpoints/politics 隔离目录。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.execution.inline import InlineExecutor
    import make_news.orchestration.main_graph as mg

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    # 用 MAKE_NEWS_CONFIGS 指向项目 configs（确保 channels.yaml 可读）
    ex = InlineExecutor()
    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        tid = await ex.submit(
            news_raw="某新闻", url="u",
            out_path=str(tmp_path / "o.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), channel="politics")
    st = ex.get_status(tid)
    assert st.status == "success"
    # checkpoint 文件应在 data/checkpoints/politics/ 下（ChannelManager 隔离）
    import glob
    ckpt_files = glob.glob("data/checkpoints/politics/*.db")
    assert len(ckpt_files) >= 1
    # 清理
    import shutil
    shutil.rmtree("data/checkpoints/politics", ignore_errors=True)
    shutil.rmtree("data/chroma_politics", ignore_errors=True)
    os.remove("data/memory_politics.db") if os.path.exists("data/memory_politics.db") else None
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_executor.py::test_inline_executor_channel_checkpoint_isolated -v`
Expected: FAIL——InlineExecutor.submit 不生成频道隔离 checkpoint_db

- [ ] **Step 3: 改造 inline.py**

读取 `src/make_news/execution/inline.py`。`submit` 内 kwargs 含 channel 时，用 ChannelManager 生成 checkpoint_db 路径并透传给 run_pipeline：

```python
# src/make_news/execution/inline.py submit 改造要点
    async def submit(self, news_raw: str, url: str = "", **kwargs) -> str:
        import os, uuid as _uuid
        from make_news.execution.channel_manager import ChannelManager
        task_id = kwargs.pop("task_id", _uuid.uuid4().hex)
        channel = kwargs.get("channel")
        # 频道隔离 checkpoint_db（若调用方未显式传 checkpoint_db）
        if "checkpoint_db" not in kwargs:
            cm = ChannelManager()
            ckpt_dir = cm.checkpoint_dir(channel)
            os.makedirs(ckpt_dir, exist_ok=True)
            kwargs["checkpoint_db"] = os.path.join(ckpt_dir, f"{task_id}.db")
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
```

注意：channel 仍在 kwargs 中透传给 run_pipeline（run_pipeline 已支持 channel 参数）。channel=None 时 checkpoint_dir 返回 data/checkpoints（全局，向后兼容）。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_executor.py -v`
Expected: 全部通过（含新 channel checkpoint 隔离 + 现有测试）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 185 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/execution/inline.py tests/test_executor.py
git commit -m "feat: InlineExecutor 用 ChannelManager 频道隔离 checkpoint_db"
```

---

## Task 7: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 185 passed，无回归

- [ ] **Step 2: 端到端 FakeTTS + channel 隔离验证**

Run:
```bash
/usr/local/bin/python3.11 -c "
import asyncio, os, tempfile, subprocess, shutil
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
        tid=await ex.submit(news_raw='某新闻', url='u', out_path=os.path.join(d,'o.mp4'), audio_dir=os.path.join(d,'aud'), image_dir=os.path.join(d,'img'), channel='politics')
    st=ex.get_status(tid)
    print('politics status:', st.status)
    # 验证隔离路径存在
    print('chroma_politics exists:', os.path.isdir('data/chroma_politics'))
    print('checkpoint_politics exists:', os.path.isdir('data/checkpoints/politics'))
    # 清理
    shutil.rmtree('data/chroma_politics', ignore_errors=True)
    shutil.rmtree('data/checkpoints/politics', ignore_errors=True)
    if os.path.exists('data/memory_politics.db'): os.remove('data/memory_politics.db')
asyncio.run(main())
"
```
Expected: `politics status: success` + chroma_politics/checkpoint_politics 隔离目录存在

- [ ] **Step 3: 提交（如有修复则提交，否则跳过）**

若 Step 1-2 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- _namespace（§2.1）→ Task 1 ✓
- ChannelManager（§3.1）→ Task 2 ✓
- ExperienceWriter/Reader channel（§2.2）→ Task 3 ✓
- AssetDedupSkill + generate_assets channel（§2.2/§4.1）→ Task 4 ✓
- subgraphs + main_graph 透传（§4.1）→ Task 5 ✓
- run_pipeline 用 ChannelManager.memory_paths（§3.2）→ Task 5 ✓
- InlineExecutor checkpoint_dir（§3.2）→ Task 6 ✓
- 向后兼容（§7）→ 各任务 channel=None 退化 ✓
- 测试策略（§6）→ 每任务 TDD + Task 7 端到端 ✓
- 范围边界（不做状态视图/启停/限流/动态注册/多频道并发）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码或明确改造要点。Task 4/5 因 asset_node.py/main_graph.py 改动点分散，给出改造要点（实现者读现有代码定位行号）。

**3. 类型一致性**：
- `_namespace(namespace, channel) -> str` 在 Task 1/3/4 一致
- `ChannelManager().memory_paths/checkpoint_dir/list_channels/is_registered` 在 Task 2/5/6 一致
- `ExperienceWriter.write(..., channel=None)` / `ExperienceReader.recent(..., channel=None)` 在 Task 3/5 一致
- `AssetDedupSkill(store, channel=None)` / `generate_assets(..., channel=None)` 在 Task 4/5 一致
- `build_reflective_subgraph(..., channel=None)` 在 Task 5 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-08-03-phase4-multi-channel-runtime-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
