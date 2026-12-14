import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from config import append_history, load_settings
from gif_converter import convert_video_to_gif
from media_utils import (
    AUDIO_EXTS,
    GIF_EXTS,
    IMAGE_EXTS,
    VIDEO_EXTS,
    classify_media_file,
    detect_site_label,
    format_bytes,
    get_ffmpeg_exe,
    guess_ext_from_content_type,
    sanitize_filename,
    unique_path,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.0.0 Safari/537.36"
)

JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


def _update_job(job_id: str, **kwargs: Any) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)
            JOBS[job_id]["updated_at"] = time.time()


def get_job(job_id: str) -> dict[str, Any] | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return dict(job) if job else None


def list_jobs() -> list[dict[str, Any]]:
    with JOBS_LOCK:
        items = list(JOBS.values())
    items.sort(key=lambda j: j.get("created_ts", 0), reverse=True)
    return items[:40]


def _file_record(path: Path) -> dict[str, Any]:
    size = path.stat().st_size if path.exists() else 0
    return {
        "path": str(path),
        "filename": path.name,
        "media_type": classify_media_file(path),
        "size_bytes": size,
        "size_human": format_bytes(size),
    }


def _target_dir_for(settings: dict[str, Any], site_label: str) -> Path:
    base = Path(settings["download_dir"])
    if settings.get("organize_by_site"):
        folder = sanitize_filename(site_label.replace("/", "-"), max_len=40)
        base = base / folder
    base.mkdir(parents=True, exist_ok=True)
    return base


def _download_direct_stream(
    url: str,
    target_dir: Path,
    *,
    stem_hint: str | None = None,
    job_id: str | None = None,
    headers: dict[str, str] | None = None,
) -> Path:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)

    with httpx.Client(follow_redirects=True, timeout=45.0, headers=req_headers) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            ct = resp.headers.get("content-type", "")
            ext = guess_ext_from_content_type(ct, str(resp.url))

            # Derive filename stem
            stem = stem_hint
            if not stem:
                cd = resp.headers.get("content-disposition", "")
                m_cd = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', cd)
                if m_cd:
                    stem = Path(m_cd.group(1)).stem
                else:
                    parsed = urlparse(str(resp.url))
                    stem = Path(parsed.path).stem or "midia"

            dest = unique_path(target_dir, stem, ext)
            total = int(resp.headers.get("content-length") or 0)
            downloaded = 0

            with open(dest, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    if job_id and total > 0:
                        pct = min(98, int((downloaded / total) * 100))
                        _update_job(
                            job_id,
                            progress=pct,
                            message=f"Baixando {dest.name} ({format_bytes(downloaded)} / {format_bytes(total)})",
                        )
            return dest


def _try_direct_media(url: str, target_dir: Path, job_id: str) -> list[Path] | None:
    parsed = urlparse(url)
    ext = Path(parsed.path).suffix.lower()
    known_media_exts = IMAGE_EXTS | GIF_EXTS | VIDEO_EXTS | AUDIO_EXTS

    # Fast check via HEAD
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=15.0,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            resp = client.head(url)
            ct = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            is_media_ct = ct.startswith(("image/", "video/", "audio/"))
            if is_media_ct or (ext in known_media_exts and not ct.startswith("text/html")):
                _update_job(job_id, status="downloading", progress=5, message="Baixando mídia direta...")
                saved = _download_direct_stream(url, target_dir, job_id=job_id)
                return [saved]
    except Exception:
        if ext in known_media_exts:
            try:
                _update_job(job_id, status="downloading", progress=5, message="Baixando arquivo direto...")
                saved = _download_direct_stream(url, target_dir, job_id=job_id)
                return [saved]
            except Exception:
                return None
    return None


def _try_twitter_fx(
    url: str,
    target_dir: Path,
    job_id: str,
    *,
    convert_gif: bool = True,
) -> tuple[list[Path], str] | None:
    """Use FxTwitter public JSON API to cleanly fetch all photos, videos, and GIFs from a tweet."""
    m = re.search(r"(?:twitter\.com|x\.com|fxtwitter\.com|vxtwitter\.com)/(?:[^/]+/)?status/(\d+)", url, re.I)
    if not m:
        return None
    tweet_id = m.group(1)
    api_url = f"https://api.fxtwitter.com/status/{tweet_id}"

    try:
        with httpx.Client(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(api_url)
            if resp.status_code != 200:
                return None
            payload = resp.json()
    except Exception:
        return None

    tweet = payload.get("tweet")
    if not isinstance(tweet, dict):
        return None

    media_obj = tweet.get("media") or {}
    media_items = media_obj.get("all") or []
    if not media_items:
        # Combine photos + videos if `all` isn't populated
        media_items = list(media_obj.get("photos") or []) + list(media_obj.get("videos") or [])
    if not media_items:
        return None

    author = (tweet.get("author") or {}).get("screen_name") or "twitter"
    raw_text = (tweet.get("text") or "").strip().splitlines()[0] if tweet.get("text") else ""
    title = f"@{author} - {raw_text[:60]}" if raw_text else f"@{author} ({tweet_id})"
    base_stem = sanitize_filename(f"{author}_{tweet_id}", max_len=70)

    saved_files: list[Path] = []
    total_items = len(media_items)

    for idx, item in enumerate(media_items, start=1):
        mtype = (item.get("type") or "").lower()
        media_url = item.get("url")
        if not media_url:
            continue

        # Upgrade Twitter photo URLs to original full resolution when possible
        if mtype == "photo" and "pbs.twimg.com" in media_url:
            if "name=" in media_url:
                media_url = re.sub(r"name=[a-zA-Z0-9_]+", "name=orig", media_url)
            elif "?" in media_url:
                media_url += "&name=orig"
            else:
                media_url += "?name=orig"

        suffix = f"_{idx}" if total_items > 1 else ""
        _update_job(
            job_id,
            status="downloading",
            progress=int(((idx - 1) / max(1, total_items)) * 85) + 5,
            message=f"Baixando mídia {idx}/{total_items} do Twitter/X...",
        )

        saved = _download_direct_stream(
            media_url,
            target_dir,
            stem_hint=f"{base_stem}{suffix}",
            job_id=job_id if total_items == 1 else None,
        )

        # Convert Twitter MP4 "GIF" into a real animated .gif if enabled
        if mtype == "gif" and convert_gif and saved.suffix.lower() in VIDEO_EXTS:
            _update_job(
                job_id,
                status="converting",
                progress=90,
                message="Convertendo GIF do Twitter para .gif real...",
            )
            try:
                gif_res = convert_video_to_gif(
                    saved,
                    target_dir,
                    output_stem=saved.stem,
                    fps=15,
                    width=640,
                    quality="high",
                )
                gif_path = Path(gif_res["path"])
                try:
                    saved.unlink(missing_ok=True)
                except Exception:
                    pass
                saved = gif_path
            except Exception:
                # Keep MP4 if GIF conversion fails
                pass

        saved_files.append(saved)

    if saved_files:
        return saved_files, title
    return None


def _try_tenor_giphy(url: str, target_dir: Path, job_id: str) -> tuple[list[Path], str] | None:
    low = url.lower()
    if "tenor.com" not in low and "giphy.com" not in low:
        return None
    try:
        with httpx.Client(follow_redirects=True, timeout=20.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return None
            html = resp.text
    except Exception:
        return None

    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True)[:80] if title_tag else "GIF"

    gif_url: str | None = None
    # Check og:image / twitter:image first
    for prop in ("og:image", "twitter:image"):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if tag and tag.get("content") and ".gif" in tag["content"].lower():
            gif_url = tag["content"]
            break

    # Fallback regex for media.tenor.com or media.giphy.com .gif
    if not gif_url:
        m = re.search(r"https://media\d*\.(?:tenor|giphy)\.com/[^\s\"'<>]+\.gif", html, re.I)
        if m:
            gif_url = m.group(0)

    if not gif_url:
        return None

    _update_job(job_id, status="downloading", progress=15, message="Baixando GIF direto...")
    saved = _download_direct_stream(
        gif_url,
        target_dir,
        stem_hint=sanitize_filename(title, max_len=60),
        job_id=job_id,
    )
    return [saved], title


def _try_ytdlp(
    url: str,
    target_dir: Path,
    job_id: str,
    *,
    quality: str = "best",
    cookies_browser: str = "none",
) -> tuple[list[Path], str]:
    import yt_dlp

    ffmpeg_exe = get_ffmpeg_exe()
    downloaded_paths: list[Path] = []
    before_files = {p.resolve() for p in target_dir.iterdir() if p.is_file()}

    def hook(d: dict[str, Any]) -> None:
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            speed = d.get("speed") or 0
            pct = int((done / total) * 90) if total > 0 else 25
            speed_str = f" • {format_bytes(int(speed))}/s" if speed else ""
            _update_job(
                job_id,
                status="downloading",
                progress=min(92, max(5, pct)),
                message=f"Baixando vídeo... {pct}%{speed_str}",
            )
        elif status == "finished":
            _update_job(job_id, status="downloading", progress=94, message="Finalizando e mesclando áudio/vídeo...")

    is_youtube_playlist = "youtube.com/playlist" in url.lower()

    if quality == "audio":
        fmt = "bestaudio/best"
        postprocessors = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]
    elif quality in ("1080", "720", "480"):
        h = int(quality)
        fmt = (
            f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
        )
        postprocessors = []
    else:
        fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
        postprocessors = []

    ydl_opts: dict[str, Any] = {
        "outtmpl": str(target_dir / "%(title).75B [%(id)s].%(ext)s"),
        "format": fmt,
        "ffmpeg_location": ffmpeg_exe,
        "merge_output_format": "mp4" if quality != "audio" else None,
        "noplaylist": not is_youtube_playlist,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "progress_hooks": [hook],
        "postprocessors": postprocessors,
        "http_headers": {"User-Agent": USER_AGENT},
    }

    if cookies_browser and cookies_browser != "none":
        ydl_opts["cookiesfrombrowser"] = (cookies_browser,)

    title = ""
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if isinstance(info, dict):
            title = info.get("title") or info.get("fulltitle") or ""
            entries = info.get("entries") or [info]
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                for req in entry.get("requested_downloads") or []:
                    fp = req.get("filepath")
                    if fp and Path(fp).exists():
                        downloaded_paths.append(Path(fp))
                fp2 = entry.get("_filename")
                if fp2 and Path(fp2).exists():
                    downloaded_paths.append(Path(fp2))

    # Deduplicate and also catch any newly created files in target_dir
    after_files = {p.resolve() for p in target_dir.iterdir() if p.is_file()}
    new_files = sorted(after_files - before_files, key=lambda p: p.stat().st_mtime)
    final_map: dict[Path, Path] = {}
    for p in downloaded_paths + new_files:
        if p.exists() and not p.name.endswith((".part", ".ytdl", ".temp")):
            final_map[p.resolve()] = p

    return list(final_map.values()), title


def _try_gallery_dl(
    url: str,
    target_dir: Path,
    job_id: str,
    *,
    cookies_browser: str = "none",
) -> list[Path]:
    """Run gallery-dl into an isolated staging dir and collect all downloaded images/media."""
    staging = target_dir / f".gdl_{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=True)

    _update_job(job_id, status="downloading", progress=25, message="Buscando fotos/galeria com gallery-dl...")

    saved: list[Path] = []
    try:
        if getattr(sys, "frozen", False):
            import gallery_dl.config as gdl_config
            import gallery_dl.job as gdl_job

            gdl_config.clear()
            gdl_config.set(("extractor",), "base-directory", str(staging))
            gdl_config.set(("extractor",), "directory", [])
            gdl_config.set(("downloader",), "mtime", False)
            if cookies_browser and cookies_browser != "none":
                gdl_config.set(("extractor",), "cookies-from-browser", (cookies_browser,))
            status = gdl_job.DownloadJob(url).run()
            for fp in sorted(staging.rglob("*")):
                if fp.is_file() and fp.stat().st_size > 0:
                    dest = unique_path(target_dir, fp.stem, fp.suffix or ".jpg")
                    shutil.move(str(fp), str(dest))
                    saved.append(dest)
            if not saved and status:
                raise RuntimeError("gallery-dl não encontrou mídias")
        else:
            cmd = [
                sys.executable,
                "-m",
                "gallery_dl",
                "--directory",
                str(staging),
                "--no-mtime",
            ]
            if cookies_browser and cookies_browser != "none":
                cmd += ["--cookies-from-browser", cookies_browser]
            cmd.append(url)

            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                creationflags=creationflags,
            )
            for fp in sorted(staging.rglob("*")):
                if fp.is_file() and fp.stat().st_size > 0:
                    dest = unique_path(target_dir, fp.stem, fp.suffix or ".jpg")
                    shutil.move(str(fp), str(dest))
                    saved.append(dest)
            if not saved and proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(err or "gallery-dl não encontrou mídias")
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    return saved


def _try_opengraph_fallback(url: str, target_dir: Path, job_id: str) -> tuple[list[Path], str] | None:
    """Fallback HTML scraper for OpenGraph og:video / og:image on photo pages & general websites."""
    _update_job(job_id, status="downloading", progress=55, message="Procurando imagem/vídeo na página...")
    try:
        with httpx.Client(follow_redirects=True, timeout=20.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return None
            html = resp.text
            final_url = str(resp.url)
    except Exception:
        return None

    soup = BeautifulSoup(html, "html.parser")
    title = ""
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        title = og_title["content"].strip()[:80]
    elif soup.title:
        title = soup.title.get_text(strip=True)[:80]

    candidates: list[str] = []
    for prop in ("og:video:secure_url", "og:video", "twitter:player:stream", "og:image:secure_url", "og:image", "twitter:image"):
        for tag in soup.find_all("meta", attrs={"property": prop}) + soup.find_all("meta", attrs={"name": prop}):
            val = tag.get("content")
            if val and val.strip():
                candidates.append(urljoin(final_url, val.strip()))

    for video_tag in soup.find_all("video"):
        if video_tag.get("src"):
            candidates.append(urljoin(final_url, video_tag["src"]))
        for src_tag in video_tag.find_all("source"):
            if src_tag.get("src"):
                candidates.append(urljoin(final_url, src_tag["src"]))

    seen: set[str] = set()
    for cand in candidates:
        if cand in seen or cand.startswith("data:"):
            continue
        seen.add(cand)
        try:
            saved = _download_direct_stream(
                cand,
                target_dir,
                stem_hint=sanitize_filename(title or "midia", max_len=65),
                job_id=job_id,
                headers={"Referer": final_url},
            )
            if saved.exists() and saved.stat().st_size > 1024:
                return [saved], title
            saved.unlink(missing_ok=True)
        except Exception:
            continue
    return None


def _run_download_job(job_id: str, url: str, options: dict[str, Any]) -> None:
    settings = load_settings()
    quality = options.get("quality") or settings.get("default_quality", "best")
    save_as_gif = bool(options.get("save_as_gif", False))
    convert_twitter_gif = bool(
        options.get("convert_twitter_gif", settings.get("convert_twitter_gif", True))
    )
    cookies_browser = options.get("cookies_browser") or settings.get("cookies_browser", "none")

    site_label = detect_site_label(url)
    target_dir = _target_dir_for(settings, site_label)
    if options.get("download_dir"):
        target_dir = Path(options["download_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)

    _update_job(job_id, status="downloading", progress=3, message=f"Analisando link ({site_label})...")

    saved_files: list[Path] = []
    title = ""
    errors: list[str] = []

    try:
        # 1. Direct media link check
        direct = _try_direct_media(url, target_dir, job_id)
        if direct:
            saved_files = direct
            title = direct[0].stem

        # 2. Twitter/X smart handler (photos + multi-photo + videos + real GIFs)
        if not saved_files and quality != "audio" and site_label == "Twitter / X":
            fx = _try_twitter_fx(url, target_dir, job_id, convert_gif=convert_twitter_gif or save_as_gif)
            if fx:
                saved_files, title = fx

        # 3. Tenor / Giphy direct .gif extraction
        if not saved_files and quality != "audio" and site_label in ("Tenor", "Giphy"):
            tg = _try_tenor_giphy(url, target_dir, job_id)
            if tg:
                saved_files, title = tg

        # 4. yt-dlp for videos, reels, shorts, audio
        if not saved_files:
            try:
                files, ytdlp_title = _try_ytdlp(
                    url,
                    target_dir,
                    job_id,
                    quality=quality,
                    cookies_browser=cookies_browser,
                )
                if files:
                    saved_files = files
                    title = ytdlp_title or files[0].stem
            except Exception as exc:
                errors.append(f"yt-dlp: {exc}")

        # 5. gallery-dl for photos, carousels, galleries (Instagram, Reddit, Pinterest, Twitter, Facebook, etc.)
        if not saved_files and quality != "audio":
            try:
                gdl_files = _try_gallery_dl(
                    url,
                    target_dir,
                    job_id,
                    cookies_browser=cookies_browser,
                )
                if gdl_files:
                    saved_files = gdl_files
                    title = gdl_files[0].stem
            except Exception as exc:
                errors.append(f"gallery-dl: {exc}")

        # 6. OpenGraph HTML media fallback (great for public Facebook photos & generic sites)
        if not saved_files and quality != "audio":
            og = _try_opengraph_fallback(url, target_dir, job_id)
            if og:
                saved_files, title = og

        if not saved_files:
            hint = ""
            if cookies_browser == "none" and site_label in ("Facebook", "Instagram", "Twitter / X"):
                hint = " Dica: se o post for privado ou exigir login, selecione seu navegador em 'Cookies' nas Configurações."
            detail = errors[0] if errors else "Nenhuma mídia compatível encontrada nesse link."
            raise RuntimeError(f"Não foi possível baixar mídia deste link.{hint} ({detail[:180]})")

        # Optional: auto-convert downloaded video(s) to GIF when user toggled "Baixar já como GIF"
        if save_as_gif and quality != "audio":
            final_files: list[Path] = []
            for fp in saved_files:
                if fp.suffix.lower() in VIDEO_EXTS:
                    _update_job(
                        job_id,
                        status="converting",
                        progress=95,
                        message=f"Convertendo {fp.name} para GIF...",
                    )
                    res = convert_video_to_gif(
                        fp,
                        target_dir,
                        output_stem=fp.stem,
                        fps=15,
                        width=480,
                        quality="high",
                    )
                    final_files.append(Path(res["path"]))
                else:
                    final_files.append(fp)
            saved_files = final_files

        file_records = [_file_record(p) for p in saved_files]
        display_title = title or (file_records[0]["filename"] if file_records else url)

        _update_job(
            job_id,
            status="done",
            progress=100,
            title=display_title,
            message=f"{len(file_records)} arquivo(s) salvo(s) em {target_dir}",
            files=file_records,
            output_dir=str(target_dir),
        )

        append_history(
            {
                "id": job_id,
                "kind": "download",
                "url": url,
                "site": site_label,
                "title": display_title,
                "files": file_records,
                "output_dir": str(target_dir),
                "created_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
            }
        )

    except Exception as exc:
        _update_job(
            job_id,
            status="error",
            progress=0,
            message=str(exc),
            error=str(exc),
        )


def start_download(url: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("Informe um link válido.")
    if not re.match(r"^https?://", clean_url, re.I):
        clean_url = "https://" + clean_url

    job_id = uuid.uuid4().hex[:10]
    site_label = detect_site_label(clean_url)
    job = {
        "id": job_id,
        "url": clean_url,
        "site": site_label,
        "title": clean_url,
        "status": "queued",
        "progress": 0,
        "message": "Na fila...",
        "files": [],
        "output_dir": "",
        "error": None,
        "created_ts": time.time(),
        "updated_at": time.time(),
    }
    with JOBS_LOCK:
        JOBS[job_id] = job

    t = threading.Thread(
        target=_run_download_job,
        args=(job_id, clean_url, options or {}),
        daemon=True,
    )
    t.start()
    return dict(job)
