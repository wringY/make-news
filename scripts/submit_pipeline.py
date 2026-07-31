# scripts/submit_pipeline.py
"""异步提交新闻生产任务入口。

用法：python scripts/submit_pipeline.py [news_file] [out_path] [--channel CHANNEL]
默认用 InlineExecutor（同步执行）；配 configs/pipeline.yaml execution.backend=celery 用 CeleryExecutor。
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.base import get_executor


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("news_file", nargs="?", default="configs/sample_news.txt")
    parser.add_argument("out_path", nargs="?", default="data/output/news.mp4")
    parser.add_argument("--channel", default=None, help="频道名（如 politics/tech）")
    args = parser.parse_args()

    with open(args.news_file, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()

    executor = get_executor()
    print(f"[submit] executor={type(executor).__name__}, channel={args.channel}")
    task_id = await executor.submit(
        news_raw=news_raw,
        url=args.news_file,
        out_path=args.out_path,
        task_id="submit1",
        channel=args.channel,
    )
    print(f"[submit] task_id={task_id}")

    # 轮询状态
    while True:
        st = executor.get_status(task_id)
        print(f"[submit] status={st.status}")
        if st.status in ("success", "failed"):
            break
        time.sleep(2)

    if st.status == "success":
        result = executor.get_result(task_id)
        print(f"[submit] 完成: {result.get('video', {}).get('path', '')}")
    else:
        print(f"[submit] 失败: {st.error}")


if __name__ == "__main__":
    asyncio.run(main())
