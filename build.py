"""Build a standalone single-file SyncSound.exe with PyInstaller.

Usage:
    pip install pyinstaller
    python build.py

Output: dist/SyncSound.exe  (Windows 10/11, 64-bit)
Runtime data (groups.json, syncSound.log) lives in %APPDATA%\\SyncSound.
"""
from __future__ import annotations

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "syncSound")
ENTRY = os.path.join(SRC, "main.py")
ICON = os.path.join(SRC, "assets", "icon.ico")


def main() -> int:
    # 1. Make sure the exe icon exists (generated programmatically by Pillow).
    sys.path.insert(0, SRC)
    from assets.icon import ensure_icon_file
    ensure_icon_file(ICON)

    # 2. Confirm PyInstaller is available.
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is not installed. Run: pip install pyinstaller")
        return 1

    # 3. Build.
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",                 # no console window for a tray app
        "--name", "SyncSound",
        "--icon", ICON,
        "--collect-all", "soundcard",  # bundle soundcard's cffi backend + data
        "--collect-all", "pycaw",      # Core Audio bindings (endpoint volume)
        "--collect-all", "comtypes",   # COM support pycaw depends on
        "--hidden-import", "pystray._win32",
        "--paths", SRC,                # resolve sibling modules (audio, devices, ...)
        ENTRY,
    ]
    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=HERE)
    if result.returncode != 0:
        return result.returncode

    exe = os.path.join(HERE, "dist", "SyncSound.exe")
    print("\nBuild complete:", exe if os.path.exists(exe) else "(exe not found!)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
