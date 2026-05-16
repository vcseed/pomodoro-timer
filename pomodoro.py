#!/usr/bin/env python3
"""
番茄钟  —  Desktop Pomodoro Timer
==================================
Zero‑dependency desktop timer built with Python tkinter.
"""

from __future__ import annotations

import json
import math
import os
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import tkinter as tk
from tkinter import font, messagebox

# ── Optional platform features ──────────────────────────────────────────
HAS_SOUND = platform.system() == "Windows"
if HAS_SOUND:
    import winsound

try:
    from plyer import notification as plyer_notify
    HAS_NOTIFY = True
except ImportError:
    HAS_NOTIFY = False


# ── Domain ──────────────────────────────────────────────────────────────

@dataclass
class TimerConfig:
    work: int = 25
    short_break: int = 5
    long_break: int = 15
    long_break_interval: int = 4
    always_on_top: bool = True
    theme: str = "dark"  # "dark" | "light"


class TimerState:
    """Immutable‑ish snapshot of the timer at a point in time."""

    __slots__ = ("phase", "remaining", "running", "cycle_count", "total_cycles")

    def __init__(
        self,
        phase: str = "work",
        remaining: int = 0,
        running: bool = False,
        cycle_count: int = 0,
        total_cycles: int = 0,
    ):
        self.phase = phase
        self.remaining = remaining
        self.running = running
        self.cycle_count = cycle_count  # work sessions in current long‑break block
        self.total_cycles = total_cycles  # lifetime

    def copy(self) -> TimerState:
        return TimerState(
            self.phase, self.remaining, self.running,
            self.cycle_count, self.total_cycles,
        )


class PomodoroEngine:
    """Pure business logic — no UI references."""

    PHASES = ("work", "short_break", "long_break")
    PHASE_LABEL = dict(zip(PHASES, ("专注 · FOCUS", "短休息 · SHORT BREAK", "长休息 · LONG BREAK")))
    PHASE_CN = dict(zip(PHASES, ("专注", "短休息", "长休息")))

    def __init__(self, config: TimerConfig):
        self.config = config
        self.state = self._fresh_state()

    def _fresh_state(self) -> TimerState:
        return TimerState(
            phase="work",
            remaining=self.config.work * 60,
            running=False,
            cycle_count=0,
            total_cycles=0,
        )

    # ── actions ───────────────────────────────────────────────────

    def reset(self) -> TimerState:
        self.state = self._fresh_state()
        return self.state.copy()

    def reset_cycles(self) -> TimerState:
        self.state.cycle_count = 0
        self.state.total_cycles = 0
        return self.state.copy()

    def start(self) -> Optional[TimerState]:
        if self.state.running or self.state.remaining <= 0:
            return None
        self.state.running = True
        return self.state.copy()

    def pause(self) -> Optional[TimerState]:
        if not self.state.running:
            return None
        self.state.running = False
        return self.state.copy()

    def skip(self) -> TimerState:
        self._advance_phase()
        return self.state.copy()

    def tick(self) -> Optional[TimerState]:
        """Called every second. Returns state if timer hit zero."""
        if not self.state.running or self.state.remaining <= 0:
            return None
        self.state.remaining -= 1
        if self.state.remaining <= 0:
            self._advance_phase()
            return self.state.copy()  # signalling "timer complete"
        return None  # normal tick

    def _advance_phase(self):
        if self.state.phase == "work":
            self.state.cycle_count += 1
            self.state.total_cycles += 1
            if self.state.cycle_count >= self.config.long_break_interval:
                self.state.phase = "long_break"
                self.state.cycle_count = 0
            else:
                self.state.phase = "short_break"
        else:
            self.state.phase = "work"
        self.state.remaining = getattr(self.config, self.state.phase) * 60

    def apply_config(self, config: TimerConfig):
        self.config = config
        # re‑compute remaining for current phase without resetting cycles
        self.state.remaining = getattr(self.config, self.state.phase) * 60

    @property
    def phase_label(self) -> str:
        return self.PHASE_LABEL.get(self.state.phase, "")

    @property
    def phase_cn(self) -> str:
        return self.PHASE_CN.get(self.state.phase, "")

    @property
    def progress(self) -> float:
        d = getattr(self.config, self.state.phase) * 60
        if d <= 0:
            return 0.0
        return 1.0 - (self.state.remaining / d)


# ── Dark / Light palette ────────────────────────────────────────────────

PALETTES = {
    "dark": {
        "bg": "#1a1a2e",
        "card": "#16213e",
        "fg": "#e0e0e0",
        "accent": "#e94560",
        "accent2": "#0f3460",
        "success": "#4ecca3",
        "warning": "#ffc857",
        "muted": "#6c757d",
        "canvas_bg": "#1a1a2e",
        "btn_text": "#ffffff",
    },
    "light": {
        "bg": "#f8f9fa",
        "card": "#ffffff",
        "fg": "#212529",
        "accent": "#e63946",
        "accent2": "#457b9d",
        "success": "#2d6a4f",
        "warning": "#e09f3e",
        "muted": "#adb5bd",
        "canvas_bg": "#f8f9fa",
        "btn_text": "#ffffff",
    },
}


# ── GUI ─────────────────────────────────────────────────────────────────

class PomodoroApp(tk.Tk):
    TITLE = "番茄钟"
    WIDTH, HEIGHT = 420, 600

    def __init__(self, config: TimerConfig):
        super().__init__()
        # ── core ──────────────────────────────────────────────
        self._config = config
        self._engine = PomodoroEngine(config)
        self._palette = PALETTES.get(config.theme, PALETTES["dark"])
        self._after_id: Optional[str] = None
        self._settings_visible = False
        self._settings_widgets: dict = {}
        self._ontop_var: Optional[tk.BooleanVar] = None
        self._stat_file = self._stat_path()

        # ── stats ─────────────────────────────────────────────
        self._stats: dict = self._load_stats()

        # ── window ────────────────────────────────────────────
        self._setup_window()
        self._build_ui()
        self._bind_keys()
        self._sync_ui()  # initial paint

    # ═══════════════════════════════════════════════════════════════
    # Window setup
    # ═══════════════════════════════════════════════════════════════

    def _setup_window(self):
        self.title(self.TITLE)
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}")
        self.minsize(self.WIDTH, self.HEIGHT)
        self.configure(bg=self._palette["bg"])
        self.attributes("-topmost", self._config.always_on_top)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.resizable(False, False)
        # centre
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"+{(sw - self.WIDTH) // 2}+{(sh - self.HEIGHT) // 2}")

    # ═══════════════════════════════════════════════════════════════
    # UI construction
    # ═══════════════════════════════════════════════════════════════

    def _build_ui(self):
        P = self._palette
        root = tk.Frame(self, bg=P["bg"])
        root.pack(fill="both", expand=True, padx=24, pady=(20, 16))

        # ── title ──────────────────────────────────────────────
        tk.Label(root, text="🍅  番茄钟", font=font.Font(size=18, weight="bold"),
                 bg=P["bg"], fg=P["fg"]).pack(pady=(0, 2))

        # ── phase label ────────────────────────────────────────
        self._phase_var = tk.StringVar()
        tk.Label(root, textvariable=self._phase_var,
                 font=font.Font(size=10), bg=P["bg"], fg=P["muted"]).pack(pady=(0, 14))

        # ── circular canvas + timer digits ─────────────────────
        self._canvas_size = 260
        self._canvas = tk.Canvas(root, width=self._canvas_size, height=self._canvas_size,
                                  bg=P["canvas_bg"], highlightthickness=0)
        self._canvas.pack()
        self._draw_canvas_static()

        self._time_var = tk.StringVar()
        self._time_label = tk.Label(self._canvas, textvariable=self._time_var,
                                     font=font.Font(size=52, weight="bold"),
                                     bg=P["canvas_bg"], fg=P["fg"])
        # place centered on canvas
        self._time_label.place(relx=0.5, rely=0.48, anchor="center")

        # ── cycle counter ──────────────────────────────────────
        self._cycle_var = tk.StringVar()
        tk.Label(root, textvariable=self._cycle_var,
                 font=font.Font(size=11), bg=P["bg"], fg=P["muted"]).pack(pady=(6, 2))

        # ── status bar (today + total stats) ───────────────────
        self._stat_var = tk.StringVar()
        tk.Label(root, textvariable=self._stat_var,
                 font=font.Font(size=9), bg=P["bg"], fg=P["muted"]).pack(pady=(0, 8))

        # ── control buttons ────────────────────────────────────
        btn_row = tk.Frame(root, bg=P["bg"])
        btn_row.pack(pady=(0, 4))

        self._btn_start = self._mk_button(btn_row, "▶ 开始", self._on_start,
                                           P["success"], "#3dae8a")
        self._btn_start.pack(side="left", padx=4)

        self._btn_pause = self._mk_button(btn_row, "⏸暂停", self._on_pause,
                                           P["warning"], "#d4a235")
        self._btn_pause.pack(side="left", padx=4)

        self._btn_skip = self._mk_button(btn_row, "⏭跳过", self._on_skip,
                                          P["accent"], "#c13a52")
        self._btn_skip.pack(side="left", padx=4)

        self._btn_reset = self._mk_button(btn_row, "↺重置", self._on_reset,
                                           P["muted"], "#5a6268")
        self._btn_reset.pack(side="left", padx=4)

        # ── settings toggle ────────────────────────────────────
        toggle = tk.Label(root, text="⚙  设置", font=font.Font(size=10),
                           bg=P["bg"], fg=P["accent2"], cursor="hand2")
        toggle.pack(pady=(6, 0))
        toggle.bind("<Button-1>", lambda _: self._toggle_settings())

        # collapsible settings panel (created on demand)
        self._settings_container = tk.Frame(root, bg=P["bg"])

    def _mk_button(self, parent: tk.Frame, text: str, command,
                   bg: str, hover: str) -> tk.Button:
        btn = tk.Button(parent, text=text, command=command,
                         bg=bg, fg=self._palette["btn_text"],
                         font=font.Font(size=10, weight="bold"),
                         relief="flat", bd=0, padx=12, pady=6,
                         activebackground=hover,
                         activeforeground=self._palette["btn_text"],
                         cursor="hand2")
        btn.bind("<Enter>", lambda _: btn.configure(bg=hover))
        btn.bind("<Leave>", lambda _: btn.configure(bg=bg))
        return btn

    # ── canvas rings ────────────────────────────────────────────

    def _draw_canvas_static(self):
        P = self._palette
        c = self._canvas
        cx = cy = self._canvas_size // 2
        r = 108
        w = 10
        # background ring
        c.create_oval(cx - r, cy - r, cx + r, cy + r,
                       outline=P["card"], width=w, tags="bg_ring")
        # progress arc (start=90 means 12 o'clock; extent grows clockwise)
        c.create_arc(cx - r, cy - r, cx + r, cy + r,
                      outline=P["accent"], width=w, style="arc",
                      start=90, extent=0, tags="prog_ring")

    def _redraw_progress(self, pct: float):
        P = self._palette
        phase = self._engine.state.phase
        colour = {
            "work": P["success"],
            "short_break": P["accent"],
            "long_break": P["warning"],
        }.get(phase, P["accent"])
        deg = int(pct * 360)
        self._canvas.itemconfig("prog_ring", extent=min(deg, 360), outline=colour)

    # ═══════════════════════════════════════════════════════════════
    # Settings panel
    # ═══════════════════════════════════════════════════════════════

    def _toggle_settings(self):
        self._settings_visible = not self._settings_visible
        if self._settings_visible:
            self._build_settings()
            self._settings_container.pack(fill="x", pady=(6, 0))
        else:
            self._settings_container.pack_forget()

    def _build_settings(self):
        P = self._palette
        for w in self._settings_container.winfo_children():
            w.destroy()
        self._settings_container.configure(bg=P["card"])

        inner = tk.Frame(self._settings_container, bg=P["card"])
        inner.pack(padx=16, pady=12, fill="x")

        fields = [
            ("专注时长 （分钟）", "work"),
            ("短休息时长（分钟）", "short_break"),
            ("长休息时长（分钟）", "long_break"),
            ("长休息间隔（轮数）", "long_break_interval"),
        ]
        self._settings_vars: dict[str, tk.StringVar] = {}
        for row_idx, (label, key) in enumerate(fields):
            tk.Label(inner, text=label, bg=P["card"], fg=P["fg"],
                     font=font.Font(size=9), anchor="w").grid(
                         row=row_idx, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=str(getattr(self._config, key)))
            self._settings_vars[key] = var
            sp = tk.Spinbox(inner, from_=1, to=99, textvariable=var,
                             width=6, font=font.Font(size=9),
                             bg=P["bg"], fg=P["fg"],
                             buttonbackground=P["card"],
                             relief="flat", bd=1)
            sp.grid(row=row_idx, column=1, padx=(8, 0), pady=3)

        # theme toggle
        theme_row = len(fields)
        self._theme_var = tk.StringVar(value=self._config.theme)
        tk.Label(inner, text="主题", bg=P["card"], fg=P["fg"],
                 font=font.Font(size=9)).grid(row=theme_row, column=0,
                                               sticky="w", pady=3)
        theme_menu = tk.OptionMenu(inner, self._theme_var, "dark", "light")
        theme_menu.configure(bg=P["bg"], fg=P["fg"], relief="flat",
                              activebackground=P["card"])
        theme_menu["menu"].configure(bg=P["card"], fg=P["fg"])
        theme_menu.grid(row=theme_row, column=1, padx=(8, 0), pady=3)

        # always‑on‑top checkbox
        atop_row = theme_row + 1
        self._ontop_var = tk.BooleanVar(value=self._config.always_on_top)
        tk.Checkbutton(inner, text="窗口置顶", variable=self._ontop_var,
                        bg=P["card"], fg=P["fg"], selectcolor=P["bg"],
                        font=font.Font(size=9)).grid(
                            row=atop_row, column=0, columnspan=2,
                            sticky="w", pady=(6, 0))

        # buttons row
        btn_row_idx = atop_row + 1
        btn_inner = tk.Frame(inner, bg=P["card"])
        btn_inner.grid(row=btn_row_idx, column=0, columnspan=2, pady=(10, 0))

        tk.Button(btn_inner, text="💾保存", command=self._save_settings,
                   bg=P["accent2"], fg="#ffffff", relief="flat", bd=0,
                   padx=20, pady=4, cursor="hand2",
                   font=font.Font(size=9, weight="bold")).pack(side="left", padx=4)
        tk.Button(btn_inner, text="重置计数", command=self._reset_cycles,
                   bg=P["muted"], fg="#ffffff", relief="flat", bd=0,
                   padx=20, pady=4, cursor="hand2",
                   font=font.Font(size=9, weight="bold")).pack(side="left", padx=4)

    # ═══════════════════════════════════════════════════════════════
    # Stats persistence
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _stat_path() -> str:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pomodoro_stats.json")

    def _load_stats(self) -> dict:
        try:
            with open(self._stat_file) as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {"total_pomodoros": 0, "total_focus_minutes": 0, "days": {}}

    def _save_stats(self):
        try:
            with open(self._stat_file, "w") as f:
                json.dump(self._stats, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _record_completed_pomodoro(self):
        mins = self._config.work
        self._stats["total_pomodoros"] += 1
        self._stats["total_focus_minutes"] += mins
        today = datetime.now().strftime("%Y-%m-%d")
        self._stats["days"][today] = self._stats["days"].get(today, 0) + 1
        self._save_stats()

    # ═══════════════════════════════════════════════════════════════
    # UI sync (called every second and on state changes)
    # ═══════════════════════════════════════════════════════════════

    def _sync_ui(self, *, completed: bool = False):
        """Read engine state and update every widget."""
        st = self._engine.state
        P = self._palette

        # time
        m, s = divmod(st.remaining, 60)
        self._time_var.set(f"{m:02d}:{s:02d}")

        # phase
        self._phase_var.set(self._engine.phase_label)

        # cycles
        tomato = "🍅" if st.phase == "work" else "·"
        dots = "  ".join(
            tomato if i < st.total_cycles % 5 else "·"
            for i in range(5)
        )
        self._cycle_var.set(f"完成 {st.total_cycles} 个番茄  {dots}")

        # stats
        today = datetime.now().strftime("%Y-%m-%d")
        today_n = self._stats["days"].get(today, 0)
        self._stat_var.set(
            f"今日 {today_n} 个  |  总计 {self._stats['total_pomodoros']} 个  "
            f"|  {self._stats['total_focus_minutes']} 分钟专注"
        )

        # canvas arc
        self._redraw_progress(self._engine.progress)

        # title bar flash when running
        self.title(f"{self._time_var.get()}  {self._engine.phase_cn}  —  {self.TITLE}"
                   if st.running else self.TITLE)

        # button states
        self._btn_start.configure(state=tk.NORMAL if not st.running else tk.DISABLED)
        self._btn_pause.configure(state=tk.NORMAL if st.running else tk.DISABLED)

        # notification on phase transition
        if completed:
            self._on_phase_complete()

    # ═══════════════════════════════════════════════════════════════
    # The 1‑second tick loop
    # ═══════════════════════════════════════════════════════════════

    def _tick_loop(self):
        """Tick the engine and schedule the next tick in 1s."""
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None

        completed = False
        if self._engine.state.running:
            completed = bool(self._engine.tick())

        self._sync_ui(completed=completed)
        self._after_id = self.after(1000, self._tick_loop)

    def _start_ticking(self):
        """Sync UI immediately, then start the 1s tick cycle."""
        if not self._after_id:
            self._sync_ui()
            self._after_id = self.after(1000, self._tick_loop)

    # ═══════════════════════════════════════════════════════════════
    # Control handlers
    # ═══════════════════════════════════════════════════════════════

    def _stop_ticking(self):
        """Cancel the scheduled tick loop."""
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None

    def _on_start(self):
        if self._engine.start():
            self._start_ticking()

    def _on_pause(self):
        self._engine.pause()
        self._stop_ticking()
        self._sync_ui()

    def _on_skip(self):
        self._stop_ticking()
        self._engine.skip()
        self._sync_ui()

    def _on_reset(self):
        self._stop_ticking()
        self._engine.reset()
        self._sync_ui()

    def _reset_cycles(self):
        self._engine.reset_cycles()
        self._sync_ui()

    def _save_settings(self):
        try:
            for key, var in self._settings_vars.items():
                val = int(var.get())
                if val < 1:
                    val = 1
                setattr(self._config, key, val)
            self._config.always_on_top = self._ontop_var.get()

            new_theme = self._theme_var.get()
            theme_changed = new_theme != self._config.theme
            self._config.theme = new_theme

            self._engine.apply_config(self._config)
            self._persist_config()

            if theme_changed:
                self._rebuild_ui()
            else:
                self._sync_ui()
            messagebox.showinfo("设置", "设置已保存 ✅", parent=self)

            # If there is currently a paused timer, overwrite remaining
            if not self._engine.state.running:
                self._on_reset()

        except ValueError:
            messagebox.showerror("错误", "请输入有效的数字", parent=self)

    def _persist_config(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pomodoro_config.json")
        try:
            with open(path, "w") as f:
                json.dump({
                    "work": self._config.work,
                    "short_break": self._config.short_break,
                    "long_break": self._config.long_break,
                    "long_break_interval": self._config.long_break_interval,
                    "always_on_top": self._config.always_on_top,
                    "theme": self._config.theme,
                }, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    # ═══════════════════════════════════════════════════════════════
    # Theme switch (rebuild entire UI)
    # ═══════════════════════════════════════════════════════════════

    def _rebuild_ui(self):
        self._palette = PALETTES.get(self._config.theme, PALETTES["dark"])
        self.configure(bg=self._palette["bg"])
        for w in list(self.winfo_children()):
            w.destroy()
        self._settings_visible = False
        self._build_ui()
        self._bind_keys()
        self._sync_ui()

    # ═══════════════════════════════════════════════════════════════
    # Notifications
    # ═══════════════════════════════════════════════════════════════

    def _on_phase_complete(self):
        """Called when the timer transitions to a new phase."""
        st = self._engine.state
        # record stats only when a work phase just completed
        # (tick already advanced phase, so the *previous* was work)
        # We detect this by: the new phase is not "work"
        if st.phase != "work" and st.total_cycles > 0:
            self._record_completed_pomodoro()

        titles = {
            "short_break": "专注完成！休息一下吧 💪",
            "long_break": "专注完成！来个长休息 🎉",
            "work": "休息结束，继续专注！",
        }
        msg = {
            "short_break": "干得不错，休息 5 分钟",
            "long_break": "本轮结束，休息 15 分钟",
            "work": "开始新的番茄吧",
        }
        title = titles.get(st.phase, "时间到！")
        message = msg.get(st.phase, "")

        # sound
        if HAS_SOUND:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass

        # flash taskbar
        self._flash_window()

        # desktop notification
        notified = False
        if HAS_NOTIFY:
            try:
                plyer_notify.notify(
                    title=f"🍅 {title}",
                    message=message,
                    app_name=self.TITLE,
                    timeout=5,
                )
                notified = True
            except Exception:
                pass

        if not notified:
            self._show_popup(title, message)

    def _flash_window(self):
        try:
            self.iconify()
            self.deiconify()
        except Exception:
            pass

    def _show_popup(self, title: str, message: str):
        P = self._palette
        popup = tk.Toplevel(self)
        popup.title("")
        popup.configure(bg=P["card"])
        popup.attributes("-topmost", True)
        popup.resizable(False, False)
        popup.geometry("340x130")
        px = self.winfo_x() + (self.winfo_width() - 340) // 2
        py = self.winfo_y() + (self.winfo_height() - 130) // 2
        popup.geometry(f"+{px}+{py}")

        tk.Label(popup, text=f"🍅  {title}",
                 font=font.Font(size=13, weight="bold"),
                 bg=P["card"], fg=P["fg"]).pack(pady=(16, 4))
        tk.Label(popup, text=message, font=font.Font(size=10),
                 bg=P["card"], fg=P["muted"]).pack()
        tk.Button(popup, text="确定", command=popup.destroy,
                   bg=self._palette["accent2"], fg="#ffffff",
                   relief="flat", padx=20, pady=4, cursor="hand2"
                   ).pack(pady=(12, 0))
        popup.after(4000, lambda: popup.destroy() if popup.winfo_exists() else None)

    # ═══════════════════════════════════════════════════════════════
    # Keyboard shortcuts
    # ═══════════════════════════════════════════════════════════════

    def _bind_keys(self):
        self.bind("<space>", lambda e: self._on_start() if not self._engine.state.running else self._on_pause())
        self.bind("<Escape>", lambda e: self._on_reset())
        self.bind("<Control-q>", lambda e: self._on_close())
        self.bind("<Control-Q>", lambda e: self._on_close())

    # ═══════════════════════════════════════════════════════════════
    # Cleanup
    # ═══════════════════════════════════════════════════════════════

    def _on_close(self):
        self._persist_config()
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        self.destroy()


# ── Entry ───────────────────────────────────────────────────────────────

def load_config() -> TimerConfig:
    cfg = TimerConfig()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "pomodoro_config.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                data = json.load(f)
            for k in ("work", "short_break", "long_break", "long_break_interval"):
                if k in data:
                    setattr(cfg, k, int(data[k]))
            if "always_on_top" in data:
                cfg.always_on_top = bool(data["always_on_top"])
            if "theme" in data and data["theme"] in ("dark", "light"):
                cfg.theme = data["theme"]
        except Exception:
            pass
    return cfg


def main():
    config = load_config()
    app = PomodoroApp(config)
    app.mainloop()


if __name__ == "__main__":
    main()
