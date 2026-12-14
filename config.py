import json
import sys
from pathlib import Path
from typing import Any

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = APP_DIR

DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.json"
TEMP_UPLOADS_DIR = DATA_DIR / "temp_uploads"
TEMP_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def default_download_dir() -> Path:
    downloads = Path.home() / "Downloads"
    if downloads.exists():
        target = downloads / "MaoDrop"
        try:
            target.mkdir(parents=True, exist_ok=True)
            return target
        except OSError:
            pass
    fallback = APP_DIR / "downloads"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


DEFAULT_SETTINGS: dict[str, Any] = {
    "download_dir": str(default_download_dir()),
    "default_quality": "best",  # best, 1080, 720, 480, audio
    "convert_twitter_gif": True,
    "cookies_browser": "none",  # none, edge, chrome, firefox, brave, opera
    "organize_by_site": False,
    "theme": "maomao",  # maomao (green - main), ina (purple), yuno (pink), nangong (mint)
    "nickname": "",
}


def load_settings() -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                settings.update(saved)
        except Exception:
            pass
    # Ensure download directory exists
    dl_dir = Path(settings["download_dir"])
    try:
        dl_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        fallback = default_download_dir()
        settings["download_dir"] = str(fallback)
    return settings


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    settings = load_settings()
    for key in DEFAULT_SETTINGS:
        if key in updates and updates[key] is not None:
            settings[key] = updates[key]
    dl_dir = Path(settings["download_dir"])
    dl_dir.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return settings


def load_history() -> list[dict[str, Any]]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def save_history(items: list[dict[str, Any]]) -> None:
    HISTORY_FILE.write_text(
        json.dumps(items[:200], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def append_history(entry: dict[str, Any]) -> None:
    items = load_history()
    items.insert(0, entry)
    save_history(items)
