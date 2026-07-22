# src/make_news/providers/reviewer.py
"""第三方内容审核 Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
from make_news.schema import ReviewVerdict


class ContentReviewProvider(ABC):
    @abstractmethod
    async def review(self, text: str) -> ReviewVerdict: ...


class StubContentReviewer(ContentReviewProvider):
    """不联网的桩实现，按本地 banned_phrases 模拟审核。"""
    def __init__(self, banned_phrases: list[str] | None = None):
        self._banned = banned_phrases or []

    async def review(self, text: str) -> ReviewVerdict:
        hits = [p for p in self._banned if p and p in text]
        if not hits:
            return ReviewVerdict(flagged=False)
        return ReviewVerdict(
            flagged=True, risk_level="high",
            categories=["banned_phrase"], detail=f"命中: {','.join(hits)}",
        )


def get_reviewer(config: dict | None = None) -> ContentReviewProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    reviewer_cfg = cfg.get("reviewer", {})
    name = reviewer_cfg.get("default_provider", "stub")
    spec = reviewer_cfg.get("providers", {}).get(name, {})
    if spec.get("type", "stub") == "stub":
        return StubContentReviewer(banned_phrases=spec.get("banned_phrases", []))
    raise ValueError(f"未知 reviewer provider: {name}")
