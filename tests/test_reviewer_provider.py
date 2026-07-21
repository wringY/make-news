# tests/test_reviewer_provider.py
import pytest
from make_news.providers.reviewer import ContentReviewProvider, StubContentReviewer, get_reviewer
from make_news.schema import ReviewVerdict


@pytest.mark.asyncio
async def test_stub_review_clean_text():
    r = StubContentReviewer(banned_phrases=["违禁词1"])
    v = await r.review("正常文本")
    assert isinstance(v, ReviewVerdict)
    assert v.flagged is False
    assert v.risk_level == "none"


@pytest.mark.asyncio
async def test_stub_review_flagged():
    r = StubContentReviewer(banned_phrases=["违禁词1", "违禁词2"])
    v = await r.review("这是违禁词1的内容")
    assert v.flagged is True
    assert v.risk_level == "high"
    assert "banned_phrase" in v.categories
    assert "违禁词1" in v.detail


def test_get_reviewer_returns_stub_by_default():
    r = get_reviewer()
    assert isinstance(r, StubContentReviewer)


def test_review_verdict_model():
    v = ReviewVerdict(flagged=True, risk_level="critical", categories=["hate"], detail="x")
    assert v.flagged is True
    assert v.risk_level == "critical"
    assert v.categories == ["hate"]


def test_content_review_provider_is_abstract():
    import pytest
    with pytest.raises(TypeError):
        ContentReviewProvider()
