"""Group dataclass and GroupManager — persist groups to groups.json."""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

log = logging.getLogger("syncSound.groups")


@dataclass
class Group:
    name: str
    # Stable device identifiers (pycaw endpoint id) the group routes to.
    device_ids: List[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    # Master volume for the whole group (gain 0.0–1.0).
    volume: float = 1.0
    # Per-device volume overrides (device_id -> gain 0.0–1.0). Missing = 1.0.
    device_volumes: Dict[str, float] = field(default_factory=dict)
    # Runtime-only state, not persisted.
    active: bool = field(default=False, compare=False)

    def device_gain(self, device_id: str) -> float:
        """Effective gain for a device = master volume * its per-device volume."""
        return self.volume * self.device_volumes.get(device_id, 1.0)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("active", None)  # runtime state is never persisted
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Group":
        return cls(
            name=d.get("name", "Group"),
            device_ids=list(d.get("device_ids", [])),
            id=d.get("id", uuid.uuid4().hex),
            volume=float(d.get("volume", 1.0)),
            device_volumes={k: float(v) for k, v in d.get("device_volumes", {}).items()},
        )


class GroupManager:
    """Owns the list of groups and their persistence."""

    def __init__(self, path: str):
        self.path = path
        self._groups: Dict[str, Group] = {}
        self.load()

    # ---- access ----
    @property
    def groups(self) -> List[Group]:
        return list(self._groups.values())

    def get(self, group_id: str) -> Optional[Group]:
        return self._groups.get(group_id)

    def active_groups(self) -> List[Group]:
        return [g for g in self._groups.values() if g.active]

    # ---- mutation ----
    def create(self, name: str, device_ids: Optional[List[str]] = None) -> Group:
        g = Group(name=name, device_ids=list(device_ids or []))
        self._groups[g.id] = g
        self.save()
        return g

    def rename(self, group_id: str, name: str) -> None:
        g = self._groups.get(group_id)
        if g:
            g.name = name
            self.save()

    def set_devices(self, group_id: str, device_ids: List[str]) -> None:
        g = self._groups.get(group_id)
        if g:
            g.device_ids = list(device_ids)
            # Drop volume overrides for devices no longer in the group.
            g.device_volumes = {
                k: v for k, v in g.device_volumes.items() if k in device_ids
            }
            self.save()

    def set_group_volume(self, group_id: str, volume: float) -> None:
        g = self._groups.get(group_id)
        if g:
            g.volume = max(0.0, min(1.0, float(volume)))
            self.save()

    def set_device_volume(self, group_id: str, device_id: str, volume: float) -> None:
        g = self._groups.get(group_id)
        if g:
            g.device_volumes[device_id] = max(0.0, min(1.0, float(volume)))
            self.save()

    def delete(self, group_id: str) -> None:
        if group_id in self._groups:
            del self._groups[group_id]
            self.save()

    # ---- persistence ----
    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._groups = {}
            for d in data.get("groups", []):
                g = Group.from_dict(d)
                self._groups[g.id] = g
        except Exception:
            log.exception("Failed to load groups from %s", self.path)

    def save(self) -> None:
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"groups": [g.to_dict() for g in self._groups.values()]}, f, indent=2)
            # os.replace can transiently fail with "Access denied" when the
            # target is briefly locked (e.g. OneDrive sync, antivirus). Retry.
            for attempt in range(5):
                try:
                    os.replace(tmp, self.path)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1)
        except Exception:
            log.exception("Failed to save groups to %s", self.path)
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
