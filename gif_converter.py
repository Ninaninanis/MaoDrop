import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

from media_utils import format_bytes, get_ffmpeg_exe, probe_video_info, unique_path

QUALITY_PRESETS: dict[str, dict[str, str]] = {
    "high": {
        "palettegen": "max_colors=256:stats_mode=diff",
        "paletteuse": "dither=bayer:bayer_scale=3:diff_mode=rectangle",
    },
    "medium": {
        "palettegen": "max_colors=128:stats_mode=diff",
        "paletteuse": "dither=bayer:bayer_scale=4:diff_mode=rectangle",
    },
    "compact": {
        "palettegen": "max_colors=64:stats_mode=full",
        "paletteuse": "dither=sierra2_4a",
    },
}


def convert_video_to_gif(
    input_path: Path,
    output_dir: Path,
    *,
    output_stem: str | None = None,
    start_time: float = 0.0,
    end_time: float | None = None,
    fps: int = 15,
    width: int = 480,
    quality: str = "high",
    speed: float = 1.0,
    loop: int = 0,
    playback_mode: str = "normal",  # normal, reverse, boomerang
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Convert a video file into a high-quality palette-optimized GIF using FFmpeg."""
    input_path = Path(input_path)
    if not input_path.exists():
        raise FileNotFoundError(f"Arquivo de vídeo não encontrado: {input_path}")

    ffmpeg = get_ffmpeg_exe()
    info = probe_video_info(input_path)
    total_duration = info.get("duration") or 0.0

    start = max(0.0, float(start_time or 0.0))
    end = float(end_time) if (end_time is not None and float(end_time) > 0) else total_duration
    if total_duration > 0 and end > total_duration:
        end = total_duration
    if end > 0 and end <= start:
        end = total_duration if total_duration > start else start + 5.0

    clip_duration = max(0.1, end - start) if end > start else max(0.1, total_duration)

    fps = max(5, min(30, int(fps or 15)))
    width = int(width or 0)
    if width < 0:
        width = 0
    speed = max(0.25, min(4.0, float(speed or 1.0)))
    preset = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["high"])
    loop_val = 0 if int(loop) == 0 else -1
    mode = playback_mode if playback_mode in ("normal", "reverse", "boomerang") else "normal"

    stem = output_stem or f"{input_path.stem}_gif"
    output_path = unique_path(Path(output_dir), stem, ".gif")

    # Build FFmpeg filter chain
    filters: list[str] = []
    if abs(speed - 1.0) > 0.01:
        filters.append(f"setpts=PTS/{speed:.3f}")
    filters.append(f"fps={fps}")
    if width > 0:
        filters.append(f"scale='min({width},iw)':-1:flags=lanczos")

    base_chain = ",".join(filters)

    if mode == "reverse":
        prep = f"[0:v]{base_chain},reverse[v]"
    elif mode == "boomerang":
        prep = (
            f"[0:v]{base_chain},split[vf][vr0];"
            f"[vr0]reverse[vr];"
            f"[vf][vr]concat=n=2:v=1:a=0[v]"
        )
    else:
        prep = f"[0:v]{base_chain}[v]"

    filter_complex = (
        f"{prep};"
        f"[v]split[s0][s1];"
        f"[s0]palettegen={preset['palettegen']}[p];"
        f"[s1][p]paletteuse={preset['paletteuse']}"
    )

    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "info"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(input_path)]
    if end > start and (total_duration <= 0 or (end - start) < total_duration - 0.05):
        cmd += ["-t", f"{end - start:.3f}"]

    cmd += [
        "-filter_complex",
        filter_complex,
        "-loop",
        str(loop_val),
        str(output_path),
    ]

    if progress_cb:
        progress_cb(10, "Gerando paleta otimizada e convertendo para GIF...")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )

    expected_out_duration = clip_duration / speed
    if mode == "boomerang":
        expected_out_duration *= 2.0

    stderr_lines: list[str] = []
    time_re = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")
    if proc.stderr is not None:
        for line in proc.stderr:
            stderr_lines.append(line)
            if progress_cb and expected_out_duration > 0:
                m = time_re.search(line)
                if m:
                    cur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                    pct = min(95, max(15, int((cur / expected_out_duration) * 90) + 5))
                    progress_cb(pct, f"Convertendo frames... {pct}%")

    proc.wait()
    if proc.returncode != 0 or not output_path.exists():
        err_tail = "".join(stderr_lines[-12:]).strip()
        raise RuntimeError(f"Falha ao converter vídeo para GIF: {err_tail or 'erro desconhecido'}")

    if progress_cb:
        progress_cb(100, "GIF criado com sucesso!")

    # Read resulting GIF dimensions with Pillow
    gif_w, gif_h, frames = 0, 0, 0
    try:
        from PIL import Image

        with Image.open(output_path) as im:
            gif_w, gif_h = im.size
            frames = getattr(im, "n_frames", 1)
    except Exception:
        pass

    size = output_path.stat().st_size
    return {
        "path": str(output_path),
        "filename": output_path.name,
        "media_type": "gif",
        "size_bytes": size,
        "size_human": format_bytes(size),
        "width": gif_w,
        "height": gif_h,
        "frames": frames,
        "fps": fps,
        "duration": round(expected_out_duration, 2),
    }
