# 第四阶段子项目4：分发与数据回收 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** 新增 DistributionProvider 抽象 + Stub（分发）+ PlaybackCollector + FeedbackWriter（回收写入 playback namespace）+ BaselineComparator 飞轮反哺，闭环成品→平台→反馈→记忆。

**Architecture:** 新建 distribution/ 模块（provider/collector/writer）；schema 加 PublishResult/PlaybackFeedback；_namespace 加 playback 隔离；BaselineComparator 加 playback_reader 消费同频道历史播放质量；distribute_and_collect 入口。向后兼容：playback_reader=None 退化，分发/回收是增量后处理。

**Tech Stack:** Python 3.11+、pydantic v2、ChromaDB、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 /usr/local/bin/python3.11 -m pytest ... 运行
- 核心依赖：pydantic>=2.0、chromadb（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段+第四阶段子项目1/2/3 全部测试须保持通过；DistributionProvider/PlaybackCollector 增量不影响 run_pipeline；BaselineComparator playback_reader=None 退化；_namespace 加 playback 不影响现有 namespace
- 记忆测试用 tmp_path 隔离 store
- edge-tts 当前外部 503，端到端测试用 FakeTTS（生成静音 mp3）绕过

---

## File Structure

- src/make_news/schema.py                    # +PublishResult, +PlaybackFeedback（含 to/from_memory_item）
- src/make_news/distribution/__init__.py      # 新
- src/make_news/distribution/provider.py     # 新：DistributionProvider + Stub + get_distributor
- src/make_news/distribution/collector.py    # 新：PlaybackCollector + Stub + get_collector
- src/make_news/distribution/writer.py       # 新：FeedbackWriter + FeedbackReader
- src/make_news/execution/channel_namespace.py  # 改造：playback 加入隔离列表
- src/make_news/reflection/baseline.py       # 改造：加 playback_reader 消费
- src/make_news/orchestration/main_graph.py  # 改造：script_subgraph_factory 传 playback_reader
- configs/models.yaml                        # +distributor/collector 段
- scripts/distribute_and_collect.py          # 新
- tests/test_distribution.py                 # 新
- tests/test_playback_feedback.py            # 新

---

## Task 1: PublishResult 与 PlaybackFeedback 数据模型

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加）
- Test: `tests/test_playback_feedback.py`

**Interfaces:**
- Consumes: 无
- Produces: `PublishResult(video_id, platform, url, published_at, metadata)`、`PlaybackFeedback(video_id, channel, views, completion_rate, likes, coins, avg_watch_duration, collected_at, quality_score)` + `to_memory_item(namespace="playback")` / `from_memory_item(m)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_playback_feedback.py
import pytest
from make_news.schema import PublishResult, PlaybackFeedback, MemoryItem


def test_publish_result():
    r = PublishResult(video_id="v1", platform="stub", url="stub://v1")
    assert r.video_id == "v1"
    assert r.platform == "stub"
    assert r.metadata == {}


def test_playback_feedback_defaults():
    fb = PlaybackFeedback(video_id="v1", channel="politics")
    assert fb.views == 0
    assert fb.completion_rate == 0.0
    assert fb.quality_score == 0.0


def test_playback_feedback_to_memory_item_flat_metadata():
    fb = PlaybackFeedback(video_id="v1", channel="politics", views=1000,
                          completion_rate=0.6, likes=50, coins=10, quality_score=7.5)
    m = fb.to_memory_item()
    assert m.namespace == "playback"
    assert m.metadata["video_id"] == "v1"
    assert m.metadata["channel"] == "politics"
    assert m.metadata["views"] == 1000
    assert m.metadata["quality_score"] == 7.5
    assert "v1" in m.content


def test_playback_feedback_from_memory_item_roundtrip():
    fb = PlaybackFeedback(video_id="v1", channel="politics", views=1000,
                          completion_rate=0.6, quality_score=7.5)
    m = fb.to_memory_item()
    fb2 = PlaybackFeedback.from_memory_item(m)
    assert fb2.video_id == "v1"
    assert fb2.channel == "politics"
    assert fb2.views == 1000
    assert fb2.quality_score == 7.5


def test_playback_feedback_to_memory_item_namespace_param():
    fb = PlaybackFeedback(video_id="v1", channel="politics", quality_score=8.0)
    m = fb.to_memory_item(namespace="playback:politics")
    assert m.namespace == "playback:politics"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_playback_feedback.py -v`
Expected: FAIL with `ImportError: cannot import name 'PublishResult'`

- [ ] **Step 3: 追加模型到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class PublishResult(BaseModel):
    video_id: str
    platform: str
    url: str = ""
    published_at: str = ""
    metadata: dict = Field(default_factory=dict)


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

    def to_memory_item(self, namespace: str = "playback") -> "MemoryItem":
        content = f"[{self.video_id}] views={self.views} completion={self.completion_rate} quality={self.quality_score}"
        metadata = {
            "video_id": self.video_id,
            "channel": self.channel or "",
            "views": self.views,
            "completion_rate": self.completion_rate,
            "likes": self.likes,
            "coins": self.coins,
            "avg_watch_duration": self.avg_watch_duration,
            "quality_score": self.quality_score,
            "collected_at": self.collected_at,
        }
        return MemoryItem(id=self.video_id, namespace=namespace, content=content, metadata=metadata)

    @classmethod
    def from_memory_item(cls, m: "MemoryItem") -> "PlaybackFeedback":
        md = m.metadata
        return cls(
            video_id=md.get("video_id", m.id),
            channel=md.get("channel") or None,
            views=md.get("views", 0),
            completion_rate=md.get("completion_rate", 0.0),
            likes=md.get("likes", 0),
            coins=md.get("coins", 0),
            avg_watch_duration=md.get("avg_watch_duration", 0.0),
            collected_at=md.get("collected_at", ""),
            quality_score=md.get("quality_score", 0.0),
        )
```

注意：`Literal`/`Field`/`BaseModel`/`MemoryItem` 已在 schema.py 顶部定义，无需重复 import。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_playback_feedback.py -v`
Expected: 5 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 187 passed + 5 = 192 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/schema.py tests/test_playback_feedback.py
git commit -m "feat: PublishResult 与 PlaybackFeedback 数据模型"
```

---

## Task 2: _namespace 加 playback 隔离

**Files:**
- Modify: `src/make_news/execution/channel_namespace.py`
- Modify: `tests/test_channel_namespace.py`（追加 playback 测试）

**Interfaces:**
- Consumes: 无
- Produces: `_namespace` 把 playback 加入频道隔离列表

- [ ] **Step 1: 追加失败测试**

在 `tests/test_channel_namespace.py` 末尾追加：

```python
# 追加到 tests/test_channel_namespace.py
def test_playback_adds_channel_prefix():
    assert _namespace("playback", "politics") == "playback:politics"
    assert _namespace("playback", None) == "playback"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_namespace.py::test_playback_adds_channel_prefix -v`
Expected: FAIL（playback 不加前缀，返回 "playback" 而非 "playback:politics"）

- [ ] **Step 3: 改造 channel_namespace.py**

```python
# src/make_news/execution/channel_namespace.py（整体替换）
"""记忆 namespace 按频道隔离：频道相关 namespace 加前缀，全局 namespace 不变。"""


def _namespace(namespace: str, channel: str | None) -> str:
    """频道相关 namespace 加频道前缀，全局 namespace 不变。

    experience/materials/playback 按频道隔离；skills 等全局共享。
    channel=None 时无前缀（向后兼容）。
    """
    if namespace in ("experience", "materials", "playback"):
        return f"{namespace}:{channel}" if channel else namespace
    return namespace
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_namespace.py -v`
Expected: 全部通过（含新 playback + 现有 experience/materials/skills）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 194 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/execution/channel_namespace.py tests/test_channel_namespace.py
git commit -m "feat: _namespace 加 playback 频道隔离"
```

---

## Task 3: DistributionProvider 抽象与 Stub

**Files:**
- Create: `src/make_news/distribution/__init__.py`（空）
- Create: `src/make_news/distribution/provider.py`
- Modify: `configs/models.yaml`（增补 distributor 段）
- Test: `tests/test_distribution.py`

**Interfaces:**
- Consumes: `Config.models()`、`PublishResult`
- Produces: `DistributionProvider.publish(video_path, metadata, channel) -> PublishResult`、`StubDistributionProvider`、`get_distributor(config=None)`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_distribution.py
import pytest
import os
from make_news.distribution.provider import DistributionProvider, StubDistributionProvider, get_distributor
from make_news.schema import PublishResult


@pytest.mark.asyncio
async def test_stub_publish_returns_result(tmp_path):
    d = StubDistributionProvider(output_dir=str(tmp_path / "pub"))
    r = await d.publish("/tmp/video.mp4", channel="politics")
    assert isinstance(r, PublishResult)
    assert r.platform == "stub"
    assert r.video_id.startswith("stub_")
    assert "stub://" in r.url
    # JSON 文件生成
    assert os.path.isfile(os.path.join(str(tmp_path / "pub"), f"{r.video_id}.json"))


def test_get_distributor_returns_stub_by_default():
    d = get_distributor()
    assert isinstance(d, StubDistributionProvider)


def test_distribution_provider_is_abstract():
    with pytest.raises(TypeError):
        DistributionProvider()
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_distribution.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 创建 __init__.py 与 provider.py**

`src/make_news/distribution/__init__.py` 内容：`"""分发与数据回收。"""`

```python
# src/make_news/distribution/provider.py
"""分发 Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
from make_news.schema import PublishResult


class DistributionProvider(ABC):
    @abstractmethod
    async def publish(self, video_path: str, metadata: dict | None = None,
                      channel: str | None = None) -> PublishResult: ...


class StubDistributionProvider(DistributionProvider):
    """本地桩实现：把发布记录到 JSON 文件，返回假 video_id。"""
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


def get_distributor(config: dict | None = None) -> DistributionProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    dist_cfg = cfg.get("distributor", {})
    name = dist_cfg.get("default_provider", "stub")
    spec = dist_cfg.get("providers", {}).get(name, {})
    if spec.get("type", "stub") == "stub":
        return StubDistributionProvider(output_dir=spec.get("output_dir", "data/published"))
    raise ValueError(f"未知 distributor provider: {name}")
```

- [ ] **Step 4: 增补 models.yaml distributor 段**

读取 `configs/models.yaml`，在顶层追加（与现有 llm/tts/image/reviewer 段并列）：

```yaml
distributor:
  default_provider: stub
  providers:
    stub:
      type: stub
      output_dir: data/published
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_distribution.py -v`
Expected: 3 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 197 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/distribution/__init__.py src/make_news/distribution/provider.py configs/models.yaml tests/test_distribution.py
git commit -m "feat: DistributionProvider 抽象与 Stub"
```

---

## Task 4: PlaybackCollector + FeedbackWriter/Reader

**Files:**
- Create: `src/make_news/distribution/collector.py`
- Create: `src/make_news/distribution/writer.py`
- Modify: `tests/test_distribution.py`（追加 collector/writer 测试）
- Modify: `configs/models.yaml`（增补 collector 段）

**Interfaces:**
- Consumes: `PlaybackFeedback`（Task 1）、`_namespace`（Task 2）、`MemoryStore`
- Produces: `PlaybackCollector.collect(video_id, channel) -> PlaybackFeedback`、`StubPlaybackCollector`、`get_collector`、`FeedbackWriter.write`、`FeedbackReader.recent(channel, k)`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_distribution.py` 末尾追加：

```python
# 追加到 tests/test_distribution.py
from make_news.distribution.collector import PlaybackCollector, StubPlaybackCollector, get_collector
from make_news.distribution.writer import FeedbackWriter, FeedbackReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import PlaybackFeedback


@pytest.mark.asyncio
async def test_stub_collect_returns_feedback():
    c = StubPlaybackCollector()
    fb = await c.collect("v1", channel="politics")
    assert isinstance(fb, PlaybackFeedback)
    assert fb.video_id == "v1"
    assert fb.channel == "politics"
    assert fb.quality_score > 0  # Stub 生成假指标


def test_get_collector_returns_stub_by_default():
    c = get_collector()
    assert isinstance(c, StubPlaybackCollector)


def test_feedback_writer_channel_isolation(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = FeedbackWriter(store)
    w.write(PlaybackFeedback(video_id="v1", channel="politics", quality_score=8.0))
    w.write(PlaybackFeedback(video_id="v2", channel="tech", quality_score=6.0))
    r = FeedbackReader(store)
    pol = r.recent(channel="politics", k=10)
    tech = r.recent(channel="tech", k=10)
    assert len(pol) == 1 and pol[0].video_id == "v1"
    assert len(tech) == 1 and tech[0].video_id == "v2"


def test_feedback_writer_channel_none_global(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = FeedbackWriter(store)
    w.write(PlaybackFeedback(video_id="v1", channel=None, quality_score=8.0))
    r = FeedbackReader(store)
    records = r.recent(channel=None, k=10)
    assert len(records) == 1
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_distribution.py -v`
Expected: 原 3 PASS，新 4 FAIL（ModuleNotFoundError collector/writer）

- [ ] **Step 3: 实现 collector.py**

```python
# src/make_news/distribution/collector.py
"""播放反馈回收 Provider 抽象 + Stub。"""
from abc import ABC, abstractmethod
from make_news.schema import PlaybackFeedback


class PlaybackCollector(ABC):
    @abstractmethod
    async def collect(self, video_id: str, channel: str | None = None) -> PlaybackFeedback: ...


class StubPlaybackCollector(PlaybackCollector):
    """桩实现：基于 video_id 哈希生成确定性假指标。"""
    async def collect(self, video_id, channel=None) -> PlaybackFeedback:
        import hashlib
        h = hashlib.md5(video_id.encode()).hexdigest()
        views = int(h[0:6], 16) % 10000 + 100
        completion = (int(h[6:8], 16) % 100) / 100.0
        likes = int(h[8:12], 16) % 500
        coins = int(h[12:16], 16) % 100
        watch = (int(h[16:20], 16) % 300) + 10.0
        # quality_score: views 归一 + 完播 + 互动
        views_norm = min(views / 10000.0, 1.0)
        interaction = min((likes + coins) / 600.0, 1.0)
        quality = views_norm * 0.4 + completion * 0.4 + interaction * 0.2
        return PlaybackFeedback(
            video_id=video_id, channel=channel, views=views,
            completion_rate=round(completion, 4), likes=likes, coins=coins,
            avg_watch_duration=watch, quality_score=round(quality, 4),
        )


def get_collector(config: dict | None = None) -> PlaybackCollector:
    from make_news.config import Config
    cfg = config or Config.models()
    coll_cfg = cfg.get("collector", {})
    name = coll_cfg.get("default_provider", "stub")
    if name == "stub":
        return StubPlaybackCollector()
    raise ValueError(f"未知 collector provider: {name}")
```

- [ ] **Step 4: 实现 writer.py**

```python
# src/make_news/distribution/writer.py
"""播放反馈写入/检索 playback namespace。"""
from make_news.memory.store import MemoryStore
from make_news.schema import PlaybackFeedback
from make_news.execution.channel_namespace import _namespace


class FeedbackWriter:
    def __init__(self, store: MemoryStore):
        self.store = store

    def write(self, feedback: PlaybackFeedback) -> str:
        ns = _namespace("playback", feedback.channel)
        return self.store.add(feedback.to_memory_item(namespace=ns))


class FeedbackReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, channel: str | None = None, k: int = 20) -> list[PlaybackFeedback]:
        ns = _namespace("playback", channel)
        items = self.store.search(ns, query="playback", k=k)
        return [PlaybackFeedback.from_memory_item(it) for it in items]
```

- [ ] **Step 5: 增补 models.yaml collector 段**

```yaml
collector:
  default_provider: stub
  providers:
    stub:
      type: stub
```

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_distribution.py -v`
Expected: 7 passed（原 3 + 新 4）

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 201 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/distribution/collector.py src/make_news/distribution/writer.py configs/models.yaml tests/test_distribution.py
git commit -m "feat: PlaybackCollector + FeedbackWriter/Reader"
```

---

## Task 5: BaselineComparator 飞轮反哺 playback

**Files:**
- Modify: `src/make_news/reflection/baseline.py`
- Modify: `tests/test_baseline.py`（追加 playback 反哺测试，保留现有）

**Interfaces:**
- Consumes: `FeedbackReader`（Task 4）、`BaselineReport`
- Produces: `BaselineComparator(reader, min_samples, sigma, channel, playback_reader=None)`，compare 消费 playback 历史 quality_score

- [ ] **Step 1: 追加失败测试（保留现有）**

在 `tests/test_baseline.py` 末尾追加：

```python
# 追加到 tests/test_baseline.py
from make_news.distribution.writer import FeedbackWriter, FeedbackReader
from make_news.schema import PlaybackFeedback


@pytest.mark.asyncio
async def test_baseline_consumes_playback_when_reader_injected(store):
    """playback_reader 注入且样本充足时，note 含播放表现参照。"""
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.reader import ExperienceReader
    w = FeedbackWriter(store)
    for i in range(6):
        w.write(PlaybackFeedback(video_id=f"v{i}", channel=None, quality_score=8.0))
    pb_reader = FeedbackReader(store)
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0,
                             channel=None, playback_reader=pb_reader)
    rep = cmp.compare("script", 7.0)
    assert "播放" in rep.note or "playback" in rep.note.lower()


def test_baseline_playback_reader_none_degrades(store):
    """playback_reader=None 时不消费 playback（向后兼容）。"""
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.reader import ExperienceReader
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0, channel=None)
    rep = cmp.compare("script", 7.0)
    # 无 experience 样本 → 冷启动 note，不含播放
    assert "播放" not in rep.note
```

注意：`store` fixture 已在 test_baseline.py 存在（tmp_path 隔离 ChromaMemoryStore）。若不存在，复用现有 store fixture 定义。

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_baseline.py::test_baseline_consumes_playback_when_reader_injected -v`
Expected: FAIL（BaselineComparator 不接受 playback_reader）

- [ ] **Step 3: 改造 baseline.py**

读取现有 `src/make_news/reflection/baseline.py`。`__init__` 加 `playback_reader=None`，`compare` 内 experience 基准后追加 playback 消费：

```python
# src/make_news/reflection/baseline.py（整体替换）
"""基准对比：当前分数 vs 同环节历史分布 + 可选播放表现参照。"""
from make_news.experience.reader import ExperienceReader
from make_news.schema import BaselineReport


class BaselineComparator:
    def __init__(self, reader: ExperienceReader, min_samples: int = 5, sigma: float = 1.0,
                 channel: str | None = None, playback_reader=None):
        self.reader = reader
        self.min_samples = min_samples
        self.sigma = sigma
        self._channel = channel
        self._playback_reader = playback_reader  # None 时不消费 playback（向后兼容）

    def compare(self, stage: str, score: float) -> BaselineReport:
        records = self.reader.recent(stage, channel=self._channel, k=100)
        n = len(records)
        if n < self.min_samples:
            note = f"冷启动：样本 {n} < {self.min_samples}，无历史基准"
            return BaselineReport(sample_size=n, note=note)
        scores = sorted(r.score for r in records)
        mean = sum(scores) / n
        var = sum((s - mean) ** 2 for s in scores) / n
        std = var ** 0.5
        below = sum(1 for s in scores if s < score)
        percentile = (below / n) * 100.0
        threshold = mean - self.sigma * std
        below_baseline = score < threshold
        note = (f"历史均值 {mean:.2f}，标准差 {std:.2f}，当前 {score} "
                f"({'低于基准' if below_baseline else '达标'})")
        # playback 飞轮反哺
        if self._playback_reader is not None:
            pb = self._playback_reader.recent(self._channel, k=20)
            if len(pb) >= self.min_samples:
                pb_mean = sum(p.quality_score for p in pb) / len(pb)
                note += f"；播放表现参照均值 {pb_mean:.2f}（{len(pb)} 条）"
        return BaselineReport(
            sample_size=n, percentile=percentile, mean=mean, std=std,
            below_baseline=below_baseline, note=note,
        )
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_baseline.py -v`
Expected: 全部通过（含新 playback 反哺 + 现有 baseline 测试）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 203 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/reflection/baseline.py tests/test_baseline.py
git commit -m "feat: BaselineComparator 飞轮反哺 playback 信号"
```

---

## Task 6: main_graph 接入 playback_reader + distribute 入口

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`（script_subgraph_factory 传 playback_reader）
- Create: `scripts/distribute_and_collect.py`
- Test: 手动验证 + 端到端

**Interfaces:**
- Consumes: `FeedbackReader`（Task 4）、`BaselineComparator(playback_reader)`（Task 5）、`get_distributor`/`get_collector`（Task 3/4）
- Produces: script_subgraph_factory 构造 BaselineComparator 时传 FeedbackReader；distribute_and_collect 入口

- [ ] **Step 1: 改造 main_graph.py**

读取 `src/make_news/orchestration/main_graph.py` 的 `script_subgraph_factory`（约第 65-86 行）。构造 BaselineComparator 时加 playback_reader：

找到构造 BaselineComparator 处（约第 71-76 行）：
```python
    comparator = BaselineComparator(
        ExperienceReader(store),
        min_samples=baseline_cfg.get("min_samples", 5),
        sigma=baseline_cfg.get("sigma", 1.0),
        channel=channel,
    ) if store is not None else None
```

改为：
```python
    from make_news.distribution.writer import FeedbackReader
    comparator = BaselineComparator(
        ExperienceReader(store),
        min_samples=baseline_cfg.get("min_samples", 5),
        sigma=baseline_cfg.get("sigma", 1.0),
        channel=channel,
        playback_reader=FeedbackReader(store) if store is not None else None,
    ) if store is not None else None
```

注意：保留 channel=channel（第四阶段子项目3 修复）。FeedbackReader 在函数内 import（避免循环依赖）。

- [ ] **Step 2: 创建 distribute_and_collect.py**

```python
# scripts/distribute_and_collect.py
"""分发视频并回收播放反馈。

用法：python scripts/distribute_and_collect.py [video_path] [--channel X]
"""
import asyncio
import sys
import os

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
    print(f"[distribute] 反馈已回收: views={fb.views} completion={fb.completion_rate} quality={fb.quality_score}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 3: 手动验证（FakeTTS 产出 video + 分发回收）**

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
from make_news.orchestration.main_graph import run_pipeline
from make_news.distribution.provider import get_distributor
from make_news.distribution.collector import get_collector
from make_news.distribution.writer import FeedbackWriter, FeedbackReader
from make_news.execution.channel_manager import ChannelManager
import make_news.orchestration.main_graph as mg
async def main():
    d=tempfile.mkdtemp()
    with patch.object(mg,'get_tts', return_value=FakeTTS()):
        r = await run_pipeline(news_raw='某新闻', url='u', out_path=os.path.join(d,'o.mp4'), audio_dir=os.path.join(d,'aud'), image_dir=os.path.join(d,'img'), channel='politics')
    cm = ChannelManager()
    paths = cm.memory_paths('politics')
    from make_news.memory.store import ChromaMemoryStore
    store = ChromaMemoryStore(persist_dir=paths['chroma'], meta_db=paths['meta_db'])
    pub = await get_distributor().publish(r['video']['path'], channel='politics')
    fb = await get_collector().collect(pub.video_id, channel='politics')
    FeedbackWriter(store).write(fb)
    recs = FeedbackReader(store).recent(channel='politics')
    print('published:', pub.video_id, 'playback records:', len(recs), 'quality:', recs[0].quality_score if recs else 'N/A')
    shutil.rmtree(paths['chroma'], ignore_errors=True)
    if os.path.exists(paths['meta_db']): os.remove(paths['meta_db'])
    shutil.rmtree('data/published', ignore_errors=True)
    shutil.rmtree('data/chroma_politics', ignore_errors=True)
    if os.path.exists('data/memory_politics.db'): os.remove('data/memory_politics.db')
asyncio.run(main())
"
```
Expected: `published: stub_xxx playback records: 1 quality: 0.xxxx`

- [ ] **Step 4: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 203 passed，无回归

- [ ] **Step 5: 提交**

```bash
git add src/make_news/orchestration/main_graph.py scripts/distribute_and_collect.py
git commit -m "feat: main_graph 接入 playback_reader + distribute_and_collect 入口"
```

---

## Task 7: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 203 passed，无回归

- [ ] **Step 2: import 链验证**

Run: `/usr/local/bin/python3.11 -c "from make_news.distribution.provider import DistributionProvider, get_distributor; from make_news.distribution.collector import PlaybackCollector, get_collector; from make_news.distribution.writer import FeedbackWriter, FeedbackReader; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 3: 端到端闭环验证**

Run: 重复 Task 6 Step 3 的 FakeTTS + 分发回收命令
Expected: `published: stub_xxx playback records: 1 quality: 0.xxxx`

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- PublishResult + PlaybackFeedback（§2.1/§3.1）→ Task 1 ✓
- _namespace playback（§3.5）→ Task 2 ✓
- DistributionProvider + Stub + get_distributor（§2.2-2.4）→ Task 3 ✓
- PlaybackCollector + FeedbackWriter/Reader（§3.2-3.3）→ Task 4 ✓
- BaselineComparator playback 反哺（§3.4）→ Task 5 ✓
- main_graph 接入 + distribute 入口（§4）→ Task 6 ✓
- 向后兼容（§8）→ Task 5（playback_reader=None 退化）、Task 2（playback 新 namespace 不影响现有）、Task 3/4（增量 Provider）✓
- 测试策略（§7）→ 每任务 TDD + Task 7 端到端 ✓
- 范围边界（不做真实平台/评论情感/定时轮询/实时回流/多平台并行）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。Task 6 Step 3 的端到端命令含完整 FakeTTS+分发回收+清理。

**3. 类型一致性**：
- `PublishResult(video_id, platform, url, published_at, metadata)` 在 Task 1/3 一致
- `PlaybackFeedback(video_id, channel, views, completion_rate, likes, coins, avg_watch_duration, collected_at, quality_score)` + to/from_memory_item 在 Task 1/4/5 一致
- `_namespace("playback", channel)` 在 Task 2/4 一致
- `DistributionProvider.publish(video_path, metadata, channel)` / `PlaybackCollector.collect(video_id, channel)` 在 Task 3/4/6 一致
- `FeedbackWriter.write(feedback)` / `FeedbackReader.recent(channel, k)` 在 Task 4/5/6 一致
- `BaselineComparator(reader, min_samples, sigma, channel, playback_reader=None)` 在 Task 5/6 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-08-04-phase4-distribution-feedback-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
