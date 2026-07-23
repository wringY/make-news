"""state ↔ 可序列化 dict（供 Celery result backend / TaskStatus.result 使用）。"""
import json
from pydantic import BaseModel


def _to_jsonable(obj):
    """递归把 state 转成 JSON 可序列化结构。"""
    if isinstance(obj, BaseModel):
        return _to_jsonable(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    # 兜底：转字符串
    return str(obj)


def serialize_state(state) -> dict:
    """把 state（dict 或含 BaseModel）转成 JSON 可序列化 dict。"""
    return _to_jsonable(state)


def deserialize_state(d: dict) -> dict:
    """反序列化（当前 state 是纯 dict 视图，直接返回 JSON 可序列化 dict）。"""
    return d
