from make_news.schema import (
    NewsItem, ReviewResult, Issue, MemoryItem, Shot, Asset
)

def test_news_item_minimal():
    n = NewsItem(raw="某新闻原文", summary="", source="rss", url="http://x")
    assert n.raw == "某新闻原文"
    assert n.entities == []

def test_review_result_defaults():
    r = ReviewResult(score=8.0, passed=True, dimensions={}, issues=[], suggestions="")
    assert r.passed is True
    assert r.issues == []

def test_issue_with_severity():
    i = Issue(location="脚本第3段", severity="critical", description="事实错误", suggestion="核对数字")
    assert i.severity == "critical"

def test_memory_item_roundtrip():
    m = MemoryItem(id="m1", namespace="materials", content="desc", metadata={"tag":"x"})
    assert m.namespace == "materials"

def test_shot_fields():
    s = Shot(index=0, narration="解说词", image_prompt="画面描述", duration=3.0)
    assert s.duration == 3.0

def test_asset_fields():
    a = Asset(kind="image", path="/tmp/a.png", source="generated", ref_id=None)
    assert a.kind == "image"
