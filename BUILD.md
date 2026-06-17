# Building & shipping SyncSound

SyncSound ships as a single standalone **`SyncSound.exe`** — no Python or
dependencies required on the end user's machine.

## Build

```powershell
pip install -r syncSound/requirements.txt   # runtime deps (one time)
pip install pyinstaller                      # build tool (one time)
python build.py
```

The result is **`dist/SyncSound.exe`** (~32 MB).

`build.py` runs PyInstaller in `--onefile --windowed` mode, embeds a generated
speaker icon, and bundles `soundcard` (its cffi backend) plus the `pystray`
Windows tray backend.

## Where runtime data goes

When run as the packaged exe, SyncSound stores its state in a per-user folder
(the exe's own folder is read-only when frozen):

```
%APPDATA%\SyncSound\
├── groups.json      # your saved groups (survive restarts)
└── syncSound.log    # log file — check here if something misbehaves
```

When run from source (`python syncSound/main.py`), these live next to the code,
as before.

## Distributing it

Just upload `SyncSound.exe` somewhere people can download it (e.g. a GitHub
Release). Recipients double-click it; it starts minimized to the system tray.

### Things to tell your users

- **Windows 10/11, 64-bit only.** SyncSound uses WASAPI loopback capture.
- **First launch shows a SmartScreen warning** ("Windows protected your PC")
  because the exe is unsigned. They click **More info → Run anyway**. Removing
  this permanently requires a paid code-signing certificate.
- Some antivirus tools occasionally flag PyInstaller one-file exes; this is a
  known false-positive pattern.
- First start is ~1–2 s slower than later ones (the exe unpacks to a temp dir).
- Pick the **default speaker as the source** and add the *other* device(s) to a
  group — never the default device itself, or you get audio feedback.

## Not included (can be added later)

Installer with Start-Menu shortcut (Inno Setup), auto-start on login, and code
signing.
