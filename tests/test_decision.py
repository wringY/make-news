from make_news.reflection.decision import decide
from make_news.schema import BaselineReport, ReviewResult, Issue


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


# 追加到 tests/test_decision.py
def _baseline(below: bool, n=10):
    return BaselineReport(sample_size=n, percentile=20.0 if below else 90.0,
                          mean=8.0, std=0.5, below_baseline=below, note="x")


def test_decide_pass_when_score_high_and_not_below_baseline():
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=False)) == "pass"


def test_decide_retry_when_passes_threshold_but_below_baseline():
    r = ReviewResult(score=8.0, passed=True)  # >= 7.5 但 below_baseline
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=True),
                  baseline_retry_count=0, max_baseline_retries=1) == "retry"


def test_decide_pass_when_baseline_retry_exhausted():
    r = ReviewResult(score=8.0, passed=True)
    # below_baseline 但基准重试已用尽（baseline_retry_count >= max）
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=True),
                  baseline_retry_count=1, max_baseline_retries=1) == "pass"


def test_decide_baseline_none_keeps_phase1_behavior():
    # baseline=None 时行为与第一阶段完全一致
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5, baseline=None) == "pass"
    r2 = ReviewResult(score=5.0, passed=False)
    assert decide(r2, retry_count=0, max_retries=3, threshold=7.5, baseline=None) == "retry"
