# src/make_news/providers/video.py
"""FFmpeg 视频合成。"""
import os
import subprocess


def compose_video(images: list[str], audios: list[str], out_path: str, duration_per_image: float = 3.0) -> str:
    """把图片序列 + 音频合成为视频。MVP 简化版：图片按 duration 拼接为视频，音频合并。"""
    if not images or not audios:
        raise ValueError("images 和 audios 都不能为空")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)

    # 1. 图片序列 → 视频（无音频）
    concat_path = out_path + ".concat.txt"
    with open(concat_path, "w") as f:
        for img in images:
            f.write(f"file '{os.path.abspath(img)}'\nduration {duration_per_image}\n")
        f.write(f"file '{os.path.abspath(images[-1])}'\n")
    silent_video = out_path + ".silent.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_path,
         "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
         "-pix_fmt", "yuv420p", silent_video],
        check=True, capture_output=True,
    )

    # 2. 合并音频
    audio_list = out_path + ".audio.txt"
    with open(audio_list, "w") as f:
        for a in audios:
            f.write(f"file '{os.path.abspath(a)}'\n")
    merged_audio = out_path + ".audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", audio_list, "-c", "copy", merged_audio],
        check=True, capture_output=True,
    )

    # 3. 合成最终视频
    subprocess.run(
        ["ffmpeg", "-y", "-i", silent_video, "-i", merged_audio,
         "-c:v", "copy", "-c:a", "aac", "-shortest", out_path],
        check=True, capture_output=True,
    )

    # 清理临时文件
    for tmp in [concat_path, silent_video, audio_list, merged_audio]:
        if os.path.isfile(tmp):
            os.remove(tmp)
    return out_path
