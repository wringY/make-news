# tests/test_distribution.py
import pytest
import os
from make_news.distribution.provider import DistributionProvider, StubDistributionProvider, get_distributor
from make_news.schema import PublishResult


@pytest.mark.asyncio
async def test_stub_publish_returns_result(tmp_path):
    d = StubDistributionProvider(output_dir=str(tmp_path / "pub"))
    r = await d.publish("/tmp/video.mp4", channel="politics")
    assert isinstance(r, PublishResult)
    assert r.platform == "stub"
    assert r.video_id.startswith("stub_")
    assert "stub://" in r.url
    # JSON 文件生成
    assert os.path.isfile(os.path.join(str(tmp_path / "pub"), f"{r.video_id}.json"))


def test_get_distributor_returns_stub_by_default():
    d = get_distributor()
    assert isinstance(d, StubDistributionProvider)


def test_distribution_provider_is_abstract():
    with pytest.raises(TypeError):
        DistributionProvider()
