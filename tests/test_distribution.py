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
