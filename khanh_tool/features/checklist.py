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

# Compatibility shims for old code
def run_cmd(cmd, timeout=180, _silent=False):
    r = runner.cmd_str(cmd, timeout=timeout)
    return r.returncode, r.output

def run_cmd_safe(args, timeout=60):
    r = runner.cmd(args, timeout=timeout)
    return r.returncode, r.output

def run_cmd_net(cmd, timeout=60):
    args = cmd.split()
    r = runner.net(args, timeout=timeout)
    return r.returncode, r.output

def run_ps(script, timeout=180):
    r = runner.ps(script, timeout=timeout)
    return r.returncode, r.output

def run_ps_or_cmd(ps_script, cmd_fallback, timeout=60):
    r = runner.ps_or_cmd(ps_script, cmd_fallback, timeout=timeout)
    return r.returncode, r.output

def run_cmd_visible(cmd):
    runner.cmd_visible(cmd.split() if isinstance(cmd, str) else cmd)

def run_ps_visible(script):
    runner.ps_visible(script)

def has_winget(refresh=False):
    """Check winget availability using full path resolution."""
    if refresh:
        from khanh_tool.core.command_runner import _WingetLocator
        _WingetLocator.reset()
    return runner.has_winget()

def _get_ps():
    from khanh_tool.core.command_runner import _PsLocator
    return _PsLocator.get()

def with_restore_point(description="KhanhTool"):
    import functools
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if is_admin():
                from khanh_tool.services import system_svc
                system_svc.create_restore_point(description)
            return func(*args, **kwargs)
        return wrapper
    return decorator

def _create_restore_point(description="KhanhTool"):
    from khanh_tool.services import system_svc
    return system_svc.create_restore_point(description)

# Legacy aliases
_classify_error = classify_error  # compat alias
_shorten_path   = shorten_path    # compat alias
safe_copy2      = safe_copy2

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

