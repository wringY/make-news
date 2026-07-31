# tests/test_batch_loader.py
import pytest
import os
import yaml
from make_news.execution.batch_loader import load_batch


def test_load_batch_applies_defaults(tmp_path):
    """defaults 应用到每条 item，单条覆盖默认。"""
    batch_file = tmp_path / "batch.yaml"
    batch_file.write_text("""
batch:
  name: 测试批次
  defaults:
    channel: politics
    out_dir: data/output/batch
  items:
    - news_raw: 选题一
      channel: tech
    - news_raw: 选题二
""", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["name"] == "测试批次"
    assert len(result["items"]) == 2
    # item0 覆盖 defaults.channel
    assert result["items"][0]["channel"] == "tech"
    # item1 用 defaults.channel
    assert result["items"][1]["channel"] == "politics"
    # 两条都有 news_raw
    assert result["items"][0]["news_raw"] == "选题一"
    assert result["items"][1]["news_raw"] == "选题二"


def test_load_batch_missing_news_raw_raises(tmp_path):
    batch_file = tmp_path / "bad.yaml"
    batch_file.write_text("""
batch:
  items:
    - url: http://x
""", encoding="utf-8")
    with pytest.raises(ValueError, match="news_raw"):
        load_batch(str(batch_file))


def test_load_batch_empty_items(tmp_path):
    batch_file = tmp_path / "empty.yaml"
    batch_file.write_text("batch:\n  name: 空\n  items: []\n", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["items"] == []


def test_load_batch_no_defaults(tmp_path):
    """无 defaults 段时，item 字段直接用自身值。"""
    batch_file = tmp_path / "nodesf.yaml"
    batch_file.write_text("""
batch:
  items:
    - news_raw: 选题
      channel: tech
""", encoding="utf-8")
    result = load_batch(str(batch_file))
    assert result["items"][0]["channel"] == "tech"
