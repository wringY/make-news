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


class Config:
    """便捷访问器。"""
    @staticmethod
    def models() -> dict:
        return cached_config("models")

    @staticmethod
    def pipeline() -> dict:
        return cached_config("pipeline")

    @staticmethod
    def safety() -> dict:
        return cached_config("safety")
