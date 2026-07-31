# scripts/submit_batch.py
"""批量提交选题清单入口。

用法：python scripts/submit_batch.py [batch_yaml]
默认用 InlineExecutor（顺序串行）；配 execution.backend=celery 用 CeleryExecutor。
"""
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.base import get_executor
from make_news.execution.batch import BatchRunner
from make_news.execution.batch_loader import load_batch


async def main():
    batch_path = sys.argv[1] if len(sys.argv) > 1 else "configs/batch_sample.yaml"
    batch = load_batch(batch_path)
    executor = get_executor()
    runner = BatchRunner(executor)
    print(f"[batch] executor={type(executor).__name__}, name={batch.get('name', '')}")
    batch_id = await runner.batch_submit(batch["items"], name=batch.get("name", ""))
    print(f"[batch] batch_id={batch_id}, total={len(batch['items'])}")
    while True:
        st = runner.get_batch_status(batch_id)
        print(f"[batch] progress={st.progress:.0%} success={st.succeeded} failed={st.failed}")
        if st.running + st.pending == 0:
            break
        time.sleep(2)
    print(f"[batch] 完成: success={st.succeeded}/{st.total}, failed={st.failed}/{st.total}")


if __name__ == "__main__":
    asyncio.run(main())
