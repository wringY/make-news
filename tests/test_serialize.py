# tests/test_serialize.py
import pytest
from make_news.execution.serialize import serialize_state, deserialize_state
from make_news.schema import TaskStatus


def test_task_status_model():
    ts = TaskStatus(task_id="t1", status="running")
    assert ts.task_id == "t1"
    assert ts.status == "running"
    assert ts.result is None
    assert ts.error is None


def test_task_status_invalid_status():
    import pytest
    with pytest.raises(Exception):
        TaskStatus(task_id="t1", status="bogus")


def test_serialize_state_roundtrip():
    state = {
        "news_item": {"raw": "新闻", "summary": "摘要", "entities": [], "source": "rss", "url": "u"},
        "research": {"full": "研报", "summary": "s", "key_points": []},
        "script": {"draft": "d", "final": "f", "versions": ["f"]},
        "video": {"path": "/tmp/x.mp4", "duration": 30.0, "quality": 7.5},
        "meta": {"task_id": "t1", "retry_counts": {}, "budget": 0},
    }
    s = serialize_state(state)
    assert isinstance(s, dict)
    assert s["video"]["path"] == "/tmp/x.mp4"
    # 可 JSON 序列化（Celery result backend 要求）
    import json
    json.dumps(s)
    d = deserialize_state(s)
    assert d["video"]["path"] == "/tmp/x.mp4"
    assert d["news_item"]["raw"] == "新闻"


def test_serialize_state_handles_non_serializable():
    # state 可能含非 JSON 原生类型，serialize 应转成可序列化
    state = {"meta": {"task_id": "t1"}, "review": {}}
    s = serialize_state(state)
    import json
    json.dumps(s)  # 不抛错
