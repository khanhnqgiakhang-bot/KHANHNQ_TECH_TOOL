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
from khanh_tool.services.dashboard_service import PS_VRAM_FN



class SysInfoMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_sysinfo_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        px = self._px
        sec = self._section(f, "🖥 Thông tin hệ thống")
        nb_sys = ttk.Notebook(sec)
        nb_sys.pack(fill=tk.BOTH, expand=True, padx=px(8), pady=px(6))
        self._sys_nb = nb_sys

        def _tab(label):
            fr = tk.Frame(nb_sys, bg=C["panel"])
            nb_sys.add(fr, text=label)
            return self._log_widget(fr, color=C["log_fg"], height=18)

        self._sys_win_text  = _tab("🪟 Windows")
        self._sys_hw_text   = _tab("💻 Hardware")
        self._sys_off_text  = _tab("📦 Office")
        self._sys_temp_text = _tab("🌡 Nhiệt độ")
        self._sys_sec_text  = _tab("🛡 Bảo mật")
        self._sys_env_text  = _tab("🔧 Env")
        self._sys_evt_text  = _tab("📋 Event Log")

        r = self._row(f, pady=px(8))
        self._btn(r, "🔍 Quét hệ thống",   self._scan_sysinfo, accent=True)
        self._btn(r, "🌡 Nhiệt độ",          self._scan_temp)
        self._btn(r, "🛡 Bảo mật",            self._health_security)
        self._btn(r, "📋 Event Log",          self._scan_eventlog)
        self._btn(r, "🔧 Environment",        self._scan_env)
        self._btn(r, "💾 Lưu báo cáo",        self._save_sysinfo, side=tk.RIGHT)
        self._btn(bot, "🗑 Xóa Log",
                  lambda: [self._clear_log(w) for w in [
                      self._sys_win_text, self._sys_hw_text,
                      self._sys_off_text, self._sys_temp_text,
                      self._sys_sec_text,
                      self._sys_env_text, self._sys_evt_text]])

    def _scan_sysinfo(self):
        def task():
            self._clear_log(self._sys_win_text)
            self._clear_log(self._sys_hw_text)
            self._clear_log(self._sys_off_text)

            ps_queries = {
                "os":     r"(Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,OSArchitecture,InstallDate | Format-List | Out-String).Trim()",
                "cpu":    r"(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed | Format-List | Out-String).Trim()",
                "ram":    r"(Get-CimInstance Win32_PhysicalMemory | Select-Object BankLabel,Capacity,Speed,Manufacturer | Format-Table -AutoSize | Out-String).Trim()",
                "gpu":    PS_VRAM_FN + r"(Get-CimInstance Win32_VideoController | Select-Object Name,@{N='VRAM_GB';E={[math]::Round((Get-Vram $_)/1GB,1)}},DriverVersion | Format-List | Out-String).Trim()",
                "mb":     r"(Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,SerialNumber | Format-List | Out-String).Trim()",
                "disk":   r"(Get-CimInstance Win32_DiskDrive | Select-Object Model,Size,Status | Format-Table -AutoSize | Out-String).Trim()",
                "net":    r"(Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object Name,Status,LinkSpeed,MacAddress | Format-Table -AutoSize | Out-String).Trim()",
                "key":    r"(Get-CimInstance -ClassName SoftwareLicensingService).OA3xOriginalProductKey",
                "office": r"""Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,HKLM:\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* -EA SilentlyContinue | Where-Object {$_.DisplayName -like '*Office*' -or $_.DisplayName -like '*Microsoft 365*'} | Select-Object DisplayName,DisplayVersion | Format-Table -AutoSize | Out-String""",
            }

            results: dict[str, str] = {}
            with ThreadPoolExecutor(max_workers=4) as ex:
                futs = {ex.submit(run_ps, ps, 30): key for key, ps in ps_queries.items()}
                for fut, key in futs.items():
                    try:
                        _, out = fut.result()
                        results[key] = out.strip()
                    except Exception as e:
                        results[key] = f"ERROR: {e}"

            # Windows tab
            self.log(self._sys_win_text, "🪟 THÔNG TIN WINDOWS")
            self.log(self._sys_win_text, "─" * 50)
            for line in results.get("os", "").splitlines():
                if line.strip(): self.log(self._sys_win_text, f"  {line.strip()}")
            self.log(self._sys_win_text, f"  {'Username':<22}: {os.environ.get('USERNAME','')}")
            self.log(self._sys_win_text, f"  {'ComputerName':<22}: {os.environ.get('COMPUTERNAME','')}")
            key_v = results.get("key", "").replace("OA3xOriginalProductKey=", "").strip()
            self.log(self._sys_win_text,
                     f"  {'Windows Key':<22}: {key_v if key_v else '(Digital License)'}")
            self.log(self._sys_win_text, "  Mạng:")
            for line in results.get("net", "").splitlines():
                if line.strip(): self.log(self._sys_win_text, f"    {line.strip()}")

            # Hardware tab
            self._clear_log(self._sys_hw_text)
            self.log(self._sys_hw_text, "💻 PHẦN CỨNG")
            self.log(self._sys_hw_text, "─" * 50)
            for label, key in [("CPU", "cpu"), ("RAM", "ram"), ("GPU", "gpu"),
                                ("Mainboard", "mb"), ("Ổ đĩa", "disk")]:
                self.log(self._sys_hw_text, f"── {label}:")
                for line in results.get(key, "").splitlines():
                    if line.strip(): self.log(self._sys_hw_text, f"  {line.strip()}")

            # Office tab
            self._clear_log(self._sys_off_text)
            self.log(self._sys_off_text, "📦 OFFICE / LICENSE")
            self.log(self._sys_off_text, "─" * 50)
            off_v = results.get("office", "")
            if off_v:
                for line in off_v.splitlines():
                    if line.strip(): self.log(self._sys_off_text, f"  {line.strip()}")
            else:
                self.log(self._sys_off_text, "  (Không phát hiện Office)")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _scan_temp(self):
        def task():
            self._clear_log(self._sys_temp_text)
            self.log(self._sys_temp_text, "🌡 Quét nhiệt độ …")
            ps = r"""
try {
    Get-CimInstance -Namespace "root/WMI" -ClassName MSAcpi_ThermalZoneTemperature -EA Stop |
        ForEach-Object {
            $c = [math]::Round(($_.CurrentTemperature / 10) - 273.15, 1)
            "Thermal Zone: ${c}°C  (Instance: $($_.InstanceName))"
        }
} catch {
    Write-Host "WMI MSAcpi không hỗ trợ trên máy này."
    Write-Host "Gợi ý: cài HWiNFO hoặc HWMonitor để xem nhiệt độ chi tiết."
}
"""
            code, out = run_ps(ps, timeout=30)
            if code == 127:
                self.log(self._sys_temp_text, "⚠ Cần PowerShell để đọc nhiệt độ"); return
            for line in out.splitlines():
                if line.strip(): self.log(self._sys_temp_text, line)
            if not out.strip() or "không hỗ trợ" in out:
                self.log(self._sys_temp_text, "💡 Gợi ý: tải HWiNFO64 hoặc Core Temp")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _scan_eventlog(self):
        def task():
            self._clear_log(self._sys_evt_text)
            self.log(self._sys_evt_text, "📋 50 lỗi gần nhất trong Event Log System …")
            ps = r"""
Get-EventLog -LogName System -EntryType Error -Newest 50 -EA SilentlyContinue |
    Select-Object TimeGenerated,Source,EventID,Message |
    ForEach-Object {
        "$($_.TimeGenerated | Get-Date -f 'yyyy-MM-dd HH:mm')  [$($_.EventID)]  $($_.Source)  $($_.Message.Split([char]10)[0])"
    } | Out-String
"""
            cmd_fb = r'wevtutil qe System /c:20 /rd:true /f:text /q:"*[System[Level<=2]]"'
            code, out = run_ps_or_cmd(ps, cmd_fb, timeout=60)
            if not out.strip():
                self.log(self._sys_evt_text, "✅ Không có lỗi gần đây"); return
            for line in out.splitlines()[:60]:
                if line.strip(): self.log(self._sys_evt_text, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _scan_env(self):
        def task():
            self._clear_log(self._sys_env_text)
            self.log(self._sys_env_text, "🔧 Biến môi trường & đường dẫn quan trọng:")
            self.log(self._sys_env_text, "─" * 50)
            important = ["USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP",
                         "SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                         "COMPUTERNAME", "USERNAME", "NUMBER_OF_PROCESSORS",
                         "PROCESSOR_ARCHITECTURE", "OS"]
            for k in important:
                v = os.environ.get(k, "(N/A)")
                self.log(self._sys_env_text, f"  {k:<28} = {v}")
            self.log(self._sys_env_text, "─" * 50)
            self.log(self._sys_env_text, "PATH entries:")
            for p in os.environ.get("PATH", "").split(";")[:15]:
                if p.strip(): self.log(self._sys_env_text, f"  {p}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _save_sysinfo(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All", "*.*")],
            initialfile=f"sysinfo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
        )
        if not path: return
        try:
            with open(path, "w", encoding="utf-8") as fp:
                for label, w in [
                    ("WINDOWS INFO", self._sys_win_text),
                    ("HARDWARE",     self._sys_hw_text),
                    ("OFFICE",       self._sys_off_text),
                    ("TEMPERATURE",  self._sys_temp_text),
                    ("SECURITY",     self._sys_sec_text),
                    ("ENVIRONMENT",  self._sys_env_text),
                    ("EVENT LOG",    self._sys_evt_text),
                ]:
                    fp.write(f"\n{'=' * 60}\n{label}\n{'=' * 60}\n")
                    fp.write(w.get("1.0", tk.END))
            messagebox.showinfo("Đã lưu", f"✅ {path}")
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))

    # ═══════════════════════════════════════════════════════════════
    # HANDOVER REPORT METHODS (v5.17)
    # ═══════════════════════════════════════════════════════════════
    # _ho_last_report_path được khởi tạo trong __init__ bên dưới

