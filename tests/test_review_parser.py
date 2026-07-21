from make_news.reflection.review_parser import parse_review
from make_news.schema import ReviewResult


def test_parse_score_and_issues():
    text = "SCORE:8.5\nISSUES:节奏偏慢，开头太长\nSUGGESTIONS:加快开头"
    r = parse_review(text, stage="script")
    assert isinstance(r, ReviewResult)
    assert r.score == 8.5
    assert r.suggestions == "加快开头"
    assert len(r.issues) == 1
    assert r.issues[0].severity == "medium"


def test_parse_missing_score_defaults():
    r = parse_review("no score here", stage="script")
    assert r.score == 7.0
    # 注意：passed 由阈值决定，7.0 < script 阈值 7.5 → False
    assert r.passed is False


def test_parse_no_issues():
    text = "SCORE:9.0\nISSUES:\nSUGGESTIONS:"
    r = parse_review(text, stage="script")
    assert r.score == 9.0
    assert r.issues == []
