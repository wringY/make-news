# src/make_news/distribution/writer.py
"""播放反馈写入/检索 playback namespace。"""
from make_news.memory.store import MemoryStore
from make_news.schema import PlaybackFeedback
from make_news.execution.channel_namespace import _namespace


class FeedbackWriter:
    def __init__(self, store: MemoryStore):
        self.store = store

    def write(self, feedback: PlaybackFeedback) -> str:
        ns = _namespace("playback", feedback.channel)
        return self.store.add(feedback.to_memory_item(namespace=ns))


class FeedbackReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, channel: str | None = None, k: int = 20) -> list[PlaybackFeedback]:
        ns = _namespace("playback", channel)
        items = self.store.search(ns, query="playback", k=k)
        return [PlaybackFeedback.from_memory_item(it) for it in items]
