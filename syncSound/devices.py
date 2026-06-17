"""DeviceManager — enumerate Windows audio output endpoints via `soundcard`.

`soundcard` queries the OS on every call, so re-enumerating on Refresh naturally
reflects devices that were connected or disconnected since the last scan.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

log = logging.getLogger("syncSound.devices")

# IMPORTANT: comtypes must be imported before soundcard. comtypes initialises
# COM (apartment-threaded) at import time; soundcard also initialises COM at
# import, and whichever loses the race makes the other raise "Cannot change
# thread mode after it is set". comtypes-first works for both.
try:
    import comtypes
    from comtypes import CLSCTX_ALL, POINTER, cast
    from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator
    from pycaw.constants import CLSID_MMDeviceEnumerator
    _HAVE_PYCAW = True
except Exception:  # pragma: no cover - import guard
    _HAVE_PYCAW = False

try:
    import soundcard as sc
    _HAVE_SC = True
except Exception:  # pragma: no cover - import guard
    sc = None
    _HAVE_SC = False


@dataclass
class Device:
    id: str                  # soundcard endpoint id (stable across sessions)
    name: str                # friendly name
    is_default: bool = False
    available: bool = True    # set False when the device disconnects mid-stream


class DeviceManager:
    def __init__(self):
        self._devices: Dict[str, Device] = {}
        self.default_id: Optional[str] = None

    @property
    def devices(self) -> List[Device]:
        return list(self._devices.values())

    def get(self, device_id: str) -> Optional[Device]:
        return self._devices.get(device_id)

    def default_device(self) -> Optional[Device]:
        if self.default_id:
            return self._devices.get(self.default_id)
        return None

    # ------------------------------------------------------------------
    def refresh(self) -> List[Device]:
        """Re-scan all active output (render) endpoints from the OS."""
        devices: Dict[str, Device] = {}
        self.default_id = None

        if not _HAVE_SC:
            log.error("soundcard unavailable; cannot enumerate endpoints")
            self._devices = devices
            return []

        default_id = None
        try:
            default_spk = sc.default_speaker()
            default_id = default_spk.id
        except Exception:
            log.exception("default_speaker() failed")

        try:
            speakers = sc.all_speakers()
        except Exception:
            log.exception("all_speakers() failed")
            speakers = []

        for spk in speakers:
            is_default = bool(default_id and spk.id == default_id)
            devices[spk.id] = Device(
                id=spk.id,
                name=spk.name,
                is_default=is_default,
                available=True,
            )
            if is_default:
                self.default_id = spk.id

        self._devices = devices
        if self.default_id is None and devices:
            self.default_id = next(iter(devices))
        return list(devices.values())

    def mark_unavailable(self, device_id: str) -> None:
        d = self._devices.get(device_id)
        if d:
            d.available = False


class EndpointVolume:
    """Set/read the actual Windows master volume of an output endpoint by id.

    This is what lets us control *any* device's volume — including the default
    capture-source device, which SyncSound does not route audio through.
    """

    def __init__(self):
        self._enumerator = None

    def available(self) -> bool:
        return _HAVE_PYCAW

    def _ensure(self) -> bool:
        if not _HAVE_PYCAW:
            return False
        if self._enumerator is None:
            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            try:
                self._enumerator = comtypes.CoCreateInstance(
                    CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                    comtypes.CLSCTX_INPROC_SERVER,
                )
            except Exception:
                log.exception("Could not create MMDeviceEnumerator")
                return False
        return True

    def _interface(self, device_id: str):
        dev = self._enumerator.GetDevice(device_id)
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(iface, POINTER(IAudioEndpointVolume))

    def set_volume(self, device_id: str, scalar: float) -> bool:
        """Set device volume, scalar 0.0–1.0. Returns True on success."""
        if not self._ensure():
            return False
        scalar = max(0.0, min(1.0, float(scalar)))
        try:
            self._interface(device_id).SetMasterVolumeLevelScalar(scalar, None)
            return True
        except Exception:
            log.warning("Could not set volume for %s", device_id, exc_info=True)
            return False

    def get_volume(self, device_id: str):
        """Return device volume as 0.0–1.0, or None if unavailable."""
        if not self._ensure():
            return None
        try:
            return float(self._interface(device_id).GetMasterVolumeLevelScalar())
        except Exception:
            return None
