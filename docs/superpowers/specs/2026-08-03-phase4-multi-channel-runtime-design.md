# 第四阶段子项目3：多频道多风格运行时 — 设计文档

- **日期**：2026-08-03
- **状态**：已确认（待用户审阅）
- **定位**：第四阶段（运营化）的第三个子项目。把"频道"作为运行时一等概念——记忆按频道隔离 + ChannelManager 频道级资源路径管理。频道间数据不串，基准对比同频道内进行。

---

## 1. 概述

### 1.1 目标

第四阶段子项目1 实现了频道配置（channels.yaml + channel 参数贯穿主图），但记忆系统（experience/materials namespace）未按频道隔离——所有频道共享同一 namespace，politics 的经验会污染 tech 的基准对比。本子项目：
- 记忆 namespace 按频道前缀隔离（experience/materials 隔离，skills 全局共享）。
- 新增 `ChannelManager` 运行时组件——活跃频道列表 + 频道级资源路径（store/checkpoint 隔离）。
- run_pipeline/executor 通过 ChannelManager 取隔离路径。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 多频道运行时核心范围 | A：频道级记忆隔离 + ChannelManager 运行时管理 |
| 记忆隔离粒度 | A：experience + materials 按频道隔离，skills 全局共享 |
| ChannelManager 职责 | A：活跃频道列表 + 频道级资源路径 |
| 整体方案 | A：频道隔离记忆 + ChannelManager + 资源路径隔离 |

### 1.3 不在本子项目范围

- 频道级运行时状态视图（BatchStatus 已覆盖任务级，YAGNI）
- 频道启停控制（静态配置阶段无需求，YAGNI）
- 频道级配额限流（单 worker 无意义，YAGNI）
- 频道动态注册（channels.yaml 静态定义够用，YAGNI）
- 多频道并发执行（第三阶段 D 已排除多 worker）
- 第四阶段其余子项（分发与数据回收）各自独立 spec

### 1.4 与前阶段的关系

- 复用第四阶段子项目1 `channel` 参数（已贯穿主图节点）。
- 复用第四阶段子项目2 `BatchRunner`/executor（批量调度透传 channel）。
- 复用第二阶段 `ExperienceWriter`/`ExperienceReader`（加 channel）。
- 复用第三阶段 SQLite checkpoint（频道级 checkpoint_dir）。
- 记忆隔离是纯增量（namespace 字符串前缀），MemoryStore 不改。
- channel=None 时无前缀/全局路径（向后兼容现有测试）。

---

## 2. 模块 1：记忆按频道隔离

### 2.1 隔离规则

新建 `src/make_news/execution/channel_namespace.py`：

```python
def _namespace(namespace: str, channel: str | None) -> str:
    """频道相关 namespace 加前缀，全局 namespace 不变。"""
    if namespace in ("experience", "materials"):
        return f"{namespace}:{channel}" if channel else namespace
    return namespace  # skills 等全局共享
```

- `experience` + channel=politics → `experience:politics`
- `materials` + channel=politics → `materials:politics`
- `skills` → `skills`（全局，无前缀）
- channel=None → 无前缀（向后兼容，全局 experience/materials）

### 2.2 接入点改造

记忆写入/检索经 `_namespace`：
- `ExperienceWriter.write(stage, review, outcome, task_id, channel=None)` → `store.add(namespace=_namespace("experience", channel), ...)`
- `ExperienceReader.recent(stage, channel=None)` → `store.search(namespace=_namespace("experience", channel), ...)`
- `AssetDedupSkill` 接收 channel，检索 `_namespace("materials", channel)`
- `SkillRegistry.discover` → `store.search("skills", ...)`（不变，全局）

### 2.3 与现有 MemoryStore 的关系

- MemoryStore 不改（namespace 是字符串，ChromaDB collection 名）。
- `_namespace` 是纯函数，调用方传 channel。
- channel=None 时 namespace 无前缀，与第一/二阶段行为一致（向后兼容）。

### 2.4 向后兼容

- 现有测试不传 channel → namespace 无前缀（如 `experience`），行为不变。
- skills 全局共享不变。

---

## 3. 模块 2：ChannelManager

### 3.1 ChannelManager 接口

新建 `src/make_news/execution/channel_manager.py`：

```python
class ChannelManager:
    """多频道运行时管理：活跃频道列表 + 频道级资源路径。"""
    def __init__(self, base_dir: str = "data"):
        self._base_dir = base_dir
        self._channels = self._load_channels()

    def _load_channels(self) -> list[str]:
        """从 channels.yaml 加载所有已定义频道名。"""
        from make_news.config import _safe_load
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

### 3.2 与 run_pipeline/executor 的接入

- `run_pipeline` 用 `ChannelManager().memory_paths(channel)` 创建隔离 store。
- `executor.submit` / `BatchRunner.batch_submit` 用 `ChannelManager().checkpoint_dir(channel)` 生成 task 级 checkpoint_db 路径（`{checkpoint_dir}/{task_id}.db`）。
- channel=None 用全局默认路径（向后兼容现有测试）。

---

## 4. 模块 3：接入主图

### 4.1 接入点改造

- `ExperienceWriter.write(..., channel=None)` / `ExperienceReader.recent(..., channel=None)`：经 `_namespace` 隔离。
- `AssetDedupSkill` 接收 channel：检索 `materials:{channel}`。
- `build_reflective_subgraph` 透传 channel 给 comparator/writer（ExperienceReader/Writer）。
- `generate_assets` 传 channel 给 AssetDedupSkill。
- `run_pipeline` 用 ChannelManager 取隔离 store 路径。
- `executor.submit`/`BatchRunner` 用 ChannelManager.checkpoint_dir 生成 task 级 checkpoint_db。

### 4.2 数据流

```
run_pipeline(news_raw, channel="politics")
  → ChannelManager().memory_paths("politics") → data/chroma_politics + memory_politics.db
  → store = ChromaMemoryStore(隔离路径)
  → build_main_graph(channel="politics", store=...)
    → 子图 ExperienceWriter.write(channel="politics") → namespace="experience:politics"
    → 子图 ExperienceReader.recent(channel="politics") → 检索 experience:politics
    → generate_assets → AssetDedupSkill(channel="politics") → 检索 materials:politics
  → executor.submit → checkpoint_dir("politics")/{task_id}.db
```

---

## 5. 文件结构（本子项目新增/修改）

```
src/make_news/
├── memory/store.py             # 不改（namespace 字符串）
├── experience/
│   ├── writer.py               # 改造：write 加 channel，_namespace
│   └── reader.py               # 改造：recent 加 channel，_namespace
├── skills/asset_dedup.py       # 改造：接收 channel
├── execution/
│   ├── channel_manager.py      # 新：ChannelManager
│   └── channel_namespace.py    # 新：_namespace 函数
├── orchestration/
│   ├── subgraphs.py            # 改造：透传 channel 给 writer/reader
│   ├── asset_node.py           # 改造：generate_assets 传 channel 给 dedup
│   └── main_graph.py           # 改造：run_pipeline 用 ChannelManager store 路径
└── execution/inline.py         # 改造：submit 用 checkpoint_dir 生成 checkpoint_db
tests/
├── test_channel_namespace.py  # 新
├── test_channel_manager.py    # 新
└── (现有测试回归)
```

---

## 6. 测试策略

- **_namespace**：experience/materials 加频道前缀，skills 全局，channel=None 无前缀。
- **ChannelManager**：list_channels 返回 channels.yaml 频道；memory_paths 频道隔离（channel=None 全局）；checkpoint_dir 频道隔离；is_registered。
- **记忆隔离**：politics 写 experience，tech 检索不到（隔离）；channel=None 用全局 experience（向后兼容）。
- **run_pipeline 隔离 store**：channel=politics 用 chroma_politics 路径；channel=None 用 data/chroma（向后兼容）。
- **回归**：现有测试不传 channel，namespace 无前缀 + 全局路径，行为不变；全量非端到端通过。
- **端到端**：FakeTTS + channel=politics 跑通，记忆写入 experience:politics（用 ChannelManager 隔离路径，避免污染全局 data/chroma）。

---

## 7. 向后兼容

- `_namespace` channel=None 无前缀，现有测试不变。
- `ChannelManager` 是增量组件。
- run_pipeline 不传 channel 用全局默认路径（与现有行为一致）。
- MemoryStore 不改。
- skills 全局共享不变。

---

## 8. 待实现计划细化

- ExperienceWriter/Reader 加 channel 参数对现有测试的影响（第二阶段测试不传 channel，需向后兼容）
- AssetDedupSkill 加 channel 对 generate_assets 的影响
- build_reflective_subgraph 透传 channel（comparator/writer 已接收 store，加 channel）
- run_pipeline 用 ChannelManager 替代当前 ChromaMemoryStore() 默认路径
- executor.submit 用 ChannelManager.checkpoint_dir 生成 checkpoint_db（当前 InlineExecutor 不传 checkpoint_db，run_pipeline 内默认 None）——需确认 checkpoint_db 隔离路径的注入点
- 记忆隔离端到端测试的 tmp_path 隔离 store（避免全局污染）

这些在 `writing-plans` 阶段的实现计划中细化。
