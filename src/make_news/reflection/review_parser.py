"""共享的评审输出解析：SCORE/ISSUES/SUGGESTIONS → ReviewResult。"""
import re
from make_news.schema import ReviewResult, Issue
from make_news.config import Config


def parse_review(text: str, stage: str) -> ReviewResult:
    m = re.search(r"SCORE:\s*([0-9.]+)", text)
    score = float(m.group(1)) if m else 7.0
    threshold = Config.pipeline().get("reflection", {}).get("thresholds", {}).get(stage, 7.0)
    issues = []
    im = re.search(r"ISSUES:\s*(.*?)(?=SUGGESTIONS:|$)", text, re.S)
    if im and im.group(1).strip():
        issues.append(Issue(location=stage, severity="medium",
                            description=im.group(1).strip()[:200]))
    sm = re.search(r"SUGGESTIONS:\s*(.*)", text, re.S)
    suggestions = sm.group(1).strip()[:300] if sm else ""
    return ReviewResult(score=score, passed=score >= threshold,
                        issues=issues, suggestions=suggestions)
