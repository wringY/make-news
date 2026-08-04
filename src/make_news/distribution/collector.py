# src/make_news/distribution/collector.py
"""播放反馈回收 Provider 抽象 + Stub。"""
from abc import ABC, abstractmethod
from make_news.schema import PlaybackFeedback


class PlaybackCollector(ABC):
    @abstractmethod
    async def collect(self, video_id: str, channel: str | None = None) -> PlaybackFeedback: ...


class StubPlaybackCollector(PlaybackCollector):
    """桩实现：基于 video_id 哈希生成确定性假指标。"""
    async def collect(self, video_id, channel=None) -> PlaybackFeedback:
        import hashlib
        h = hashlib.md5(video_id.encode()).hexdigest()
        views = int(h[0:6], 16) % 10000 + 100
        completion = (int(h[6:8], 16) % 100) / 100.0
        likes = int(h[8:12], 16) % 500
        coins = int(h[12:16], 16) % 100
        watch = (int(h[16:20], 16) % 300) + 10.0
        # quality_score: views 归一 + 完播 + 互动
        views_norm = min(views / 10000.0, 1.0)
        interaction = min((likes + coins) / 600.0, 1.0)
        quality = views_norm * 0.4 + completion * 0.4 + interaction * 0.2
        return PlaybackFeedback(
            video_id=video_id, channel=channel, views=views,
            completion_rate=round(completion, 4), likes=likes, coins=coins,
            avg_watch_duration=watch, quality_score=round(quality, 4),
        )


def get_collector(config: dict | None = None) -> PlaybackCollector:
    from make_news.config import Config
    cfg = config or Config.models()
    coll_cfg = cfg.get("collector", {})
    name = coll_cfg.get("default_provider", "stub")
    if name == "stub":
        return StubPlaybackCollector()
    raise ValueError(f"未知 collector provider: {name}")
