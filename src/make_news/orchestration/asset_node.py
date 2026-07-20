# src/make_news/orchestration/asset_node.py
"""素材生成与视频合成节点。"""
import os
from make_news.providers.tts import TTSProvider
from make_news.providers.image import ImageProvider
from make_news.providers.video import compose_video as ffmpeg_compose
from make_news.providers.tts import get_tts
from make_news.providers.image import get_image
from make_news.schema import Asset, AssetManifest, VideoArtifact
from make_news.skills.asset_dedup import AssetDedupSkill


async def generate_assets(state: dict, tts: TTSProvider | None = None,
                          image_provider: ImageProvider | None = None,
                          audio_dir: str = "data/output/audio",
                          store=None) -> AssetManifest:
    tts = tts or get_tts()
    image_provider = image_provider or get_image()
    os.makedirs(audio_dir, exist_ok=True)
    dedup = AssetDedupSkill(store=store) if store else None

    storyboard = state.get("storyboard")
    if not storyboard or not storyboard.shots:
        return AssetManifest()

    images: list[Asset] = []
    audios: list[Asset] = []
    for shot in storyboard.shots:
        # 素材去重
        reused_path = None
        if dedup:
            r = await dedup.execute(query=shot.image_prompt)
            if r["hit"]:
                reused_path = r["path"]
        if reused_path:
            images.append(Asset(kind="image", path=reused_path, source="reused"))
        else:
            p = await image_provider.generate(shot.image_prompt, seed=str(shot.index))
            images.append(Asset(kind="image", path=p, source="generated"))
        audio_path = os.path.join(audio_dir, f"shot_{shot.index}.mp3")
        await tts.generate(shot.narration, audio_path)
        audios.append(Asset(kind="audio", path=audio_path, source="generated"))
    return AssetManifest(images=images, audios=audios)


async def compose_video_node(state: dict, out_path: str = "data/output/news.mp4",
                             duration_per_image: float = 3.0) -> VideoArtifact:
    assets = state.get("assets")
    if not assets or not assets.images or not assets.audios:
        raise ValueError("缺少素材，无法合成视频")
    path = ffmpeg_compose(
        images=[a.path for a in assets.images],
        audios=[a.path for a in assets.audios],
        out_path=out_path,
        duration_per_image=duration_per_image,
    )
    duration = duration_per_image * len(assets.images)
    return VideoArtifact(path=path, duration=duration, quality=7.5)
