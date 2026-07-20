# src/make_news/orchestration/asset_node.py
"""素材生成与视频合成节点。"""
import os
import uuid
from make_news.providers.tts import TTSProvider
from make_news.providers.image import ImageProvider
from make_news.providers.video import compose_video as ffmpeg_compose
from make_news.providers.tts import get_tts
from make_news.providers.image import get_image
from make_news.schema import Asset, AssetManifest, VideoArtifact, MemoryItem
from make_news.skills.asset_dedup import AssetDedupSkill


async def generate_assets(state: dict, tts: TTSProvider | None = None,
                          image_provider: ImageProvider | None = None,
                          audio_dir: str = "data/output/audio",
                          store=None) -> AssetManifest:
    tts = tts or get_tts()
    image_provider = image_provider or get_image()
    os.makedirs(audio_dir, exist_ok=True)
    dedup = AssetDedupSkill(store=store) if store else None

    storyboard = state.get("storyboard") or {}
    shots = storyboard.get("shots", []) if isinstance(storyboard, dict) else []
    if not shots:
        return AssetManifest()

    images: list[Asset] = []
    audios: list[Asset] = []
    for shot in shots:
        image_prompt = shot.get("image_prompt")
        narration = shot.get("narration")
        index = shot.get("index")
        # 素材去重
        reused_path = None
        if dedup:
            r = await dedup.execute(query=image_prompt)
            if r["hit"]:
                reused_path = r["path"]
        if reused_path:
            images.append(Asset(kind="image", path=reused_path, source="reused"))
        else:
            p = await image_provider.generate(image_prompt, seed=str(index))
            images.append(Asset(kind="image", path=p, source="generated"))
            # F2 修复：新生成的图片写回 store（"materials" namespace），
            # 让去重库随生成而增长，AssetDedupSkill 跨任务复用。
            if store is not None:
                tag = ",".join(storyboard.get("tags", [])) if isinstance(storyboard, dict) else ""
                store.add(MemoryItem(
                    id=f"mat_{index}_{uuid.uuid4().hex}",
                    namespace="materials",
                    content=image_prompt,
                    metadata={"path": p, "tag": tag, "index": index, "source": "generated"},
                ))
        audio_path = os.path.join(audio_dir, f"shot_{index}.mp3")
        await tts.generate(narration, audio_path)
        audios.append(Asset(kind="audio", path=audio_path, source="generated"))
    return AssetManifest(images=images, audios=audios)


async def compose_video_node(state: dict, out_path: str = "data/output/news.mp4",
                             duration_per_image: float = 3.0) -> VideoArtifact:
    assets = state.get("assets") or {}
    image_assets = assets.get("images", []) if isinstance(assets, dict) else []
    audio_assets = assets.get("audios", []) if isinstance(assets, dict) else []
    if not image_assets or not audio_assets:
        raise ValueError("缺少素材，无法合成视频")
    path = ffmpeg_compose(
        images=[a.get("path") for a in image_assets],
        audios=[a.get("path") for a in audio_assets],
        out_path=out_path,
        duration_per_image=duration_per_image,
    )
    duration = duration_per_image * len(image_assets)
    return VideoArtifact(path=path, duration=duration, quality=7.5)
