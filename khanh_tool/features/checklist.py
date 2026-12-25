from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, urllib.request, ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable

from khanh_tool.core.constants import C, ITEM_KEYS, IGNORE_USERS, DNS_PRESETS, _RE_IPV4, CHECKLIST_ITEMS, APP_TITLE, APP_VERSION, PHONE
from khanh_tool.core.models import Item, build_items, SESSION, session_record, OptAction
from khanh_tool.core.system import (
    is_admin, is_winpe, sys_drive, fmt_size, get_dir_size,
    safe_path, safe_copy2, classify_error, shorten_path,
)
from khanh_tool.core.command_runner import runner, CmdResult
from khanh_tool.core.system import is_admin as _check_admin

# Ham dung chung cho code cu (mot noi duy nhat: core/compat.py)
from khanh_tool.core.compat import (
    run_cmd, run_cmd_safe, run_cmd_net, run_ps, run_ps_or_cmd, run_cmd_visible, run_ps_visible,
    has_winget, _get_ps, with_restore_point, _create_restore_point, _classify_error, _shorten_path,
)

from khanh_tool.core.logger import log_event



class ChecklistMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_checklist_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        px = self._px
        prog_frame = tk.Frame(f, bg=C["panel"])
        prog_frame.pack(fill=tk.X, padx=px(16), pady=px(8))
        self._chk_lbl      = tk.StringVar(value="0 / 0 hoàn thành (0%)")
        self._chk_prog_var = tk.IntVar(value=0)
        tk.Label(prog_frame, textvariable=self._chk_lbl,
                 bg=C["panel"], fg=C["accent"], font=self._fnb).pack(anchor=tk.W)
        ttk.Progressbar(prog_frame, variable=self._chk_prog_var,
                        mode="determinate", maximum=100,
                        style="green.Horizontal.TProgressbar"
                        ).pack(fill=tk.X, pady=(px(4), 0))

        for group, items in CHECKLIST_ITEMS:
            sec = self._section(f, group)
            for item in items:
                var = tk.BooleanVar(value=False)
                self.checklist_vars.append(var)
                tk.Checkbutton(sec, text=item, variable=var,
                               bg=C["panel"], fg=C["text"],
                               selectcolor=C["success"],
                               activebackground=C["panel"],
                               activeforeground="#ffffff",
                               cursor="hand2", font=self._fn, anchor=tk.W,
                               command=self._update_checklist_progress
                               ).pack(anchor=tk.W, padx=px(12), pady=px(1))

        self._update_checklist_progress()
        self._btn(bot, "✅ Tick tất cả",  self._tick_all_checklist)
        self._btn(bot, "🔄 Reset",         self._reset_checklist)

    # ═══════════════════════════════════════════════════════════════
    # TAB 📋 BÀN GIAO — Client Handover Report (v5.17)
    # ═══════════════════════════════════════════════════════════════

    def _update_checklist_progress(self):
        total = len(self.checklist_vars)
        done  = sum(1 for v in self.checklist_vars if v.get())
        pct   = int(done / total * 100) if total else 0
        self._chk_lbl.set(f"{done} / {total} hoàn thành ({pct}%)")
        self._chk_prog_var.set(pct)

    def _reset_checklist(self):
        for v in self.checklist_vars: v.set(False)
        self._update_checklist_progress()

    def _tick_all_checklist(self):
        for v in self.checklist_vars: v.set(True)
        self._update_checklist_progress()

    # ─────────────────── OFFICE ──────────────────────────────────

    # ─────────────── OFFICE v5.8 — NEW HANDLERS ──────────────────

