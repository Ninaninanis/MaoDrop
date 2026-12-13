import http.server
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from config import HISTORY_FILE, SETTINGS_FILE, load_history, load_settings, save_history, save_settings
from gif_converter import convert_video_to_gif
from media_utils import get_ffmpeg_exe, probe_video_info
from server import app


def create_sample_mp4(dest: Path) -> Path:
    ffmpeg = get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=2:size=320x240:rate=15",
        "-pix_fmt",
        "yuv420p",
        str(dest),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dest


def create_sample_png(dest: Path) -> Path:
    img = Image.new("RGB", (200, 120), color=(99, 102, 241))
    img.save(dest, format="PNG")
    return dest


def run_all_tests() -> None:
    had_settings = SETTINGS_FILE.exists()
    had_history = HISTORY_FILE.exists()
    original_settings = load_settings() if had_settings else None
    original_history = load_history() if had_history else None
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        dl_dir = tmp_dir / "downloads"
        dl_dir.mkdir()
        save_settings({"download_dir": str(dl_dir)})

        try:
            client = TestClient(app)

            # 1. Health & UI check
            r = client.get("/api/health")
            assert r.status_code == 200, r.text
            data = r.json()
            assert data["ok"] is True and data["ffmpeg"] is True, data
            print("[OK] /api/health e FFmpeg embutido funcionando")

            r_home = client.get("/")
            assert r_home.status_code == 200 and "MaoDrop" in r_home.text
            for asset in (
                "maomao_1.png",
                "maomao_2.png",
                "maomao_3.png",
                "maomao_4.png",
                "ina_angel.png",
                "ina_sleepy.png",
                "ina_glasses.png",
                "yuno.png",
                "nangong.png",
            ):
                ra = client.get(f"/static/chars/{asset}")
                assert ra.status_code == 200 and len(ra.content) > 5000, asset
            for th in ("maomao", "ina", "yuno", "nangong"):
                r_set = client.post("/api/settings", json={"theme": th, "nickname": "Teste"})
                assert r_set.status_code == 200 and r_set.json()["theme"] == th
            print("[OK] MaoDrop HTML, todas as 9 artes (Maomao, Ina, Yuno, Nangong) e 4 temas funcionando")

            # 2. Create sample video + inspect + convert to GIF via API (normal & boomerang)
            sample_mp4 = create_sample_mp4(tmp_dir / "teste_video.mp4")
            info = probe_video_info(sample_mp4)
            assert info["width"] == 320 and info["height"] == 240 and info["duration"] >= 1.5, info
            print(f"[OK] Probe de vídeo: {info['width']}x{info['height']}, {info['duration']}s")

            with open(sample_mp4, "rb") as f:
                r_up = client.post(
                    "/api/gif/upload",
                    files={"file": ("teste_video.mp4", f, "video/mp4")},
                )
            assert r_up.status_code == 200, r_up.text
            uploaded_path = r_up.json()["path"]

            r_conv = client.post(
                "/api/gif/convert",
                json={
                    "source_path": uploaded_path,
                    "start_time": 0.2,
                    "end_time": 1.6,
                    "fps": 12,
                    "width": 240,
                    "quality": "high",
                    "speed": 1.25,
                    "loop": 0,
                    "playback_mode": "boomerang",
                    "output_name": "meu_gif_teste",
                },
            )
            assert r_conv.status_code == 200, r_conv.text
            gif_job_id = r_conv.json()["id"]

            gif_job = None
            for _ in range(40):
                rj = client.get(f"/api/gif/jobs/{gif_job_id}")
                gif_job = rj.json()
                if gif_job["status"] in ("done", "error"):
                    break
                time.sleep(0.25)

            assert gif_job and gif_job["status"] == "done", gif_job
            gif_file = Path(gif_job["result"]["path"])
            assert gif_file.exists() and gif_file.suffix == ".gif" and gif_file.stat().st_size > 1000
            with Image.open(gif_file) as im:
                assert im.format == "GIF" and getattr(im, "n_frames", 1) > 5
            print(
                f"[OK] Conversor Vídeo -> GIF (boomerang): {gif_file.name} "
                f"({gif_job['result']['width']}x{gif_job['result']['height']}, "
                f"{gif_job['result']['frames']} frames, {gif_job['result']['size_human']})"
            )

            # 3. Direct media download test against local HTTP server (image + video)
            serve_dir = tmp_dir / "serve"
            serve_dir.mkdir()
            create_sample_png(serve_dir / "foto_teste.png")
            create_sample_mp4(serve_dir / "clip_teste.mp4")

            class QuietHandler(http.server.SimpleHTTPRequestHandler):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, directory=str(serve_dir), **kwargs)

                def log_message(self, format, *args):
                    pass

            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()

            try:
                # Download direct PNG photo
                r_dl = client.post(
                    "/api/downloads",
                    json={"urls": [f"http://127.0.0.1:{port}/foto_teste.png"]},
                )
                assert r_dl.status_code == 200, r_dl.text
                job_id = r_dl.json()["jobs"][0]["id"]

                dl_job = None
                for _ in range(40):
                    dl_job = client.get(f"/api/jobs/{job_id}").json()
                    if dl_job["status"] in ("done", "error"):
                        break
                    time.sleep(0.2)

                assert dl_job and dl_job["status"] == "done", dl_job
                saved_png = Path(dl_job["files"][0]["path"])
                assert saved_png.exists() and saved_png.suffix == ".png"
                print(f"[OK] Download direto de foto: {saved_png.name} ({dl_job['files'][0]['size_human']})")

                # Download video AND auto-convert to GIF
                r_dl2 = client.post(
                    "/api/downloads",
                    json={
                        "urls": [f"http://127.0.0.1:{port}/clip_teste.mp4"],
                        "save_as_gif": True,
                    },
                )
                assert r_dl2.status_code == 200, r_dl2.text
                job_id2 = r_dl2.json()["jobs"][0]["id"]

                dl_job2 = None
                for _ in range(60):
                    dl_job2 = client.get(f"/api/jobs/{job_id2}").json()
                    if dl_job2["status"] in ("done", "error"):
                        break
                    time.sleep(0.25)

                assert dl_job2 and dl_job2["status"] == "done", dl_job2
                saved_gif = Path(dl_job2["files"][0]["path"])
                assert saved_gif.exists() and saved_gif.suffix == ".gif"
                print(f"[OK] Download de vídeo já convertendo para GIF: {saved_gif.name}")

                # Verify /api/media serves downloaded file and blocks unauthorized paths
                r_media = client.get("/api/media", params={"path": str(saved_png)})
                assert r_media.status_code == 200
                r_blocked = client.get("/api/media", params={"path": str(Path(__file__).resolve())})
                assert r_blocked.status_code == 403
                print("[OK] Endpoint /api/media valida permissões de caminho corretamente")
            finally:
                httpd.shutdown()

            print("\nTODOS OS TESTES PASSARAM COM SUCESSO!")
        finally:
            if had_settings and original_settings is not None:
                save_settings(original_settings)
            else:
                SETTINGS_FILE.unlink(missing_ok=True)
            if had_history and original_history is not None:
                save_history(original_history)
            else:
                HISTORY_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    run_all_tests()
