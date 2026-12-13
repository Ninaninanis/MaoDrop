import mimetypes
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".avif", ".tiff", ".heic"}
GIF_EXTS = {".gif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v", ".flv", ".wmv", ".ts", ".3gp"}
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".opus", ".aac"}


def get_ffmpeg_exe() -> str:
    """Return path to bundled ffmpeg (via imageio-ffmpeg) or system ffmpeg."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    raise RuntimeError(
        "FFmpeg não encontrado. Instale imageio-ffmpeg no ambiente Python."
    )


def sanitize_filename(name: str, max_len: int = 110) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    if not name:
        name = "midia"
    if len(name) > max_len:
        name = name[:max_len].rstrip(" ._-")
    return name or "midia"


def unique_path(directory: Path, stem: str, ext: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    clean_stem = sanitize_filename(stem)
    if not ext.startswith("."):
        ext = f".{ext}"
    ext = ext.lower()
    candidate = directory / f"{clean_stem}{ext}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{clean_stem}_{counter}{ext}"
        counter += 1
    return candidate


def classify_media_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in GIF_EXTS:
        return "gif"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    return "file"


def format_bytes(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{num_bytes} B"


def guess_ext_from_content_type(content_type: str | None, url: str = "") -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/avif": ".avif",
        "image/bmp": ".bmp",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
        "video/x-matroska": ".mkv",
        "video/x-msvideo": ".avi",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/ogg": ".ogg",
    }
    if ct in mapping:
        return mapping[ct]
    if ct:
        guessed = mimetypes.guess_extension(ct)
        if guessed:
            return ".jpg" if guessed == ".jpe" else guessed
    clean_url = url.split("?")[0].split("#")[0]
    ext = Path(clean_url).suffix.lower()
    if ext and len(ext) <= 5:
        return ext
    return ".bin"


def probe_video_info(file_path: Path) -> dict[str, Any]:
    """Inspect video duration, resolution, and fps using ffmpeg -i (no ffprobe needed)."""
    ffmpeg = get_ffmpeg_exe()
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(file_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    output = proc.stderr or ""
    duration = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
    if m_dur:
        h, m, s = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
        duration = round(h * 3600 + m * 60 + s, 2)

    width, height = 0, 0
    m_res = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b", output)
    if m_res:
        width, height = int(m_res.group(1)), int(m_res.group(2))

    fps = 30.0
    m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", output)
    if m_fps:
        try:
            fps = round(float(m_fps.group(1)), 2)
        except ValueError:
            pass

    size = file_path.stat().st_size if file_path.exists() else 0
    return {
        "path": str(file_path),
        "filename": file_path.name,
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "size_bytes": size,
        "size_human": format_bytes(size),
        "media_type": classify_media_file(file_path),
    }


def detect_site_label(url: str) -> str:
    low = url.lower()
    checks = [
        (("x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com", "t.co"), "Twitter / X"),
        (("facebook.com", "fb.watch", "fb.com"), "Facebook"),
        (("instagram.com", "instagr.am"), "Instagram"),
        (("youtube.com", "youtu.be"), "YouTube"),
        (("tiktok.com",), "TikTok"),
        (("reddit.com", "redd.it"), "Reddit"),
        (("pinterest.com", "pin.it"), "Pinterest"),
        (("tenor.com",), "Tenor"),
        (("giphy.com",), "Giphy"),
        (("imgur.com",), "Imgur"),
        (("bsky.app",), "Bluesky"),
        (("threads.net", "threads.com"), "Threads"),
        (("twitch.tv",), "Twitch"),
        (("vimeo.com",), "Vimeo"),
        (("tumblr.com",), "Tumblr"),
    ]
    for domains, label in checks:
        if any(d in low for d in domains):
            return label
    return "Link Direto / Web"
