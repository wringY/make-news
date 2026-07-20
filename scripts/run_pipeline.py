# scripts/run_pipeline.py
"""端到端运行入口。"""
import asyncio
import sys
import os

# 让 src 可导入
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.orchestration.main_graph import run_pipeline


async def main():
    news_path = sys.argv[1] if len(sys.argv) > 1 else "configs/sample_news.txt"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "data/output/news.mp4"
    with open(news_path, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()
    print(f"[run_pipeline] 开始生产，新闻来源: {news_path}")
    state = await run_pipeline(
        news_raw=news_raw,
        url=news_path,
        out_path=out_path,
        task_id="run1",
    )
    video = state["video"]
    # state["video"] 经 model_dump() 序列化为 dict（见 main_graph.compose_node）
    path = video["path"] if isinstance(video, dict) else video.path
    duration = video["duration"] if isinstance(video, dict) else video.duration
    print(f"[run_pipeline] 完成，成品: {path}")
    print(f"[run_pipeline] 时长: {duration}s")


if __name__ == "__main__":
    asyncio.run(main())
