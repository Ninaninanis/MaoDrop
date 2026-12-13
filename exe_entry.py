"""Tiny windowless native Windows launcher compiled into BunnyDrop.exe."""
import ctypes
import os
import subprocess
import sys
from pathlib import Path


def show_error(msg: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, "MaoDrop", 0x10)
    except Exception:
        pass


def main() -> None:
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path(__file__).resolve().parent

    pythonw = base_dir / ".venv" / "Scripts" / "pythonw.exe"
    python_fallback = base_dir / ".venv" / "Scripts" / "python.exe"
    script = base_dir / "desktop_app.py"

    if not script.exists():
        show_error(f"Arquivo desktop_app.py não encontrado em:\n{base_dir}")
        return

    exe = pythonw if pythonw.exists() else python_fallback
    if not exe.exists():
        show_error(
            "Ambiente Python (.venv) não encontrado na pasta do BunnyDrop.\n"
            f"Pasta verificada: {base_dir}"
        )
        return

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.Popen(
        [str(exe), str(script)],
        cwd=str(base_dir),
        creationflags=creationflags,
    )


if __name__ == "__main__":
    main()
