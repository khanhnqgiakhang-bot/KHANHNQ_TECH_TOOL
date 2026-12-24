"""
khanh_tool.core.command_runner
CommandRunner - class duy nhat xu ly moi subprocess call.
- Khong dung shell=True voi input nguoi dung (chong injection)
- Encoding: utf-8 -> cp1258 -> cp1252 fallback
- Timeout + structured result
- PowerShell lazy-init thread-safe
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from khanh_tool.core.constants import CREATE_NO_WINDOW
from khanh_tool.core.logger import log_event


# ── Ket qua tra ve tu moi lenh ────────────────────────────────────
@dataclass(slots=True)
class CmdResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    @property
    def output(self) -> str:
        """stdout + stderr gop lai, strip whitespace."""
        parts = [self.stdout, self.stderr]
        return "\n".join(p for p in parts if p).strip()

    def __bool__(self) -> bool:
        return self.ok


# ── Decoder an toan ───────────────────────────────────────────────
def _decode(raw: bytes | None) -> str:
    if not raw:
        return ""
    for enc in ("utf-8", "cp1258", "cp1252"):
        try:
            return raw.decode(enc).strip()
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("utf-8", errors="replace").strip()


# ── PowerShell singleton ──────────────────────────────────────────
class _PsLocator:
    """Thread-safe lazy init tim duong dan PowerShell."""
    _lock    = threading.Lock()
    _exe: str | None = None
    _checked = False

    @classmethod
    def get(cls) -> str | None:
        with cls._lock:
            if not cls._checked:
                cls._exe     = cls._find()
                cls._checked = True
            return cls._exe

    @staticmethod
    def _find() -> str | None:
        for name in ("pwsh.exe", "powershell.exe"):
            found = shutil.which(name)
            if found:
                return found
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        fallback = Path(sysroot) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        return str(fallback) if fallback.exists() else None


# ── CommandRunner ─────────────────────────────────────────────────
class CommandRunner:
    """
    Chay CMD / PowerShell an toan.

    KHONG dung shell=True voi args do nguoi dung cung cap.
    Moi method tra ve CmdResult.

    Dung:
        runner = CommandRunner()
        r = runner.cmd(["net", "user", username])
        r = runner.ps("Get-Service Spooler | Select Status")
        r = runner.net(["ping", "-n", "1", host])
    """

    def __init__(self, default_timeout: int = 180) -> None:
        self._default_timeout = default_timeout

    # ── CMD (shell=False, args list) ─────────────────────────────
    def cmd(
        self,
        args: Sequence[str],
        timeout: int | None = None,
        cwd: str | None = None,
    ) -> CmdResult:
        """
        Chay lenh CMD voi list args - an toan, khong injection.
        Vi du: runner.cmd(["sc", "query", "Spooler"])
        """
        t = timeout or self._default_timeout
        # Resolve winget to full path if needed
        args = list(args)
        if args and str(args[0]).lower() in ("winget", "winget.exe"):
            resolved = _WingetLocator.get()
            if resolved:
                args[0] = resolved
        try:
            r = subprocess.run(
                args,
                shell=False,
                capture_output=True,
                timeout=t,
                cwd=cwd,
                creationflags=CREATE_NO_WINDOW,
            )
            return CmdResult(r.returncode, _decode(r.stdout), _decode(r.stderr))
        except subprocess.TimeoutExpired:
            log_event(f"TIMEOUT cmd={args[0] if args else '?'}", "WARNING")
            return CmdResult(124, "", "TIMEOUT", timed_out=True)
        except FileNotFoundError as e:
            log_event(f"CMD_NOT_FOUND: {args[0] if args else '?'}", "ERROR")
            return CmdResult(2, "", str(e))
        except Exception as e:
            log_event(f"ERROR cmd: {e}", "ERROR")
            return CmdResult(1, "", str(e))

    # ── CMD string (shell=True, chi dung voi lenh noi bo da biet) ─
    def cmd_str(self, cmd_str: str, timeout: int | None = None) -> CmdResult:
        """
        Chay lenh CMD dang string (shell=True).
        CHI dung voi lenh noi bo tu code - KHONG tryen input nguoi dung.
        Vi du: runner.cmd_str("sfc /scannow")
        """
        t = timeout or self._default_timeout
        try:
            r = subprocess.run(
                cmd_str,
                shell=True,
                capture_output=True,
                timeout=t,
                creationflags=CREATE_NO_WINDOW,
            )
            return CmdResult(r.returncode, _decode(r.stdout), _decode(r.stderr))
        except subprocess.TimeoutExpired:
            log_event(f"TIMEOUT cmd_str={cmd_str[:60]}", "WARNING")
            return CmdResult(124, "", "TIMEOUT", timed_out=True)
        except Exception as e:
            log_event(f"ERROR cmd_str: {e}", "ERROR")
            return CmdResult(1, "", str(e))

    # ── PowerShell ────────────────────────────────────────────────
    def ps(self, script: str, timeout: int | None = None) -> CmdResult:
        """
        Chay PowerShell script.
        Tra ve CmdResult(returncode=127) neu khong tim thay PS.
        """
        exe = _PsLocator.get()
        if exe is None:
            return CmdResult(127, "", "NO_POWERSHELL")
        t = timeout or self._default_timeout
        try:
            r = subprocess.run(
                [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                shell=False,
                capture_output=True,
                timeout=t,
                creationflags=CREATE_NO_WINDOW,
            )
            return CmdResult(r.returncode, _decode(r.stdout), _decode(r.stderr))
        except subprocess.TimeoutExpired:
            log_event(f"TIMEOUT ps={script[:60]}", "WARNING")
            return CmdResult(124, "", "TIMEOUT", timed_out=True)
        except Exception as e:
            log_event(f"ERROR ps: {e}", "ERROR")
            return CmdResult(1, "", str(e))

    def ps_json(self, script: str, timeout: int | None = None) -> dict | None:
        """Chay script tra ve 1 object JSON. None neu loi/het gio/khong phai JSON."""
        text = self.ps(script, timeout).stdout
        start = text.find("{")
        if start < 0:
            return None
        try:
            data = json.loads(text[start:])
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    # ── PS hoac CMD fallback ──────────────────────────────────────
    def ps_or_cmd(
        self,
        script: str,
        cmd_fallback: Sequence[str] | str,
        timeout: int | None = None,
    ) -> CmdResult:
        """Uu tien PS. Neu khong co PS -> dung cmd fallback."""
        r = self.ps(script, timeout)
        if r.returncode == 127:  # NO_POWERSHELL
            if isinstance(cmd_fallback, str):
                return self.cmd_str(cmd_fallback, timeout)
            return self.cmd(cmd_fallback, timeout)
        return r

    # ── Lenh mang (ep chcp 437 lay output tieng Anh) ─────────────
    def net(self, args: Sequence[str], timeout: int | None = None) -> CmdResult:
        """
        Chay lenh mang: ping, tracert, netsh...
        Tu dong tat chcp 437 de ket qua la tieng Anh (tranh loi locale).
        Vi du: runner.net(["ping", "-n", "4", "8.8.8.8"])
        """
        # Wrap qua chcp 437 - phai dung shell=True nhung args la noi bo
        inner = " ".join(f'"{a}"' if " " in str(a) else str(a) for a in args)
        r = self.cmd_str(f"chcp 437 > nul & {inner}", timeout)
        # Strip dong "Active code page: 437"
        lines = [l for l in r.stdout.splitlines()
                 if not l.strip().lower().startswith("active code page")]
        return CmdResult(r.returncode, "\n".join(lines), r.stderr, r.timed_out)

    # ── Chay visible (co cua so) ──────────────────────────────────
    def cmd_visible(self, args: Sequence[str]) -> None:
        """Mo cua so CMD moi - dung cho activation, script can tuong tac."""
        try:
            subprocess.Popen(list(args), shell=False, creationflags=0)
        except Exception as e:
            log_event(f"ERROR cmd_visible: {e}", "ERROR")

    def ps_visible(self, script: str) -> None:
        """Mo cua so PowerShell moi - dung cho activation."""
        exe = _PsLocator.get() or "powershell"
        try:
            subprocess.Popen(
                [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", script],
                shell=False,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        except Exception as e:
            log_event(f"ERROR ps_visible: {e}", "ERROR")

    # ── Kiem tra PowerShell co ton tai khong ─────────────────────
    @staticmethod
    def has_powershell() -> bool:
        return _PsLocator.get() is not None

    @staticmethod
    def has_winget() -> bool:
        return _WingetLocator.get() is not None

    @staticmethod
    def winget_path() -> str | None:
        return _WingetLocator.get()

    @staticmethod
    def winget_version() -> str:
        """Tra ve version string cua winget, hoac empty string neu khong co."""
        exe = _WingetLocator.get()
        if not exe:
            return ""
        try:
            import subprocess as _sp
            r = _sp.run([exe, "--version"], capture_output=True, timeout=10,
                        creationflags=CREATE_NO_WINDOW)
            return _decode(r.stdout).strip().lstrip("v")
        except Exception:
            return ""


# ── Winget detection ──────────────────────────────────────────────
class _WingetLocator:
    """Thread-safe lazy init tim duong dan winget.exe.
    winget nam trong WindowsApps - khong co trong subprocess PATH mac dinh.
    """
    _lock    = threading.Lock()
    _exe: str | None = None
    _checked = False

    @classmethod
    def get(cls) -> str | None:
        with cls._lock:
            if not cls._checked:
                cls._exe     = cls._find()
                cls._checked = True
            return cls._exe

    @classmethod
    def reset(cls) -> None:
        """Goi lai khi can refresh (vd sau khi cai winget)."""
        with cls._lock:
            cls._checked = False
            cls._exe     = None

    @staticmethod
    def _find() -> str | None:
        import os
        # 1. shutil.which (neu PATH co san)
        found = shutil.which("winget.exe") or shutil.which("winget")
        if found:
            return found
        # 2. WindowsApps trong LOCALAPPDATA (vi tri chinh thuc tren Win10/11)
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            candidate = os.path.join(local, "Microsoft", "WindowsApps", "winget.exe")
            if os.path.exists(candidate):
                return candidate
        # 3. Program Files - AppInstaller package (co the co tren server)
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        winget_base = os.path.join(pf, "WindowsApps")
        if os.path.isdir(winget_base):
            try:
                for entry in os.scandir(winget_base):
                    if entry.is_dir() and "DesktopAppInstaller" in entry.name:
                        cand = os.path.join(entry.path, "winget.exe")
                        if os.path.exists(cand):
                            return cand
            except (PermissionError, OSError):
                pass
        return None


# ── Singleton toan cuc - import va dung ngay ──────────────────────
runner = CommandRunner()
