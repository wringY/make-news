# src/make_news/execution/channel_manager.py
"""多频道运行时管理：活跃频道列表 + 频道级资源路径。"""
from make_news.config import _safe_load


class ChannelManager:
    def __init__(self, base_dir: str = "data"):
        self._base_dir = base_dir
        self._channels = self._load_channels()

    def _load_channels(self) -> list[str]:
        """从 channels.yaml 加载所有已定义频道名。"""
        cfg = _safe_load("channels")
        return list(cfg.get("channels", {}).keys())

    def list_channels(self) -> list[str]:
        """所有已定义频道。"""
        return list(self._channels)

    def is_registered(self, channel: str) -> bool:
        """频道是否在 channels.yaml 中定义。"""
        return channel in self._channels

    def memory_paths(self, channel: str | None) -> dict:
        """频道的记忆 store 隔离路径。channel=None 用全局默认。"""
        if channel is None:
            return {"chroma": f"{self._base_dir}/chroma", "meta_db": f"{self._base_dir}/memory.db"}
        return {"chroma": f"{self._base_dir}/chroma_{channel}",
                "meta_db": f"{self._base_dir}/memory_{channel}.db"}

    def checkpoint_dir(self, channel: str | None) -> str:
        """频道的 checkpoint 隔离目录。channel=None 用全局默认。"""
        if channel is None:
            return f"{self._base_dir}/checkpoints"
        return f"{self._base_dir}/checkpoints/{channel}"
