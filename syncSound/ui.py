"""MainWindow — tkinter UI for SyncSound."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Callable, Optional

log = logging.getLogger("syncSound.ui")

BG = "#0f172a"
PANEL = "#1e293b"
ACCENT = "#2563eb"
ACTIVE = "#22c55e"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
DANGER = "#ef4444"


class MainWindow:
    """Tk window driven by the App controller.

    Callbacks (set by App):
      on_refresh()                         -> None
      on_create_group(name, device_ids)    -> None
      on_delete_group(group_id)            -> None
      on_toggle_group(group_id)            -> None   (start/stop)
      on_assign_devices(group_id, ids)     -> None
    """

    def __init__(self, controller):
        self.controller = controller
        self.root = tk.Tk()
        self.root.title("SyncSound")
        self.root.configure(bg=BG)
        self.root.geometry("640x620")
        self.root.minsize(560, 480)

        self._device_vars = {}   # device_id -> tk.BooleanVar
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        # Start hidden; controller decides when to show.
        self.root.withdraw()

    # ------------------------------------------------------------------
    def _build(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=20, pady=(18, 6))
        tk.Label(header, text="SyncSound", font=("Segoe UI", 22, "bold"),
                 fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Route system audio to multiple outputs at once",
                 font=("Segoe UI", 10), fg=MUTED, bg=BG).pack(anchor="w")

        # Draggable divider (the sash) lets you resize the two panels to read
        # full device names.
        body = tk.PanedWindow(
            self.root, orient="horizontal", bg=BG, bd=0,
            sashwidth=10, sashrelief="raised", sashpad=2, opaqueresize=True,
        )
        body.pack(fill="both", expand=True, padx=20, pady=10)

        # ---- Devices panel ----
        dev_panel = tk.Frame(body, bg=PANEL)
        dev_head = tk.Frame(dev_panel, bg=PANEL)
        dev_head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(dev_head, text="Output Devices", font=("Segoe UI", 12, "bold"),
                 fg=TEXT, bg=PANEL).pack(side="left")
        tk.Button(dev_head, text="Refresh", command=self._refresh,
                  bg=ACCENT, fg="white", relief="flat",
                  activebackground="#1d4ed8", cursor="hand2").pack(side="right")

        self.dev_container = tk.Frame(dev_panel, bg=PANEL)
        self.dev_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # ---- Groups panel ----
        grp_panel = tk.Frame(body, bg=PANEL)
        grp_head = tk.Frame(grp_panel, bg=PANEL)
        grp_head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(grp_head, text="Groups", font=("Segoe UI", 12, "bold"),
                 fg=TEXT, bg=PANEL).pack(side="left")
        tk.Button(grp_head, text="+ New Group", command=self._create_group,
                  bg=ACCENT, fg="white", relief="flat",
                  activebackground="#1d4ed8", cursor="hand2").pack(side="right")

        self.grp_container = tk.Frame(grp_panel, bg=PANEL)
        self.grp_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # Add both panels to the resizable pane (drag the divider to read names).
        body.add(dev_panel, minsize=160, width=300, stretch="always")
        body.add(grp_panel, minsize=160, stretch="always")

        # ---- Status bar ----
        self.status = tk.Label(self.root, text="", font=("Segoe UI", 9),
                               fg=MUTED, bg=BG, anchor="w")
        self.status.pack(fill="x", padx=20, pady=(0, 10))

    # ------------------------------------------------------------------
    def _refresh(self):
        if self.controller.on_refresh:
            self.controller.on_refresh()

    def _create_group(self):
        name = simpledialog.askstring("New Group", "Group name:", parent=self.root)
        if not name:
            return
        checked = [d for d, v in self._device_vars.items() if v.get()]
        if self.controller.on_create_group:
            self.controller.on_create_group(name.strip(), checked)

    # ------------------------------------------------------------------
    def render(self, devices, groups, active_ids, device_volumes=None):
        """Rebuild device + group panels from current model state.

        device_volumes: {device_id -> current Windows volume 0.0–1.0}.
        """
        self._device_volumes = device_volumes or {}
        self._render_devices(devices)
        self._render_groups(groups, devices, active_ids)

    def _render_devices(self, devices):
        for w in self.dev_container.winfo_children():
            w.destroy()
        self._device_vars = {}
        if not devices:
            tk.Label(self.dev_container, text="No output devices found.",
                     fg=MUTED, bg=PANEL).pack(anchor="w", pady=6)
            return
        for dev in devices:
            var = tk.BooleanVar(value=False)
            self._device_vars[dev.id] = var
            row = tk.Frame(self.dev_container, bg=PANEL)
            row.pack(fill="x", pady=2)
            label = dev.name + ("  (default)" if dev.is_default else "")
            fg = TEXT if dev.available else DANGER
            if not dev.available:
                label += "  — unavailable"
            cb = tk.Checkbutton(row, text=label, variable=var, fg=fg, bg=PANEL,
                                selectcolor=PANEL, activebackground=PANEL,
                                activeforeground=TEXT, anchor="w",
                                state=("normal" if dev.available else "disabled"))
            cb.pack(side="left", fill="x", expand=True)

    def _render_groups(self, groups, devices, active_ids):
        for w in self.grp_container.winfo_children():
            w.destroy()
        name_by_id = {d.id: d.name for d in devices}
        if not groups:
            tk.Label(self.grp_container,
                     text="No groups yet. Check devices, then '+ New Group'.",
                     fg=MUTED, bg=PANEL, wraplength=240, justify="left").pack(
                anchor="w", pady=6)
            return

        for g in groups:
            is_active = g.id in active_ids
            card = tk.Frame(self.grp_container, bg="#273449",
                            highlightbackground=ACTIVE if is_active else "#334155",
                            highlightthickness=2)
            card.pack(fill="x", pady=4)

            top = tk.Frame(card, bg="#273449")
            top.pack(fill="x", padx=10, pady=(8, 2))
            dot = tk.Canvas(top, width=12, height=12, bg="#273449",
                            highlightthickness=0)
            dot.create_oval(2, 2, 11, 11,
                            fill=ACTIVE if is_active else "#475569", outline="")
            dot.pack(side="left", padx=(0, 6))
            tk.Label(top, text=g.name, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg="#273449").pack(side="left")
            tk.Button(top, text="✕", command=lambda gid=g.id: self._delete(gid),
                      bg="#273449", fg=DANGER, relief="flat",
                      activebackground="#273449", cursor="hand2").pack(side="right")

            if not g.device_ids:
                tk.Label(card, text="no devices", font=("Segoe UI", 9), fg=MUTED,
                         bg="#273449", anchor="w").pack(fill="x", padx=10, pady=(0, 4))

            # Per-device sliders reflect each device's real Windows volume.
            device_scales = []
            dev_vols = [self._device_volumes.get(i, 1.0) for i in g.device_ids]
            master_init = max(dev_vols) if dev_vols else 1.0

            # Master = "set all devices in this group to this level". Moving it
            # drives every per-device slider, which in turn sets the OS volume.
            self._volume_row(
                card, "Master", master_init,
                lambda frac, scales=device_scales: [
                    s.set(int(round(frac * 100))) for s in scales
                ],
                bold=True,
            )

            for dev_id in g.device_ids:
                dname = name_by_id.get(dev_id, "?")
                scale = self._volume_row(
                    card, dname,
                    self._device_volumes.get(dev_id, 1.0),
                    lambda frac, gid=g.id, did=dev_id: self._set_device_volume(gid, did, frac),
                )
                device_scales.append(scale)

            btns = tk.Frame(card, bg="#273449")
            btns.pack(fill="x", padx=10, pady=(0, 8))
            tk.Button(btns, text="Stop" if is_active else "Play",
                      command=lambda gid=g.id: self._toggle(gid),
                      bg=DANGER if is_active else ACTIVE, fg="white",
                      relief="flat", width=8, cursor="hand2").pack(side="left")
            tk.Button(btns, text="Assign checked",
                      command=lambda gid=g.id: self._assign(gid),
                      bg=ACCENT, fg="white", relief="flat",
                      cursor="hand2").pack(side="left", padx=6)

    # ------------------------------------------------------------------
    def _volume_row(self, parent, label, initial_frac, on_change, bold=False):
        """A labelled 0–100% volume slider. `on_change(frac)` fires on drag.

        The full device name is shown on its own line above the slider so it is
        never truncated, regardless of how narrow the panel is.
        """
        font = ("Segoe UI", 9, "bold" if bold else "normal")
        name = tk.Label(parent, text=label, font=font,
                        fg=TEXT if bold else MUTED, bg="#273449",
                        anchor="w", justify="left", wraplength=1)
        name.pack(fill="x", padx=10, pady=(3, 0))
        # Wrap long names to the panel width instead of clipping them.
        name.bind("<Configure>",
                  lambda e, w=name: w.configure(wraplength=max(40, e.width - 4)))

        line = tk.Frame(parent, bg="#273449")
        line.pack(fill="x", padx=10, pady=(0, 2))

        pct = tk.Label(line, text=f"{int(round(initial_frac * 100))}%",
                       font=("Segoe UI", 8), fg=MUTED, bg="#273449", width=4)
        pct.pack(side="right")

        scale = tk.Scale(
            line, from_=0, to=100, orient="horizontal", showvalue=False,
            bg="#273449", fg=TEXT, troughcolor="#0f172a", highlightthickness=0,
            sliderrelief="flat", bd=0, sliderlength=14, width=10,
            activebackground=ACCENT,
        )
        scale.set(int(round(initial_frac * 100)))  # set BEFORE wiring command
        scale.pack(side="left", fill="x", expand=True, padx=(0, 6))

        def _on(val):
            frac = int(float(val)) / 100.0
            pct.configure(text=f"{int(float(val))}%")
            on_change(frac)

        scale.configure(command=_on)
        return scale

    def _set_device_volume(self, gid, did, frac):
        if self.controller.on_set_device_volume:
            self.controller.on_set_device_volume(gid, did, frac)

    def _toggle(self, gid):
        if self.controller.on_toggle_group:
            self.controller.on_toggle_group(gid)

    def _delete(self, gid):
        if messagebox.askyesno("Delete group", "Delete this group?", parent=self.root):
            if self.controller.on_delete_group:
                self.controller.on_delete_group(gid)

    def _assign(self, gid):
        checked = [d for d, v in self._device_vars.items() if v.get()]
        if not checked:
            messagebox.showinfo("Assign devices",
                                "Check one or more devices first.", parent=self.root)
            return
        if self.controller.on_assign_devices:
            self.controller.on_assign_devices(gid, checked)

    # ------------------------------------------------------------------
    def set_status(self, text: str, error: bool = False):
        self.status.configure(text=text, fg=DANGER if error else MUTED)

    def show_error(self, title: str, message: str):
        self.show()
        messagebox.showerror(title, message, parent=self.root)

    def set_window_icon(self, pil_image):
        """Use the given PIL image as the title-bar / taskbar icon (match tray)."""
        try:
            from PIL import ImageTk
            # Keep a reference or Tk garbage-collects the image and drops the icon.
            self._icon_photo = ImageTk.PhotoImage(pil_image)
            self.root.iconphoto(True, self._icon_photo)
        except Exception:
            log.exception("Could not set window icon")

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self):
        self.root.withdraw()

    def _on_close(self):
        # X hides to tray, does not quit.
        self.hide()

    # thread-safe scheduling onto the Tk loop
    def after(self, ms, fn):
        self.root.after(ms, fn)

    def run(self):
        self.root.mainloop()
