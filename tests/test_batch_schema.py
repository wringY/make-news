# tests/test_batch_schema.py
import pytest
from make_news.schema import BatchItemStatus, BatchStatus


def test_batch_item_status_defaults():
    item = BatchItemStatus(index=0, task_id="t1", status="pending")
    assert item.index == 0
    assert item.task_id == "t1"
    assert item.status == "pending"
    assert item.channel is None
    assert item.error is None
    assert item.video_path is None


def test_batch_status_defaults():
    items = [BatchItemStatus(index=i, task_id="", status="pending") for i in range(3)]
    bs = BatchStatus(batch_id="b1", name="批次", total=3, items=items)
    assert bs.batch_id == "b1"
    assert bs.total == 3
    assert bs.succeeded == 0
    assert bs.failed == 0
    assert bs.running == 0
    assert bs.pending == 0
    assert bs.progress == 0.0


def test_batch_item_status_invalid_status():
    with pytest.raises(Exception):
        BatchItemStatus(index=0, task_id="t1", status="bogus")
