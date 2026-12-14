import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import (
    APP_DIR,
    BUNDLE_DIR,
    TEMP_UPLOADS_DIR,
    append_history,
    load_history,
    load_settings,
    save_history,
    save_settings,
)
from downloader import JOBS, get_job, list_jobs, start_download
from gif_converter import convert_video_to_gif
from media_utils import get_ffmpeg_exe, probe_video_info, sanitize_filename

STATIC_DIR = BUNDLE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="MaoDrop", version="2.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

GIF_JOBS_LOCK = threading.Lock()
GIF_JOBS: dict[str, dict[str, Any]] = {}


class DownloadRequest(BaseModel):
    urls: list[str]
    quality: str | None = None
    save_as_gif: bool = False
    convert_twitter_gif: bool | None = None
    cookies_browser: str | None = None


class SettingsUpdate(BaseModel):
    download_dir: str | None = None
    default_quality: str | None = None
    convert_twitter_gif: bool | None = None
    cookies_browser: str | None = None
    organize_by_site: bool | None = None
    theme: str | None = None
    nickname: str | None = None


class OpenFolderRequest(BaseModel):
    path: str


class InspectVideoRequest(BaseModel):
    path: str


class GifConvertRequest(BaseModel):
    source_path: str
    start_time: float = 0.0
    end_time: float | None = None
    fps: int = 15
    width: int = 480
    quality: str = "high"
    speed: float = 1.0
    loop: int = 0
    playback_mode: str = "normal"
    output_name: str | None = None


def _is_path_allowed(target: Path) -> bool:
    try:
        resolved = target.resolve()
    except Exception:
        return False

    settings = load_settings()
    allowed_roots = [
        Path(settings["download_dir"]).resolve(),
        TEMP_UPLOADS_DIR.resolve(),
    ]
    for root in allowed_roots:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            pass

    # Check known files in jobs / gif jobs / history
    for job in list_jobs():
        for f in job.get("files") or []:
            try:
                if Path(f["path"]).resolve() == resolved:
                    return True
            except Exception:
                pass
    with GIF_JOBS_LOCK:
        for gj in GIF_JOBS.values():
            for key in ("source_path",):
                if gj.get(key):
                    try:
                        if Path(gj[key]).resolve() == resolved:
                            return True
                    except Exception:
                        pass
            res = gj.get("result") or {}
            if res.get("path"):
                try:
                    if Path(res["path"]).resolve() == resolved:
                        return True
                except Exception:
                    pass
    for item in load_history():
        for f in item.get("files") or []:
            try:
                if Path(f["path"]).resolve() == resolved:
                    return True
            except Exception:
                pass
    return False


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    ffmpeg_ok = False
    try:
        ffmpeg_ok = bool(get_ffmpeg_exe())
    except Exception:
        pass
    settings = load_settings()
    return {
        "ok": True,
        "ffmpeg": ffmpeg_ok,
        "download_dir": settings["download_dir"],
    }


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    return load_settings()


def _sync_live_window_icon(theme: str) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ico_map = {
            "maomao": "maomao_icon.ico",
            "ina": "ina_icon.ico",
            "yuno": "yuno_icon.ico",
            "nangong": "nangong_icon.ico",
        }
        ico_path = BUNDLE_DIR / "assets" / ico_map.get(theme, "maomao_icon.ico")
        if not ico_path.exists():
            return
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, "MaoDrop 🌿")
        if hwnd:
            hbig = user32.LoadImageW(0, str(ico_path), 1, 48, 48, 0x10)
            hsmall = user32.LoadImageW(0, str(ico_path), 1, 16, 16, 0x10)
            if hbig:
                user32.SendMessageW(hwnd, 0x0080, 1, hbig)
            if hsmall:
                user32.SendMessageW(hwnd, 0x0080, 0, hsmall)
    except Exception:
        pass


@app.post("/api/settings")
def api_update_settings(payload: SettingsUpdate) -> dict[str, Any]:
    updated = save_settings(payload.model_dump(exclude_none=True))
    if payload.theme:
        _sync_live_window_icon(updated.get("theme", "maomao"))
    return updated


@app.post("/api/pick-folder")
def api_pick_folder() -> dict[str, Any]:
    settings = load_settings()
    initial = settings["download_dir"].replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.Form; $f.TopMost = $true; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = 'Escolha a pasta de downloads'; "
        f"$d.SelectedPath = '{initial}'; "
        "if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }; "
        "$f.Dispose()"
    )
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    chosen = (proc.stdout or "").strip()
    if chosen and Path(chosen).exists():
        updated = save_settings({"download_dir": chosen})
        return {"selected": True, "download_dir": updated["download_dir"]}
    return {"selected": False, "download_dir": settings["download_dir"]}


@app.post("/api/open-folder")
def api_open_folder(payload: OpenFolderRequest) -> dict[str, Any]:
    target = Path(payload.path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Arquivo ou pasta não encontrado.")
    if os.name == "nt":
        if target.is_file():
            subprocess.Popen(["explorer", f"/select,{str(target)}"])
        else:
            os.startfile(str(target))
    return {"ok": True}


@app.post("/api/downloads")
def api_start_downloads(payload: DownloadRequest) -> dict[str, Any]:
    raw_urls = [u.strip() for u in payload.urls if u and u.strip()]
    if not raw_urls:
        raise HTTPException(status_code=400, detail="Cole pelo menos um link válido.")

    started = []
    opts = {
        "quality": payload.quality,
        "save_as_gif": payload.save_as_gif,
        "convert_twitter_gif": payload.convert_twitter_gif,
        "cookies_browser": payload.cookies_browser,
    }
    for u in raw_urls[:20]:
        job = start_download(u, opts)
        started.append(job)
    return {"jobs": started}


@app.get("/api/jobs")
def api_list_jobs() -> dict[str, Any]:
    return {"jobs": list_jobs()}


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Download não encontrado.")
    return job


@app.get("/api/history")
def api_get_history() -> dict[str, Any]:
    return {"items": load_history()}


@app.delete("/api/history")
def api_clear_history() -> dict[str, Any]:
    save_history([])
    return {"ok": True}


@app.get("/api/media")
def api_serve_media(path: str = Query(..., description="Caminho do arquivo local")) -> FileResponse:
    target = Path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    if not _is_path_allowed(target):
        raise HTTPException(status_code=403, detail="Acesso não permitido a este caminho.")
    return FileResponse(target)


@app.post("/api/gif/upload")
async def api_gif_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    orig_name = file.filename or "video.mp4"
    ext = Path(orig_name).suffix.lower() or ".mp4"
    stem = sanitize_filename(Path(orig_name).stem, max_len=60)
    dest = TEMP_UPLOADS_DIR / f"{stem}_{uuid.uuid4().hex[:6]}{ext}"

    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)

    info = probe_video_info(dest)
    return info


@app.post("/api/gif/inspect")
def api_gif_inspect(payload: InspectVideoRequest) -> dict[str, Any]:
    target = Path(payload.path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
    if not _is_path_allowed(target):
        raise HTTPException(status_code=403, detail="Acesso não permitido.")
    return probe_video_info(target)


def _run_gif_job(job_id: str, req: GifConvertRequest) -> None:
    def update(**kwargs: Any) -> None:
        with GIF_JOBS_LOCK:
            if job_id in GIF_JOBS:
                GIF_JOBS[job_id].update(kwargs)

    try:
        settings = load_settings()
        output_dir = Path(settings["download_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)

        result = convert_video_to_gif(
            Path(req.source_path),
            output_dir,
            output_stem=req.output_name.strip() if req.output_name and req.output_name.strip() else None,
            start_time=req.start_time,
            end_time=req.end_time,
            fps=req.fps,
            width=req.width,
            quality=req.quality,
            speed=req.speed,
            loop=req.loop,
            playback_mode=req.playback_mode,
            progress_cb=lambda pct, msg: update(status="converting", progress=pct, message=msg),
        )

        update(
            status="done",
            progress=100,
            message="GIF pronto!",
            result=result,
            output_dir=str(output_dir),
        )

        append_history(
            {
                "id": job_id,
                "kind": "gif",
                "url": "",
                "site": "Conversor GIF",
                "title": result["filename"],
                "files": [
                    {
                        "path": result["path"],
                        "filename": result["filename"],
                        "media_type": "gif",
                        "size_bytes": result["size_bytes"],
                        "size_human": result["size_human"],
                    }
                ],
                "output_dir": str(output_dir),
                "created_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
            }
        )
    except Exception as exc:
        update(status="error", progress=0, message=str(exc), error=str(exc))


@app.post("/api/gif/convert")
def api_gif_convert(req: GifConvertRequest) -> dict[str, Any]:
    src = Path(req.source_path)
    if not src.exists() or not src.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de vídeo não encontrado.")
    if not _is_path_allowed(src):
        raise HTTPException(status_code=403, detail="Acesso não permitido a este vídeo.")

    job_id = f"gif_{uuid.uuid4().hex[:8]}"
    job = {
        "id": job_id,
        "source_path": str(src),
        "status": "queued",
        "progress": 0,
        "message": "Preparando conversão...",
        "result": None,
        "error": None,
        "created_ts": time.time(),
    }
    with GIF_JOBS_LOCK:
        GIF_JOBS[job_id] = job

    t = threading.Thread(target=_run_gif_job, args=(job_id, req), daemon=True)
    t.start()
    return dict(job)


@app.get("/api/gif/jobs/{job_id}")
def api_gif_job_status(job_id: str) -> dict[str, Any]:
    with GIF_JOBS_LOCK:
        job = GIF_JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Conversão não encontrada.")
        return dict(job)
