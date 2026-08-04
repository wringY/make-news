"""分发 Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
from make_news.schema import PublishResult


class DistributionProvider(ABC):
    @abstractmethod
    async def publish(self, video_path: str, metadata: dict | None = None,
                      channel: str | None = None) -> PublishResult: ...


class StubDistributionProvider(DistributionProvider):
    """本地桩实现：把发布记录到 JSON 文件，返回假 video_id。"""
    def __init__(self, output_dir: str = "data/published"):
        self._output_dir = output_dir

    async def publish(self, video_path, metadata=None, channel=None) -> PublishResult:
        import os, uuid, json
        os.makedirs(self._output_dir, exist_ok=True)
        video_id = f"stub_{uuid.uuid4().hex[:8]}"
        record = {"video_id": video_id, "platform": "stub", "video_path": video_path,
                  "channel": channel, "metadata": metadata or {}}
        with open(os.path.join(self._output_dir, f"{video_id}.json"), "w") as f:
            json.dump(record, f, ensure_ascii=False)
        return PublishResult(video_id=video_id, platform="stub", url=f"stub://{video_id}",
                             metadata=record)


def get_distributor(config: dict | None = None) -> DistributionProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    dist_cfg = cfg.get("distributor", {})
    name = dist_cfg.get("default_provider", "stub")
    spec = dist_cfg.get("providers", {}).get(name, {})
    if spec.get("type", "stub") == "stub":
        return StubDistributionProvider(output_dir=spec.get("output_dir", "data/published"))
    raise ValueError(f"未知 distributor provider: {name}")
