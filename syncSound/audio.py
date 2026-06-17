"""AudioRouter — WASAPI loopback capture fanned out to multiple outputs.

Built on `soundcard`. Each active group runs:
  * one capture thread that records loopback audio from the default speaker and
    pushes each block into a per-target queue, and
  * one playback thread per target device that drains its own queue into its own
    player.

Decoupling capture from playback this way means a slow or busy device can never
stall the recorder (which would otherwise overflow and produce gaps/crackle).
"""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
import warnings
from typing import Callable, Dict, List, Optional

import numpy as np


def _co_initialize():
    """Initialise COM (multithreaded) on the current worker thread.

    soundcard's MediaFoundation backend needs COM on the thread it runs on.
    Since we also load comtypes (for volume control), soundcard no longer does
    this for us on background threads, so we do it explicitly here.
    """
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # 0 = COINIT_MULTITHREADED
    except Exception:
        pass


def _co_uninitialize():
    try:
        ctypes.windll.ole32.CoUninitialize()
    except Exception:
        pass

try:
    import soundcard as sc
    # Benign timing warning soundcard emits when the recorder briefly outpaces a
    # player; it would otherwise flood syncSound.log.
    warnings.filterwarnings("ignore", message="data discontinuity in recording")
except Exception:  # pragma: no cover
    sc = None

log = logging.getLogger("syncSound.audio")

CHANNELS = 2
SAMPLERATE = 48000
BLOCK = 1024
# Bounded per-device buffer. Big enough to absorb scheduling jitter, small
# enough to keep latency low; when full we drop the oldest block.
QUEUE_MAX = 12
# Number of queued blocks to keep buffered. The consumer steers the live queue
# depth toward this value via single-sample drift correction (below), so it is
# both the startup prime and the steady-state target. Lower = tighter sync,
# higher = more tolerant of jitter. ~2 blocks ≈ 43 ms at 48 kHz.
PRIME_BLOCKS = 2
# Single-sample rate correction: when the headphone clock drifts relative to the
# capture clock the queue slowly fills or empties. Rather than dropping/inserting
# a whole 1024-sample block (an audible ~21 ms click), we shed or repeat ONE
# sample per block to gently steer the depth back to PRIME_BLOCKS. A 1-sample
# nudge is ~0.1 % — well above typical crystal drift, and inaudible.
DRIFT_HIGH = PRIME_BLOCKS + 2   # queue above this -> drop one sample
DRIFT_LOW = 1                   # queue below this -> repeat one sample


class LoopbackError(RuntimeError):
    """Raised when WASAPI loopback capture cannot be started."""


class _Target:
    """A target output device with its own queue + playback thread."""

    def __init__(self, device_id: str, speaker,
                 on_failed: Optional[Callable[[str, str], None]]):
        self.device_id = device_id
        self.speaker = speaker
        self.on_failed = on_failed
        self.q: "queue.Queue[Optional[np.ndarray]]" = queue.Queue(maxsize=QUEUE_MAX)
        self.thread: Optional[threading.Thread] = None
        self.ready = threading.Event()
        self.error: Optional[Exception] = None
        self.failed = False
        self._stop = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        _co_initialize()
        try:
            player_cm = self.speaker.player(
                samplerate=SAMPLERATE, channels=CHANNELS, blocksize=BLOCK
            )
        except Exception as e:  # could not even create the player
            self.error = e
            self.failed = True
            self.ready.set()
            return

        # Wait this long for a block before declaring a real underrun. ~1.5
        # blocks of slack absorbs normal scheduling jitter without letting the
        # device's own buffer drain into a dropout.
        get_timeout = 1.5 * BLOCK / SAMPLERATE

        try:
            with player_cm as player:
                # Prime with silence so the device has a head start.
                silence = np.zeros((BLOCK, CHANNELS), dtype="float32")
                last_sample = silence[-1:].copy()
                for _ in range(PRIME_BLOCKS):
                    player.play(silence)
                self.ready.set()

                while not self._stop.is_set():
                    try:
                        data = self.q.get(timeout=get_timeout)
                    except queue.Empty:
                        # Genuine underrun (rare with drift correction): hold the
                        # last sample instead of a hard zero so there is no click.
                        player.play(np.repeat(last_sample, BLOCK, axis=0))
                        continue
                    if data is None:  # sentinel -> shutdown
                        break

                    # --- single-sample drift correction ---
                    depth = self.q.qsize()
                    if depth >= DRIFT_HIGH and len(data) > 1:
                        data = data[:-1]                       # shed one sample
                    elif depth <= DRIFT_LOW:
                        data = np.concatenate([data, data[-1:]])  # repeat one

                    last_sample = data[-1:].copy()
                    player.play(data)
        except Exception as e:
            self.error = e
            self.failed = True
            log.warning("Output %s dropped mid-stream: %s", self.device_id, e)
            if self.on_failed:
                self.on_failed(self.device_id, str(e))
        finally:
            self.ready.set()

    def push(self, data: np.ndarray):
        if self.failed:
            return
        try:
            self.q.put_nowait(data)
        except queue.Full:
            # Stay near real-time: drop the oldest block, enqueue the newest.
            try:
                self.q.get_nowait()
                self.q.put_nowait(data)
            except queue.Empty:
                pass

    def stop(self):
        self._stop.set()
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2.0)


class GroupStream:
    """Capture once from the default-speaker loopback, fan out to all targets."""

    def __init__(
        self,
        group_id: str,
        loopback_id: str,
        targets: List,  # list of (device_id, soundcard speaker)
        on_device_failed: Optional[Callable[[str, str], None]] = None,
    ):
        self.group_id = group_id
        self.loopback_id = loopback_id
        self._targets_spec = targets
        self.on_device_failed = on_device_failed
        self._targets: List[_Target] = []
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._started = threading.Event()
        self._error: Optional[Exception] = None
        self.running = False

    # ------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if self._started.wait(timeout=4.0):
            if self._error is not None:
                raise LoopbackError(str(self._error))
            self.running = True
        else:
            self.running = True

    def _run(self):
        _co_initialize()
        try:
            mic = sc.get_microphone(self.loopback_id, include_loopback=True)
        except Exception as e:
            self._error = LoopbackError(
                "Could not open loopback capture on the default output device.\n"
                + str(e)
            )
            self._started.set()
            return

        # Start each target's playback thread and wait for it to come up.
        targets: List[_Target] = []
        for device_id, speaker in self._targets_spec:
            t = _Target(device_id, speaker, self.on_device_failed)
            t.start()
            t.ready.wait(timeout=3.0)
            if t.failed:
                log.warning("Output %s failed to open: %s", device_id, t.error)
                if self.on_device_failed:
                    self.on_device_failed(device_id, str(t.error))
                t.stop()
                continue
            targets.append(t)
        self._targets = targets

        if not targets:
            self._error = LoopbackError("No target devices could be opened.")
            self._started.set()
            return

        try:
            recorder_cm = mic.recorder(
                samplerate=SAMPLERATE, channels=CHANNELS, blocksize=BLOCK
            )
        except Exception as e:
            self._error = LoopbackError(
                "WASAPI loopback capture failed to start.\n" + str(e)
            )
            self._started.set()
            for t in targets:
                t.stop()
            return

        with recorder_cm as recorder:
            self._started.set()
            log.info("Group %s streaming to %d device(s)", self.group_id, len(targets))

            while not self._stop.is_set():
                try:
                    data = recorder.record(numframes=BLOCK)
                except Exception:
                    log.exception("Loopback recorder failed; stopping group %s",
                                  self.group_id)
                    break

                alive = False
                for t in self._targets:
                    if t.failed:
                        continue
                    alive = True
                    # Copy: each player thread consumes independently.
                    t.push(np.ascontiguousarray(data, dtype="float32"))

                if not alive:
                    log.info("All targets dropped; stopping group %s", self.group_id)
                    break

        for t in self._targets:
            t.stop()
        self.running = False

    # ------------------------------------------------------------------
    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        for t in self._targets:
            t.stop()
        self.running = False


class AudioRouter:
    """Manages all active GroupStreams."""

    def __init__(self, device_manager, on_device_failed=None):
        self.device_manager = device_manager
        self.on_device_failed = on_device_failed
        self._streams: Dict[str, GroupStream] = {}
        self._lock = threading.Lock()

    def is_active(self, group_id: str) -> bool:
        with self._lock:
            gs = self._streams.get(group_id)
            return bool(gs and gs.running)

    def _resolve_speaker(self, device_id: str):
        if sc is None:
            return None
        try:
            return sc.get_speaker(device_id)
        except Exception:
            log.exception("Could not resolve speaker %s", device_id)
            return None

    def start_group(self, group, device_ids: List[str]) -> None:
        """Start routing for a group. Raises LoopbackError on capture failure."""
        if sc is None:
            raise LoopbackError("soundcard is not available")

        default_dev = self.device_manager.default_device()
        if default_dev is None:
            raise LoopbackError(
                "No default output device available for loopback capture."
            )

        targets = []
        skipped_source = False
        for dev_id in device_ids:
            # Never route the captured audio back into the device we are
            # capturing from — that creates a self-sustaining feedback loop
            # (a buzz that continues even after the source audio stops). The
            # default device already plays this audio on its own.
            if dev_id == default_dev.id:
                skipped_source = True
                log.info("Skipping capture source device %s as a target", dev_id)
                continue
            dev = self.device_manager.get(dev_id)
            if dev is None or not dev.available:
                if self.on_device_failed and dev is not None:
                    self.on_device_failed(dev_id, "device unavailable")
                continue
            spk = self._resolve_speaker(dev_id)
            if spk is None:
                self.device_manager.mark_unavailable(dev_id)
                if self.on_device_failed:
                    self.on_device_failed(dev_id, "device not found")
                continue
            targets.append((dev_id, spk))

        if not targets:
            if skipped_source:
                raise LoopbackError(
                    "This group only contains the default output device, which is "
                    "the audio source and already plays on its own. Add at least one "
                    "other output device to mirror the audio to."
                )
            raise LoopbackError("No available target devices in this group.")

        gs = GroupStream(
            group.id, default_dev.id, targets,
            on_device_failed=self._handle_device_failed,
        )
        gs.start()
        with self._lock:
            self._streams[group.id] = gs

    def _handle_device_failed(self, device_id: str, reason: str):
        self.device_manager.mark_unavailable(device_id)
        if self.on_device_failed:
            self.on_device_failed(device_id, reason)

    def stop_group(self, group_id: str) -> None:
        with self._lock:
            gs = self._streams.pop(group_id, None)
        if gs:
            gs.stop()

    def stop_all(self) -> None:
        with self._lock:
            streams = list(self._streams.values())
            self._streams.clear()
        for gs in streams:
            gs.stop()
