"""反思决策节点：pass / retry / human。叠加基准对比信号。"""
from typing import Literal
from make_news.schema import ReviewResult, BaselineReport


def decide(
    review: ReviewResult,
    retry_count: int,
    max_retries: int,
    threshold: float,
    baseline: BaselineReport | None = None,
    baseline_retry_count: int = 0,
    max_baseline_retries: int = 1,
) -> Literal["pass", "retry", "human"]:
    # 1. 严重问题直接人工
    for issue in review.issues:
        if issue.severity == "critical":
            return "human"
    # 2. 分数达标
    if review.score >= threshold:
        # 基准对比只收紧不放宽：低于历史且基准重试未用尽 → retry
        if baseline is not None and baseline.below_baseline:
            if baseline_retry_count < max_baseline_retries:
                return "retry"
        return "pass"
    # 3. 分数不达标：常规重试
    if retry_count >= max_retries:
        return "human"
    return "retry"
