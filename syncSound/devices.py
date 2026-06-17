"""DeviceManager — enumerate Windows audio output endpoints via `soundcard`.

`soundcard` queries the OS on every call, so re-enumerating on Refresh naturally
reflects devices that were connected or disconnected since the last scan.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

log = logging.getLogger("syncSound.devices")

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
