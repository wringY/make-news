from make_news.reflection.decision import decide
from make_news.schema import ReviewResult, Issue


def test_decide_pass_when_score_high():
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "pass"


def test_decide_retry_when_below_threshold():
    r = ReviewResult(score=5.0, passed=False)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "retry"


def test_decide_human_when_retries_exhausted():
    r = ReviewResult(score=5.0, passed=False)
    assert decide(r, retry_count=3, max_retries=3, threshold=7.5) == "human"


def test_decide_human_on_critical_issue():
    issue = Issue(location="x", severity="critical", description="事实错误")
    r = ReviewResult(score=9.0, passed=True, issues=[issue])
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5) == "human"
