# scripts/distribute_and_collect.py
"""分发视频并回收播放反馈。

用法：python scripts/distribute_and_collect.py [video_path] [--channel X]
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.distribution.provider import get_distributor
from make_news.distribution.collector import get_collector
from make_news.distribution.writer import FeedbackWriter
from make_news.memory.store import ChromaMemoryStore
from make_news.execution.channel_manager import ChannelManager


async def main():
    video_path = sys.argv[1] if len(sys.argv) > 1 else "data/output/news.mp4"
    channel = os.environ.get("CHANNEL")
    cm = ChannelManager()
    paths = cm.memory_paths(channel)
    store = ChromaMemoryStore(persist_dir=paths["chroma"], meta_db=paths["meta_db"])
    distributor = get_distributor()
    collector = get_collector()
    writer = FeedbackWriter(store)
    pub = await distributor.publish(video_path, channel=channel)
    print(f"[distribute] video_id={pub.video_id} url={pub.url}")
    fb = await collector.collect(pub.video_id, channel=channel)
    writer.write(fb)
    print(f"[distribute] 反馈已回收: views={fb.views} completion={fb.completion_rate} quality={fb.quality_score}")


if __name__ == "__main__":
    asyncio.run(main())
