# 第四阶段子项目4：分发与数据回收 — 设计文档

- **日期**：2026-08-04
- **状态**：已确认（待用户审阅）
- **定位**：第四阶段（运营化）的第四个也是最后一个子项目。成品视频分发到平台 + 播放反馈回收反哺记忆系统，强化反思飞轮。

---

## 1. 概述

### 1.1 目标

当前 run_pipeline 产出 video 后无分发、无播放反馈。本子项目：
- 新增 `DistributionProvider` 抽象（publish）+ Stub（本地 JSON 发布）。
- 新增 `PlaybackCollector` 抽象（collect）+ Stub + `FeedbackWriter` 写入 playback namespace。
- BaselineComparator 扩展消费 playback 信号，飞轮闭环。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 分发平台 | A：抽象 DistributionProvider + Stub |
| 反馈形态 | A：播放指标快照（PlaybackFeedback） |
| 反哺接入 | A：写入 playback namespace + BaselineComparator 消费 |
| 整体方案 | A：DistributionProvider + PlaybackCollector + 飞轮反哺 |

### 1.3 不在本子项目范围

- 真实平台接入（YouTube/B站等，接口就绪后新增 Provider，YAGNI）
- 评论/弹幕情感分析（YAGNI）
- 定时回收轮询（手动触发即可，YAGNI）
- 播放反馈实时回流（Stub 立即返回，YAGNI）
- 多平台并行分发（单平台即可，YAGNI）

### 1.4 与前阶段的关系

- 复用第一阶段 Provider 抽象模式（LLM/TTS/Image/Reviewer），新增 DistributionProvider/PlaybackCollector 同层。
- 复用第二/四阶段 BaselineComparator（已有 channel，加 playback_reader）。
- 复用第四阶段子项目3 _namespace（playback 加入频道隔离列表）+ ChannelManager（隔离 store）。
- 分发/回收是 run_pipeline 之后的增量后处理，不影响现有生产链路。

---

## 2. 模块 1：DistributionProvider 抽象与 Stub

### 2.1 PublishResult 模型

加到 `schema.py`：

```python
class PublishResult(BaseModel):
    video_id: str
    platform: str
    url: str = ""
    published_at: str = ""
    metadata: dict = {}
```

### 2.2 DistributionProvider 抽象

新建 `src/make_news/distribution/provider.py`：

```python
class DistributionProvider(ABC):
    @abstractmethod
    async def publish(self, video_path: str, metadata: dict | None = None,
                      channel: str | None = None) -> PublishResult: ...
```

### 2.3 Stub 实现

```python
class StubDistributionProvider(DistributionProvider):
    def __init__(self, output_dir: str = "data/published"):
        self._output_dir = output_dir

    async def publish(self, video_path, metadata=None, channel=None) -> PublishResult:
        import os, uuid, json
        os.makedirs(self._output_dir, exist_ok=True)
        video_id = f"stub_{uuid.uuid4().hex[:8]}"
        record = {"video_id": video_id, "platform": "stub", "video_path": video_path,
                  "channel": channel, "metadata": metadata or {}}
        with open(os.path.join(self._output_dir, f"{video_id}.json"), "w") as f:
            json.dump(record, f, ensure_ascii=False)
        return PublishResult(video_id=video_id, platform="stub", url=f"stub://{video_id}",
                             metadata=record)
```

### 2.4 工厂与配置

`get_distributor(config=None)` 按 models.yaml `distributor.default_provider` 选型，默认 stub。`configs/models.yaml` 增补：

```yaml
distributor:
  default_provider: stub
  providers:
    stub:
      type: stub
      output_dir: data/published
```

---

## 3. 模块 2：PlaybackCollector + 飞轮反哺

### 3.1 PlaybackFeedback 模型

加到 `schema.py`：

```python
class PlaybackFeedback(BaseModel):
    video_id: str
    channel: str | None = None
    views: int = 0
    completion_rate: float = 0.0
    likes: int = 0
    coins: int = 0
    avg_watch_duration: float = 0.0
    collected_at: str = ""
    quality_score: float = 0.0

    def to_memory_item(self, namespace: str = "playback") -> "MemoryItem": ...
    @classmethod
    def from_memory_item(cls, m) -> "PlaybackFeedback": ...
```

- `quality_score`：综合指标算出（views_norm * 0.4 + completion * 0.4 + interaction * 0.2），供基准对比。
- `to/from_memory_item` 复用 ExperienceRecord 模式（扁平 metadata）。

### 3.2 PlaybackCollector 抽象

新建 `src/make_news/distribution/collector.py`：

```python
class PlaybackCollector(ABC):
    @abstractmethod
    async def collect(self, video_id: str, channel: str | None = None) -> PlaybackFeedback: ...
```

- Stub：从 published JSON 或生成假指标，返回 PlaybackFeedback（含 quality_score 衍生）。
- `get_collector(config=None)` 工厂，配置同 distributor。

### 3.3 FeedbackWriter

新建 `src/make_news/distribution/writer.py`：

```python
class FeedbackWriter:
    def __init__(self, store: MemoryStore): ...
    def write(self, feedback: PlaybackFeedback) -> str:
        ns = _namespace("playback", feedback.channel)
        return self.store.add(feedback.to_memory_item(namespace=ns))
```

### 3.4 飞轮反哺：BaselineComparator 扩展

```python
class BaselineComparator:
    def __init__(self, reader, min_samples=5, sigma=1.0, channel=None,
                 playback_reader=None):  # 新增 playback_reader
        ...

    def compare(self, stage, score) -> BaselineReport:
        records = self.reader.recent(stage, channel=self._channel, k=100)
        # ... 现有 experience 基准 ...
        if self._playback_reader is not None:
            pb = self._playback_reader.recent(self._channel, k=20)
            if len(pb) >= self.min_samples:
                playback_mean = sum(p.quality_score for p in pb) / len(pb)
                # note 补充播放表现参照
        return BaselineReport(...)
```

- playback_reader=None 退化（向后兼容）。
- 新视频无播放数据，用同频道历史 playback 均值作参照。

### 3.5 playback namespace 隔离

`_namespace` 加入 playback：`experience/materials/playback` 按频道隔离，skills 全局。

### 3.6 向后兼容

- DistributionProvider/PlaybackCollector 增量，不影响 run_pipeline。
- BaselineComparator playback_reader=None 退化。
- _namespace 加 playback 不影响现有 experience/materials/skills（playback 是新 namespace）。

---

## 4. 模块 3：分发/回收入口

新增 `scripts/distribute_and_collect.py`：

```python
"""分发视频并回收播放反馈。"""
import asyncio, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from make_news.distribution.provider import get_distributor
from make_news.distribution.collector import get_collector
from make_news.distribution.writer import FeedbackWriter
from make_news.memory.store import ChromaMemoryStore
from make_news.execution.channel_manager import ChannelManager

async def main():
    video_path = sys.argv[1] if len(sys.argv) > 1 else "data/output/news.mp4"
    channel = os.environ.get("CHANNEL")
    cm = ChannelManager()
    paths = cm.memory_paths(channel)
    store = ChromaMemoryStore(persist_dir=paths["chroma"], meta_db=paths["meta_db"])
    distributor = get_distributor()
    collector = get_collector()
    writer = FeedbackWriter(store)
    pub = await distributor.publish(video_path, channel=channel)
    print(f"[distribute] video_id={pub.video_id} url={pub.url}")
    fb = await collector.collect(pub.video_id, channel=channel)
    writer.write(fb)
    print(f"[distribute] 反馈已回收: views={fb.views} completion={fb.completion_rate}")

if __name__ == "__main__":
    asyncio.run(main())
```

---

## 5. 文件结构（本子项目新增/修改）

```
src/make_news/
├── schema.py                    # +PublishResult, +PlaybackFeedback
├── distribution/                # 新模块
│   ├── __init__.py
│   ├── provider.py              # DistributionProvider + Stub + get_distributor
│   ├── collector.py            # PlaybackCollector + Stub + get_collector
│   └── writer.py                # FeedbackWriter
├── execution/channel_namespace.py  # 改造：playback 加入隔离列表
├── reflection/baseline.py       # 改造：加 playback_reader 消费
├── orchestration/main_graph.py  # 改造：script_subgraph_factory 传 playback_reader
configs/models.yaml              # +distributor/collector 段
scripts/
└── distribute_and_collect.py    # 新
tests/
├── test_distribution.py         # 新
├── test_playback_feedback.py    # 新
└── (现有测试回归)
```

---

## 6. 数据流

```
run_pipeline → video.mp4
distribute_and_collect.py
  → distributor.publish(video, channel) → PublishResult(video_id)
  → collector.collect(video_id, channel) → PlaybackFeedback
  → FeedbackWriter.write → playback:{channel} namespace
  → （后续生产）BaselineComparator 检索 playback:{channel} 历史质量作基准补充
```

---

## 7. 测试策略

- **DistributionProvider/Stub**：publish 返回 PublishResult 含 video_id/platform/url；Stub 写 JSON 文件；get_distributor 选型。
- **PlaybackFeedback**：模型字段 + to/from_memory_item 往返；quality_score 衍生计算。
- **PlaybackCollector/Stub**：collect 返回 PlaybackFeedback；get_collector 选型。
- **FeedbackWriter**：写入 playback namespace，频道隔离（politics/tech 不串）。
- **_namespace playback 隔离**：playback 加频道前缀，skills 全局。
- **BaselineComparator playback 消费**：playback_reader 注入时检索同频道历史质量；playback_reader=None 退化。
- **回归**：现有测试不变；playback namespace 新增不影响 experience/materials/skills。
- **端到端**：FakeTTS 产出 video → distribute_and_collect 分发+回收+写入 → 验证 playback:{channel} 有记录。

---

## 8. 向后兼容

- DistributionProvider/PlaybackCollector 增量，不影响 run_pipeline。
- BaselineComparator playback_reader=None 退化。
- _namespace 加 playback 不影响现有 namespace。
- 现有测试不传 playback_reader，行为不变。

---

## 9. 待实现计划细化

- PlaybackFeedback.quality_score 的具体衍生公式
- PlaybackCollector Stub 的假指标生成（确定性 vs 随机）
- FeedbackReader（供 BaselineComparator 用，检索 playback 历史）
- main_graph script_subgraph_factory 传 playback_reader 给 BaselineComparator
- distribute_and_collect 端到端测试的 FakeTTS + 频道隔离

这些在 `writing-plans` 阶段的实现计划中细化。
