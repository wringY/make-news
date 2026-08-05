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
