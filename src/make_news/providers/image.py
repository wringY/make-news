# src/make_news/providers/image.py
"""图像 Provider 抽象 + 占位实现（生成纯色 PNG）。"""
from abc import ABC, abstractmethod
import os
import hashlib


class ImageProvider(ABC):
    @abstractmethod
    async def generate(self, prompt: str, out_path: str | None = None, seed: str = "") -> str: ...


class PlaceholderImageProvider(ImageProvider):
    def __init__(self, out_dir: str = "data/output/images"):
        self.out_dir = out_dir

    async def generate(self, prompt: str, out_path: str | None = None, seed: str = "") -> str:
        from PIL import Image
        os.makedirs(self.out_dir, exist_ok=True)
        h = hashlib.md5((prompt + seed).encode()).hexdigest()
        path = out_path or os.path.join(self.out_dir, f"{h}.png")
        # 用 prompt 哈希生成确定性颜色
        r = int(h[0:2], 16); g = int(h[2:4], 16); b = int(h[4:6], 16)
        Image.new("RGB", (1280, 720), (r, g, b)).save(path)
        return path


def get_image(config: dict | None = None) -> ImageProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    name = cfg["image"]["default_provider"]
    spec = cfg["image"]["providers"][name]
    if spec["type"] == "placeholder":
        return PlaceholderImageProvider()
    raise ValueError(f"未知 image provider: {name}")
