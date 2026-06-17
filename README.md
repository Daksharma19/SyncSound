# 🔊 SyncSound

**Play your PC's audio on multiple output devices at once.**

SyncSound is a lightweight Windows system-tray app that captures whatever your
computer is playing (Chrome, music, movies — anything) and mirrors it in real
time to several output devices simultaneously. Speakers *and* headphones *and* an
HDMI display, all in sync.

---

## ⬇️ Download

Grab the latest **`SyncSound.exe`** from the
[**Releases page**](../../releases/latest) — no installation, no Python required.
Just download and double-click.

> **Windows 10/11, 64-bit only.**
>
> On first launch Windows may show *"Windows protected your PC"* (because the app
> isn't code-signed). Click **More info → Run anyway**. Your antivirus may also
> flag it once — this is a common false positive for this kind of bundled app.

## 🚀 Usage

1. Launch SyncSound — it starts minimized to the **system tray** (look for the
   blue speaker icon near the clock).
2. **Left-click** the tray icon to open the window.
3. Tick the output device(s) you want to mirror audio to.
4. Click **+ New Group**, give it a name.
5. Press **Play** on the group — audio now plays on all selected devices.

**Tip:** Your *default* speaker keeps playing on its own — just add the **other**
devices (e.g. headphones) to the group. Don't add the default device itself, or
you'll get audio feedback.

- **Refresh** re-scans devices after you plug/unplug something.
- Closing the window (**X**) hides it to the tray; **Quit** from the tray menu
  exits.
- Groups are saved automatically and survive restarts.

## ✨ Features

- 🎚️ Route system audio to **multiple devices at once**
- 🗂️ Named **groups** of devices with one-click Play/Stop
- 🔌 Graceful **device connect/disconnect** handling
- 🎯 **Drift correction** keeps the streams in sync without clicks/noise
- 🪟 Lives quietly in the **system tray**

## 🛠️ How it works

SyncSound uses **WASAPI loopback** (via the
[`soundcard`](https://github.com/bastibe/SoundCard) library) to capture whatever
your default output device is playing. A capture thread reads fixed-size audio
blocks and fans them out to one playback stream per device in the group. Each
device runs on its own thread with a small jitter buffer and single-sample drift
correction, so independent hardware clocks stay aligned without audible
artifacts.

## 🧑‍💻 Build from source

Requires **Python 3.10+** on Windows.

```powershell
git clone <your-repo-url>
cd <repo>
pip install -r syncSound/requirements.txt

# Run from source:
python syncSound/main.py

# Or build the standalone exe:
pip install pyinstaller
python build.py        # -> dist/SyncSound.exe
```

See [BUILD.md](BUILD.md) for packaging details.

### Project layout

```
syncSound/
├── main.py          # entry point, tray + app controller
├── audio.py         # AudioRouter — loopback capture & multi-device fan-out
├── devices.py       # DeviceManager — output device enumeration
├── ui.py            # tkinter window
├── groups.py        # Group model + JSON persistence
└── assets/icon.py   # generates the tray icon (Pillow)
```

## 📄 License

[MIT](LICENSE) © Daksharma19
