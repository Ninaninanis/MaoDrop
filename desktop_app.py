import ctypes
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = APP_DIR

DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = DATA_DIR / "app.log"


def _ensure_std_streams() -> None:
    """pythonw.exe sets sys.stdout and sys.stderr to None; redirect them to app.log."""
    if sys.stdout is None or sys.stderr is None:
        log_stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_stream
        if sys.stderr is None:
            sys.stderr = log_stream


_ensure_std_streams()

import uvicorn  # noqa: E402

from config import load_settings  # noqa: E402
from launcher import find_free_port, open_app_window  # noqa: E402
from server import app  # noqa: E402

WINDOW_TITLE = "MaoDrop 🌿"


def get_theme_icon_path() -> Path:
    theme = load_settings().get("theme", "maomao")
    ico_map = {
        "maomao": "maomao_icon.ico",
        "ina": "ina_icon.ico",
        "yuno": "yuno_icon.ico",
        "nangong": "nangong_icon.ico",
    }
    p = BUNDLE_DIR / "assets" / ico_map.get(theme, "maomao_icon.ico")
    if p.exists():
        return p
    return BUNDLE_DIR / "assets" / "app_icon.ico"


ICON_PATH = get_theme_icon_path()


def set_windows_app_id() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MaoDrop.Desktop.App.1")
        except Exception:
            pass


def wait_for_server(host: str, port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def apply_win32_icon() -> None:
    """Thread-safe Win32 WM_SETICON so the active character icon appears on title bar and taskbar."""
    ico = get_theme_icon_path()
    if os.name != "nt" or not ico.exists():
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            hicon_big = user32.LoadImageW(0, str(ico), 1, 48, 48, 0x10)
            hicon_small = user32.LoadImageW(0, str(ico), 1, 16, 16, 0x10)
            if hicon_big:
                user32.SendMessageW(hwnd, 0x0080, 1, hicon_big)
            if hicon_small:
                user32.SendMessageW(hwnd, 0x0080, 0, hicon_small)
    except Exception:
        pass


def get_webview_cache_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cache_dir = Path(local_app) / "MaoDrop" / "webview_cache"
    else:
        cache_dir = DATA_DIR / "webview_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def main() -> None:
    set_windows_app_id()

    host = "127.0.0.1"
    port = find_free_port(8765)
    url = f"http://{host}:{port}"

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)

    def run_server() -> None:
        try:
            server.run()
        except Exception:
            traceback.print_exc()

    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

    if not wait_for_server(host, port):
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"O servidor local do MaoDrop não conseguiu iniciar.\nVeja detalhes em:\n{LOG_FILE}",
                WINDOW_TITLE,
                0x10,
            )
        except Exception:
            pass
        return

    try:
        import webview

        theme = load_settings().get("theme", "maomao")
        bg_map = {
            "maomao": "#F2F8F4",
            "ina": "#F5F1FF",
            "yuno": "#FFF2F7",
            "nangong": "#13121B",
        }
        window = webview.create_window(
            title=WINDOW_TITLE,
            url=url,
            width=1040,
            height=750,
            min_size=(780, 580),
            resizable=True,
            text_select=True,
            background_color=bg_map.get(theme, "#F2F8F4"),
        )

        window.events.shown += apply_win32_icon

        ico = get_theme_icon_path()
        webview.start(
            gui="edgechromium",
            icon=str(ico) if ico.exists() else None,
            private_mode=False,
            storage_path=str(get_webview_cache_dir()),
        )
    except Exception:
        traceback.print_exc()
        open_app_window(url)
        try:
            while server_thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True


if __name__ == "__main__":
    main()
