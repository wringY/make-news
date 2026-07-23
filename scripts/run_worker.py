# scripts/run_worker.py
"""Celery worker 启动入口。

生产部署：python scripts/run_worker.py
等价于：celery -A make_news.execution.celery_app worker --loglevel=info -Q pipeline-queue
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from make_news.execution.celery_app import get_celery_app, run_pipeline_task


def main():
    app = get_celery_app()
    # 注册任务
    app.task(name="make_news.execution.run_pipeline")(run_pipeline_task)
    # 启动 worker
    app.worker_main(["worker", "--loglevel=info", "-Q", "pipeline-queue"])


if __name__ == "__main__":
    main()
