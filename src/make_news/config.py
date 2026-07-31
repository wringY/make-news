"""配置加载。配置文件放 configs/ 目录。"""
import os
import yaml
from functools import lru_cache

_DEFAULT_DIR = os.environ.get("MAKE_NEWS_CONFIGS", "configs")


def load_config(name: str, configs_dir: str | None = None) -> dict:
    """加载 configs/<name>.yaml。"""
    base = configs_dir or _DEFAULT_DIR
    path = os.path.join(base, f"{name}.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=8)
def cached_config(name: str) -> dict:
    return load_config(name)


def _safe_load(name: str) -> dict:
    """加载配置，文件不存在返回空 dict。"""
    try:
        return load_config(name)
    except FileNotFoundError:
        return {}


def _deep_merge(overlay: dict, base: dict) -> dict:
    """深度合并：overlay 覆盖 base，dict 递归合并，非 dict（标量/list）直接覆盖。"""
    result = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(v, result[k])
        else:
            result[k] = v
    return result


def load_channel(channel: str | None = None) -> dict:
    """加载合并后的配置：频道 channels.yaml → default → pipeline.yaml 全局。

    channel=None 时返回 pipeline.yaml 全局（向后兼容）。
    """
    base = load_config("pipeline")
    channels_cfg = _safe_load("channels")
    if not channels_cfg:
        return base
    default = channels_cfg.get("default", {})
    if channel is None or channel not in channels_cfg.get("channels", {}):
        return _deep_merge(default, base)
    ch = channels_cfg["channels"][channel]
    merged = _deep_merge(default, base)
    return _deep_merge(ch, merged)


class Config:
    """便捷访问器。"""

    @staticmethod
    def models() -> dict:
        return cached_config("models")

    @staticmethod
    def pipeline(channel: str | None = None) -> dict:
        if channel is None:
            return cached_config("pipeline")
        return load_channel(channel)

    @staticmethod
    def safety() -> dict:
        return cached_config("safety")
