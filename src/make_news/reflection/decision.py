"""反思决策节点：pass / retry / human。"""
from typing import Literal
from make_news.schema import ReviewResult


def decide(review: ReviewResult, retry_count: int, max_retries: int, threshold: float) -> Literal["pass", "retry", "human"]:
    # 严重问题直接人工
    for issue in review.issues:
        if issue.severity == "critical":
            return "human"
    if review.score >= threshold:
        return "pass"
    if retry_count >= max_retries:
        return "human"
    return "retry"
