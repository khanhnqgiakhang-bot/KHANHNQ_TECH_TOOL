"""
khanh_tool.core.models
Data models: Item, OptAction, CmdAction, PsAction, SessionLog.
Khong import tkinter - pure data/logic.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from khanh_tool.core.command_runner import runner, CmdResult
from khanh_tool.core.constants import IGNORE_USERS


# ── Backup item ───────────────────────────────────────────────────
@dataclass(slots=True)
class Item:
    key:   str
    src:   Path
    procs: tuple[str, ...] = field(default_factory=tuple)
    kind:  str = "auto"   # "auto" | "file" | "dir"


def build_items(user_home: Path) -> list[Item]:
    loc = user_home / "AppData" / "Local"
    rom = user_home / "AppData" / "Roaming"
    return [
        Item("Desktop",   user_home / "Desktop"),
        Item("Documents", user_home / "Documents"),
        Item("Downloads", user_home / "Downloads"),
        Item("Pictures",  user_home / "Pictures"),
        Item("VGCA_Signer",
             rom / "VGCA" / "SignService" / "signerprofiles.json",
             procs=("SignService.exe", "VGCASignService.exe"), kind="file"),
        Item("Chrome_Profile",
             loc / "Google" / "Chrome" / "User Data",
             procs=("chrome.exe",), kind="dir"),
        Item("Edge_Profile",
             loc / "Microsoft" / "Edge" / "User Data",
             procs=("msedge.exe",), kind="dir"),
        Item("CocCoc_Profile",
             loc / "CocCoc" / "Browser" / "User Data",
             procs=("browser.exe",), kind="dir"),
        Item("Fonts",
             Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts",
             kind="dir"),
    ]


# ── OptAction ─────────────────────────────────────────────────────
class OptAction:
    """
    Base class cho moi hanh dong toi uu.
    Subclass: CmdAction, PsAction.
    """
    __slots__ = ("key", "title", "desc", "requires_admin", "windows_only",
                 "category", "risk", "estimated_time", "feasibility_check",
                 "undo_cmd_args", "undo_script", "undo_fallback_args")

    RISK_COLORS = {"safe": "#4ade80", "warn": "#fbbf24", "danger": "#f87171"}
    RISK_LABELS = {"safe": "An toan", "warn": "Can than", "danger": "Rui ro"}

    def __init__(self, key: str, title: str, desc: str,
                 requires_admin: bool = True, windows_only: bool = True,
                 category: str = "Hieu nang", risk: str = "safe",
                 estimated_time: str = "< 1 phut",
                 feasibility_check: Callable | None = None,
                 undo_cmd: str | list | None = None,
                 undo_cmd_args: str | list | None = None,
                 undo_script: str = "",
                 undo_fallback: str | list | None = None,
                 undo_fallback_args: str | list | None = None) -> None:
        self.key               = key
        self.title             = title
        self.desc              = desc
        self.requires_admin    = requires_admin
        self.windows_only      = windows_only
        self.category          = category
        self.risk              = risk
        self.estimated_time    = estimated_time
        self.feasibility_check = feasibility_check
        # Accept both old (string) and new (list) API names
        self.undo_cmd_args      = undo_cmd if undo_cmd is not None else (undo_cmd_args or [])
        self.undo_script        = undo_script
        self.undo_fallback_args = undo_fallback if undo_fallback is not None else (undo_fallback_args or [])

    @property
    def can_revert(self) -> bool:
        return bool(self.undo_cmd_args or self.undo_script)

    def run(self, log_fn: Callable[[str], None]) -> bool:
        raise NotImplementedError

    def describe(self) -> list[str]:
        """Cac lenh se chay (dung cho che do chay thu, khong thuc thi)."""
        return []

    def revert(self, log_fn: Callable[[str], None]) -> bool:
        if not self.can_revert:
            log_fn("Hanh dong nay khong ho tro hoan tac.")
            return False
        if self.undo_cmd_args:
            ua = self.undo_cmd_args
            if isinstance(ua, str):
                log_fn(f"Hoan tac: {ua[:80]}")
                r = runner.cmd_str(ua, timeout=120)
            else:
                log_fn(f"Hoan tac: {' '.join(str(a) for a in ua[:4])}")
                r = runner.cmd(ua, timeout=120)
            for line in r.output.splitlines()[:100]:
                if line.strip():
                    log_fn(f"  {line}")
            log_fn(f"  ReturnCode={r.returncode}")
            return r.ok
        if self.undo_script:
            log_fn("Hoan tac (PS): " + self.undo_script[:80] + "...")
            r = runner.ps_or_cmd(self.undo_script, self.undo_fallback_args, timeout=120)
            for line in r.output.splitlines()[:100]:
                if line.strip():
                    log_fn(f"  {line}")
            return r.ok
        return False


class CmdAction(OptAction):
    __slots__ = OptAction.__slots__ + ("cmd_args", "timeout")

    def __init__(self, key: str, title: str, desc: str,
                 cmd_args: str | list,
                 timeout: int = 300, **kw) -> None:
        super().__init__(key, title, desc, **kw)
        self.cmd_args = cmd_args   # str or list - handled in run()
        self.timeout  = timeout

    def describe(self) -> list[str]:
        c = self.cmd_args
        return [c if isinstance(c, str) else " ".join(str(a) for a in c)]

    def run(self, log_fn: Callable[[str], None]) -> bool:
        if isinstance(self.cmd_args, str):
            log_fn(f"$ {self.cmd_args[:80]}")
            r = runner.cmd_str(self.cmd_args, timeout=self.timeout)
        else:
            log_fn(f"$ {' '.join(str(a) for a in self.cmd_args[:6])}")
            r = runner.cmd(self.cmd_args, timeout=self.timeout)
        for line in r.output.splitlines()[:300]:
            if line.strip():
                log_fn(f"  {line}")
        log_fn(f"  ReturnCode={r.returncode}")
        return r.ok


class PsAction(OptAction):
    __slots__ = OptAction.__slots__ + ("script", "cmd_fallback", "timeout")

    def __init__(self, key: str, title: str, desc: str,
                 script: str,
                 cmd_fallback: str | list | None = None,
                 cmd_fallback_args: str | list | None = None,
                 timeout: int = 300, **kw) -> None:
        super().__init__(key, title, desc, **kw)
        self.script      = script
        # Accept both old API (cmd_fallback: str) and new API (cmd_fallback_args: list)
        fb = cmd_fallback if cmd_fallback is not None else cmd_fallback_args
        self.cmd_fallback = fb or ""
        self.timeout      = timeout

    def describe(self) -> list[str]:
        return ["PS> " + ln.strip() for ln in self.script.strip().splitlines() if ln.strip()]

    def run(self, log_fn: Callable[[str], None]) -> bool:
        log_fn("PS> " + self.script.replace("\n", " ")[:80] + "...")
        r = runner.ps_or_cmd(self.script, self.cmd_fallback, timeout=self.timeout)
        if r.returncode == 127:
            log_fn("Khong tim thay PowerShell - bo qua.")
            return False
        for line in r.output.splitlines()[:300]:
            if line.strip():
                log_fn(f"  {line}")
        log_fn(f"  ReturnCode={r.returncode}")
        return r.ok


# ── Session log ───────────────────────────────────────────────────
class SessionLog:
    """
    Ghi lai cac su kien trong phien lam viec.
    Thread-safe. Dung cho Bao cao Ban giao.
    """
    ICONS: dict[str, str] = {
        "backup": "Sao lưu", "restore": "Khôi phục",
        "optimize": "Tối ưu", "repair": "Sửa chữa",
        "network": "Mạng",   "install": "Cài đặt",
        "bsod": "BSOD",      "security": "Bảo mật",
        "system": "Hệ thống", "info": "Thông tin",
    }

    def __init__(self) -> None:
        self._lock   = threading.Lock()
        self._events: list[dict] = []
        self.start_time = datetime.now()

    def record(self, category: str, action: str,
               status: str = "success", detail: str = "") -> None:
        with self._lock:
            self._events.append({
                "ts":       datetime.now().strftime("%H:%M:%S"),
                "category": category, "action": action,
                "status":   status,   "detail": detail,
            })

    def get_events(self) -> list[dict]:
        with self._lock:
            return list(self._events)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()
            self.start_time = datetime.now()

    @property
    def duration_str(self) -> str:
        delta = datetime.now() - self.start_time
        m, s = divmod(int(delta.total_seconds()), 60)
        h, m = divmod(m, 60)
        return f"{h} gio {m} phut" if h else f"{m} phut {s} giay"

    @property
    def summary(self) -> dict[str, int]:
        with self._lock:
            counts: dict[str, int] = {"success": 0, "warning": 0, "failed": 0}
            for ev in self._events:
                s = ev.get("status", "info")
                if s in counts:
                    counts[s] += 1
            return counts


# Singleton
SESSION = SessionLog()


def session_record(category: str, action: str,
                   status: str = "success", detail: str = "") -> None:
    SESSION.record(category, action, status, detail)

from khanh_tool.core.optimize_catalog import optimize_catalog  # noqa: E402
