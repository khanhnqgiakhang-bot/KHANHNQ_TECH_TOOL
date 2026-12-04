"""
khanh_tool.ui.widgets_lib.log_widget
Thread-safe log widget.
Moi log_fn duoc goi tu worker thread phai dung self.root.after(0, ...).
LogWidget xu ly dieu nay tu dong qua queue.
"""
from __future__ import annotations

import queue
import tkinter as tk
from tkinter import ttk
from datetime import datetime

from khanh_tool.core.constants import C, LOG_MAX_LINES


class LogWidget:
    """
    Widget log thread-safe.

    Dung:
        lw = LogWidget(parent, root)
        lw.log("Hello")          # co the goi tu bat ky thread nao
        lw.clear()
        lw.frame.pack(...)       # embed vao UI
    """

    TICK_MS = 60      # flush queue moi 60ms
    BATCH   = 120     # toi da 120 message moi tick

    def __init__(
        self,
        parent: tk.Widget,
        root: tk.Tk,
        color: str = "#3fb950",
        height: int = 9,
        font: tuple = ("Consolas", 9),
    ) -> None:
        self._root  = root
        self._queue: queue.Queue[str | None] = queue.Queue()

        self.frame = tk.Frame(parent, bg=C["panel"])

        txt = tk.Text(
            self.frame, height=height, state="disabled",
            bg=C["log_bg"], fg=color,
            font=font, relief="flat",
            padx=8, pady=4,
            spacing1=2, spacing3=2,
            selectbackground=C["accent"],
        )
        sb = ttk.Scrollbar(self.frame, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._txt = txt

        self._tick()

    # ── Public API (thread-safe) ──────────────────────────────────
    def log(self, msg: str) -> None:
        """Goi duoc tu bat ky thread nao."""
        self._queue.put(msg)

    def clear(self) -> None:
        """Thread-safe clear."""
        self._queue.put(None)   # None = sentinel "clear"

    # ── Internal tick (main thread only) ─────────────────────────
    def _tick(self) -> None:
        """Flush queue tren main thread - tranh Tkinter thread violation."""
        ts    = datetime.now().strftime("%H:%M:%S")
        dirty = False
        try:
            for _ in range(self.BATCH):
                msg = self._queue.get_nowait()
                if msg is None:
                    # Clear command
                    self._txt.configure(state="normal")
                    self._txt.delete("1.0", tk.END)
                    self._txt.configure(state="disabled")
                    dirty = False
                else:
                    self._txt.configure(state="normal")
                    self._txt.insert(tk.END, f"[{ts}] {msg}\n")
                    dirty = True
        except queue.Empty:
            pass

        if dirty:
            # Gioi han LOG_MAX_LINES tranh memory leak
            line_count = int(self._txt.index(tk.END).split(".")[0])
            if line_count > LOG_MAX_LINES:
                self._txt.configure(state="normal")
                self._txt.delete("1.0", f"{line_count - LOG_MAX_LINES}.0")
            self._txt.see(tk.END)
            self._txt.configure(state="disabled")

        self._root.after(self.TICK_MS, self._tick)
