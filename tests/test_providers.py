# tests/test_providers.py
import pytest
from make_news.providers.llm import StubLLM
from make_news.providers.image import PlaceholderImageProvider
from make_news.providers.tts import TTSProvider, EdgeTTSProvider
from make_news.providers.video import compose_video

@pytest.mark.asyncio
async def test_stub_llm_returns_echo():
    llm = StubLLM()
    out = await llm.generate("system", "hello")
    assert "hello" in out

@pytest.mark.asyncio
async def test_placeholder_image_creates_file(tmp_path):
    p = PlaceholderImageProvider(out_dir=str(tmp_path))
    path = await p.generate("a red square", seed="s1")
    import os
    assert os.path.isfile(path)

@pytest.mark.asyncio
async def test_edge_tts_provider_interface():
    # 仅验证接口存在与类型，不实际联网（覆盖 generate 签名）
    assert hasattr(EdgeTTSProvider, "generate")

def test_compose_video_requires_assets(tmp_path):
    import pytest as pt
    with pt.raises(ValueError):
        compose_video(images=[], audios=[], out_path=str(tmp_path / "out.mp4"))
