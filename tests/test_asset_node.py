# tests/test_asset_node.py
import pytest
from make_news.orchestration.state import make_initial_state
from make_news.orchestration.asset_node import generate_assets, compose_video_node
from make_news.providers.tts import TTSProvider
from make_news.providers.image import PlaceholderImageProvider
from make_news.schema import Shot, Storyboard
from make_news.memory.store import ChromaMemoryStore

class FakeTTS(TTSProvider):
    async def generate(self, text, out_path):
        import os
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f: f.write(b"\x00\x00\x00\x00")
        return out_path

@pytest.mark.asyncio
async def test_generate_assets_creates_images_and_audios(tmp_path):
    state = make_initial_state("t1", "n", "u")
    # Task 12 契约：make_initial_state 返回的 storyboard 是 model_dump() 的 dict。
    # 此处通过下标赋以 dict 形态真实还原 state 串联形态。
    state["storyboard"] = Storyboard(shots=[
        Shot(index=0, narration="第一句", image_prompt="图1", duration=2.0),
        Shot(index=1, narration="第二句", image_prompt="图2", duration=2.0),
    ]).model_dump()
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    new_assets = await generate_assets(state, tts=FakeTTS(), image_provider=PlaceholderImageProvider(out_dir=str(tmp_path/"img")), audio_dir=str(tmp_path/"aud"), store=store)
    assert len(new_assets.images) == 2
    assert len(new_assets.audios) == 2


@pytest.mark.asyncio
async def test_generate_assets_writes_back_to_store(tmp_path):
    """F2 修复：新生成的图片应写回 store 的 materials namespace，使去重库增长。"""
    state = make_initial_state("t1", "n", "u")
    state["storyboard"] = Storyboard(shots=[
        Shot(index=0, narration="第一句", image_prompt="一只猫在窗台", duration=2.0),
    ]).model_dump()
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    await generate_assets(
        state,
        tts=FakeTTS(),
        image_provider=PlaceholderImageProvider(out_dir=str(tmp_path/"img")),
        audio_dir=str(tmp_path/"aud"),
        store=store,
    )
    # 写回后应能在 materials namespace 检索到该素材
    hits = store.search("materials", "一只猫在窗台", k=5)
    assert len(hits) == 1
    assert hits[0].content == "一只猫在窗台"
    assert hits[0].metadata.get("path", "").endswith(".png")
    assert hits[0].metadata.get("source") == "generated"

@pytest.mark.asyncio
async def test_generate_assets_falls_back_when_reused_path_missing(tmp_path):
    """回归修复：去重命中但 path 指向的文件不存在时，应回退新生成而非复用陈旧路径。"""
    import os
    from make_news.schema import MemoryItem
    state = make_initial_state("t1", "n", "u")
    state["storyboard"] = Storyboard(shots=[
        Shot(index=0, narration="第一句", image_prompt="一只猫在窗台", duration=2.0),
    ]).model_dump()
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    # 往 store 写一条 materials 记录，path 指向一个不存在的文件
    stale_path = str(tmp_path / "missing.png")
    assert not os.path.isfile(stale_path)
    store.add(MemoryItem(
        id="mat_stale_0",
        namespace="materials",
        content="一只猫在窗台",
        metadata={"path": stale_path, "tag": "", "index": 0, "source": "generated"},
    ))
    new_assets = await generate_assets(
        state,
        tts=FakeTTS(),
        image_provider=PlaceholderImageProvider(out_dir=str(tmp_path/"img")),
        audio_dir=str(tmp_path/"aud"),
        store=store,
    )
    assert len(new_assets.images) == 1
    asset = new_assets.images[0]
    # 应新生成而非复用陈旧路径
    assert asset.source == "generated"
    assert asset.path != stale_path
    assert os.path.isfile(asset.path)


@pytest.mark.asyncio
async def test_compose_video_node_produces_file(tmp_path):
    state = make_initial_state("t1", "n", "u")
    from make_news.providers.image import PlaceholderImageProvider
    from make_news.schema import Asset, AssetManifest
    img = PlaceholderImageProvider(out_dir=str(tmp_path/"img"))
    p1 = await img.generate("a", seed="1")
    p2 = await img.generate("b", seed="2")
    # compose_video 用 `ffmpeg -f concat -c copy` 合并音频，对非音频文件（PNG）会解码失败。
    # 因此用 ffmpeg 生成真实的静音 mp3 作为音频占位（而非复用图片路径）。
    import subprocess
    a1 = str(tmp_path / "a1.mp3")
    a2 = str(tmp_path / "a2.mp3")
    for a in (a1, a2):
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
             "-t", "1", "-c:a", "libmp3lame", a],
            check=True, capture_output=True,
        )
    # Task 12 契约：state["assets"] 是 model_dump() 的 dict，asset_node 以 dict 下标读取。
    state["assets"] = AssetManifest(
        images=[Asset(kind="image", path=p1), Asset(kind="image", path=p2)],
        audios=[Asset(kind="audio", path=a1), Asset(kind="audio", path=a2)],
    ).model_dump()
    out = str(tmp_path / "out.mp4")
    video = await compose_video_node(state, out_path=out, duration_per_image=1.0)
    import os
    assert os.path.isfile(video.path)
