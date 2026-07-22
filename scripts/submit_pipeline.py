# scripts/submit_pipeline.py
"""异步提交新闻生产任务入口。

用法：python scripts/submit_pipeline.py [news_file] [out_path]
默认用 InlineExecutor（同步执行）；配 configs/pipeline.yaml execution.backend=celery 用 CeleryExecutor。
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.base import get_executor


async def main():
    news_path = sys.argv[1] if len(sys.argv) > 1 else "configs/sample_news.txt"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "data/output/news.mp4"
    with open(news_path, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()

    executor = get_executor()
    print(f"[submit] executor={type(executor).__name__}")
    task_id = await executor.submit(
        news_raw=news_raw,
        url=news_path,
        out_path=out_path,
        task_id="submit1",
    )
    print(f"[submit] task_id={task_id}")

    # 轮询状态
    import time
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
