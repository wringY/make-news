# src/make_news/execution/batch_loader.py
"""选题清单加载：读 batch.yaml 并应用 defaults 到每条 item。"""
import copy
from make_news.config import load_config


def load_batch(path: str) -> dict:
    """加载选题清单，返回 {name, defaults, items}。

    items 已应用 defaults（单条覆盖默认）。每条 item 必须含 news_raw。
    """
    import os
    # path 可能是文件路径（非 configs/<name>.yaml 标准），直接读
    if os.path.isfile(path):
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        # 尝试作为 configs 下的配置名
        data = load_config(path)
    batch = data.get("batch", {})
    name = batch.get("name", "")
    defaults = batch.get("defaults", {})
    raw_items = batch.get("items", [])
    items = []
    for i, raw in enumerate(raw_items):
        item = copy.deepcopy(defaults)
        item.update(copy.deepcopy(raw))
        if not item.get("news_raw"):
            raise ValueError(f"第 {i} 条选题缺少 news_raw")
        items.append(item)
    return {"name": name, "defaults": defaults, "items": items}
