"""BatchRunner：批量提交与汇总。复用 PipelineExecutor，顺序串行。"""
import uuid as _uuid
from make_news.execution.base import PipelineExecutor
from make_news.schema import BatchItemStatus, BatchStatus


class BatchRunner:
    def __init__(self, executor: PipelineExecutor):
        self._executor = executor
        self._batches: dict[str, BatchStatus] = {}

    async def batch_submit(self, items: list[dict], name: str = "") -> str:
        """逐条 submit 选题清单，返回 batch_id。顺序串行。"""
        batch_id = f"batch_{_uuid.uuid4().hex[:8]}"
        item_statuses = [
            BatchItemStatus(index=i, task_id="", status="pending", channel=item.get("channel"))
            for i, item in enumerate(items)
        ]
        self._batches[batch_id] = BatchStatus(
            batch_id=batch_id, name=name, total=len(items),
            items=item_statuses, succeeded=0, failed=0, running=0,
            pending=len(items), progress=0.0,
        )
        for i, item in enumerate(items):
            item_statuses[i].status = "running"
            try:
                task_id = await self._executor.submit(
                    news_raw=item["news_raw"],
                    url=item.get("url", ""),
                    channel=item.get("channel"),
                    out_path=item.get("out_path", ""),
                    audio_dir=item.get("audio_dir", "data/output/audio"),
                    image_dir=item.get("image_dir", "data/output/images"),
                    task_id=f"{batch_id}_{i}",
                )
                item_statuses[i].task_id = task_id
            except Exception as e:
                item_statuses[i].status = "failed"
                item_statuses[i].error = str(e)
        return batch_id

    def get_batch_status(self, batch_id: str) -> BatchStatus | None:
        """汇总每任务状态 + 整体进度。"""
        if batch_id not in self._batches:
            return None
        batch = self._batches[batch_id]
        for item in batch.items:
            if item.task_id:
                st = self._executor.get_status(item.task_id)
                item.status = st.status
                item.error = st.error
                if st.result:
                    item.video_path = st.result.get("video", {}).get("path")
        batch.succeeded = sum(1 for i in batch.items if i.status == "success")
        batch.failed = sum(1 for i in batch.items if i.status == "failed")
        batch.running = sum(1 for i in batch.items if i.status == "running")
        batch.pending = sum(1 for i in batch.items if i.status == "pending")
        batch.progress = (batch.succeeded + batch.failed) / batch.total if batch.total else 0.0
        return batch
