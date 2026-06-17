"""SyncSound — entry point, tray setup, and app controller.

Starts minimized to the system tray. The tkinter UI runs on the main thread;
pystray runs on a daemon thread and marshals UI work back via Tk's `after`.
"""
from __future__ import annotations

import logging
import os
import sys
import threading

from PIL import Image

# Directory containing the code (or, when frozen, PyInstaller's read-only temp
# extraction dir). Only safe for *reading* bundled resources.
APP_DIR = os.path.dirname(os.path.abspath(__file__))
_FROZEN = getattr(sys, "frozen", False)

# Writable per-user location for groups.json + the log. When frozen we must NOT
# write next to the exe / inside the temp bundle, so use %APPDATA%\SyncSound.
if _FROZEN:
    DATA_DIR = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), "SyncSound"
    )
else:
    DATA_DIR = APP_DIR
    sys.path.insert(0, APP_DIR)  # let sibling modules import when run from source
os.makedirs(DATA_DIR, exist_ok=True)

LOG_PATH = os.path.join(DATA_DIR, "syncSound.log")
GROUPS_PATH = os.path.join(DATA_DIR, "groups.json")
ICON_PATH = os.path.join(APP_DIR, "assets", "icon.ico")  # read-only, may be absent

_handlers = [logging.FileHandler(LOG_PATH, encoding="utf-8")]
# Only log to the console when there is one. A windowed (no-console) build has
# sys.stdout == None, and attaching a StreamHandler to it breaks logging.
if sys.stdout is not None:
    _handlers.append(logging.StreamHandler(sys.stdout))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=_handlers,
)
log = logging.getLogger("syncSound.main")

from assets.icon import make_icon  # noqa: E402
# Import devices (which loads comtypes) BEFORE audio (which loads soundcard):
# both initialise COM at import and must do so in this order. See devices.py.
from devices import DeviceManager, EndpointVolume  # noqa: E402
from audio import AudioRouter, LoopbackError  # noqa: E402
from groups import GroupManager  # noqa: E402
from ui import MainWindow  # noqa: E402

import pystray  # noqa: E402
from pystray import Menu, MenuItem  # noqa: E402


def _set_app_user_model_id():
    """Tell Windows this is its own app so the taskbar uses our window icon
    instead of the host pythonw.exe / generic script icon."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SyncSound.App")
    except Exception:
        log.debug("Could not set AppUserModelID", exc_info=True)


def _ensure_desktop_shortcut():
    """Create a desktop shortcut to the exe on first run of a packaged build.

    A standalone exe installs nothing, so without this there is no shortcut.
    Only runs once (tracked by a marker file) so a user who deletes the
    shortcut won't have it reappear, and never runs when started from source.
    """
    if not _FROZEN:
        return
    marker = os.path.join(DATA_DIR, ".shortcut_created")
    if os.path.exists(marker):
        return
    try:
        import comtypes.client
        # dynamic=True uses late-bound IDispatch so chained calls like
        # CreateShortcut(...).Save() work (a typed wrapper returns a bare
        # IDispatch without these methods).
        shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
        desktop = shell.SpecialFolders("Desktop")  # handles OneDrive redirection
        link = shell.CreateShortcut(os.path.join(desktop, "SyncSound.lnk"))
        link.TargetPath = sys.executable                       # the exe itself
        link.WorkingDirectory = os.path.dirname(sys.executable)
        link.IconLocation = sys.executable
        link.Description = "SyncSound — route audio to multiple outputs"
        link.Save()
        log.info("Created desktop shortcut for SyncSound")
    except Exception:
        log.exception("Could not create desktop shortcut")
    finally:
        # Mark as attempted regardless, so we don't retry every launch.
        try:
            with open(marker, "w", encoding="utf-8") as f:
                f.write("1")
        except Exception:
            pass


class App:
    def __init__(self):
        _set_app_user_model_id()
        _ensure_desktop_shortcut()
        self.device_manager = DeviceManager()
        self.group_manager = GroupManager(GROUPS_PATH)
        self.endpoint_volume = EndpointVolume()
        self.router = AudioRouter(
            self.device_manager, on_device_failed=self._on_device_failed
        )

        self.window = MainWindow(self)
        self.window.set_window_icon(self._load_icon_image())
        # Wire UI callbacks.
        self.on_refresh = self.refresh
        self.on_create_group = self.create_group
        self.on_delete_group = self.delete_group
        self.on_toggle_group = self.toggle_group
        self.on_assign_devices = self.assign_devices
        self.on_set_device_volume = self.set_device_volume

        self.tray: pystray.Icon | None = None
        self._build_tray()

        # Initial scan.
        self.device_manager.refresh()
        self._rerender()

        # Diagnostic: confirm Windows volume control is wired up (useful when
        # debugging a packaged build where COM bundling can differ).
        default = self.device_manager.default_device()
        log.info(
            "Volume control available=%s; default device volume=%s",
            self.endpoint_volume.available(),
            self.endpoint_volume.get_volume(default.id) if default else None,
        )

    # ------------------------------------------------------------------
    # Model operations
    # ------------------------------------------------------------------
    def refresh(self):
        self.device_manager.refresh()
        self._rerender()
        self.window.set_status(
            f"{len(self.device_manager.devices)} output device(s) found."
        )

    def create_group(self, name, device_ids):
        self.group_manager.create(name, device_ids)
        self._rerender()
        self._update_tray_menu()

    def delete_group(self, group_id):
        if self.router.is_active(group_id):
            self.router.stop_group(group_id)
        g = self.group_manager.get(group_id)
        if g:
            g.active = False
        self.group_manager.delete(group_id)
        self._rerender()
        self._update_tray_menu()

    def set_device_volume(self, group_id, device_id, volume):
        """Set a device's actual Windows volume (works for any device,
        including the default capture source)."""
        if not self.endpoint_volume.set_volume(device_id, volume):
            self.window.set_status("Could not set device volume.", error=True)

    def assign_devices(self, group_id, device_ids):
        self.group_manager.set_devices(group_id, device_ids)
        self._rerender()
        self.window.set_status("Devices assigned to group.")

    def toggle_group(self, group_id):
        group = self.group_manager.get(group_id)
        if group is None:
            return
        if self.router.is_active(group_id):
            self.router.stop_group(group_id)
            group.active = False
            self.window.set_status(f"Stopped '{group.name}'.")
        else:
            try:
                self.router.start_group(group, group.device_ids)
                group.active = True
                self.window.set_status(f"Playing '{group.name}'.")
            except LoopbackError as e:
                group.active = False
                log.error("Loopback error: %s", e)
                self.window.show_error("Audio routing failed", str(e))
            except Exception as e:
                group.active = False
                log.exception("Failed to start group")
                self.window.show_error("Audio routing failed", str(e))
        self._rerender()
        self._update_tray_menu()

    # ------------------------------------------------------------------
    def _on_device_failed(self, device_id, reason):
        """Called from audio threads when a device drops mid-stream."""
        dev = self.device_manager.get(device_id)
        name = dev.name if dev else device_id
        log.warning("Device failed: %s (%s)", name, reason)

        def update():
            self.window.set_status(f"Device unavailable: {name}", error=True)
            self._rerender()

        self.window.after(0, update)

    # ------------------------------------------------------------------
    def _rerender(self):
        active_ids = {g.id for g in self.group_manager.groups if g.active}
        # Current Windows volume per device, so sliders reflect reality.
        volumes = {}
        for d in self.device_manager.devices:
            v = self.endpoint_volume.get_volume(d.id)
            volumes[d.id] = 1.0 if v is None else v
        self.window.render(
            self.device_manager.devices, self.group_manager.groups,
            active_ids, volumes,
        )

    # ------------------------------------------------------------------
    # System tray
    # ------------------------------------------------------------------
    def _load_icon_image(self) -> Image.Image:
        # Prefer a bundled .ico if present (read-only is fine), but never try to
        # *write* one at runtime — the bundle dir is read-only when frozen.
        try:
            if os.path.exists(ICON_PATH):
                return Image.open(ICON_PATH)
        except Exception:
            log.exception("Could not open bundled icon; generating one")
        return make_icon(64)

    def _build_tray(self):
        image = self._load_icon_image()
        self.tray = pystray.Icon("SyncSound", image, "SyncSound", menu=self._menu())
        # Left-click opens the window (default action).

    def _menu(self) -> Menu:
        items = [
            MenuItem("Open SyncSound", self._tray_open, default=True),
            Menu.SEPARATOR,
        ]
        active = self.group_manager.active_groups()
        if active:
            for g in active:
                items.append(MenuItem(g.name, self._noop, checked=lambda i, _g=g: True))
            items.append(Menu.SEPARATOR)
        items.append(MenuItem("Quit", self._tray_quit))
        return Menu(*items)

    def _update_tray_menu(self):
        if self.tray is not None:
            self.tray.menu = self._menu()
            try:
                self.tray.update_menu()
            except Exception:
                pass

    def _noop(self, icon, item):
        pass

    def _tray_open(self, icon, item):
        self.window.after(0, self.window.show)

    def _tray_quit(self, icon, item):
        log.info("Quitting SyncSound")
        try:
            self.router.stop_all()
        except Exception:
            log.exception("Error stopping streams on quit")
        if self.tray is not None:
            self.tray.stop()
        self.window.after(0, self.window.root.destroy)

    # ------------------------------------------------------------------
    def run(self):
        # Tray on a daemon thread; Tk on the main thread.
        t = threading.Thread(target=self.tray.run, daemon=True)
        t.start()
        log.info("SyncSound started (minimized to tray)")
        self.window.run()  # blocks until window destroyed


def main():
    try:
        App().run()
    except Exception:
        log.exception("Fatal error")
        raise


if __name__ == "__main__":
    main()
