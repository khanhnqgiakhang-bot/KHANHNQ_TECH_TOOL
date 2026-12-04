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



class DriversMixin:
    """Mixin — methods được inject vào TechTool."""
    def _health_smart(self):
        def task():
            self.log(self.log_net, "🩺 S.M.A.R.T …")
            code, out = run_ps_or_cmd(
                "Get-CimInstance -ClassName Win32_DiskDrive | Select-Object Model,Status,Size | Format-Table -AutoSize | Out-String",
                "fsutil fsinfo drives",
                timeout=60)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_net, line)
            if "Pred Fail" in out or "PredictFailure" in out:
                self.log(self.log_net, "❌ CẢNH BÁO: Ổ đĩa sắp hỏng! Backup ngay!")
            else:
                self.log(self.log_net, "✅ S.M.A.R.T: OK")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _health_battery(self):
        def task():
            out_dir = Path(self.battery_out_var.get().strip() or str(Path.home()))
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / f"BatteryReport_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
            self.log(self.log_net, "🔋 Battery report …")
            code, out = run_cmd(f'powercfg /batteryreport /output "{path}"', timeout=60)
            for line in out.splitlines(): self.log(self.log_net, line)
            if path.exists():
                self.log(self.log_net, f"✅ {path}")
                try: os.startfile(str(path))
                except Exception: pass
            else:
                self.log(self.log_net, "⚠ Không hỗ trợ pin hoặc cần Admin")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─────────────────── DRIVER ──────────────────────────────────

    def _list_drivers(self):
        def task():
            self.log(self.log_drv, "🔍 Liệt kê driver …")
            _, out = run_cmd("pnputil /enum-drivers", timeout=120)
            for line in out.splitlines():
                if any(k in line for k in ("Driver Package", "Original Name",
                                            "Provider Name", "Class Name")):
                    self.log(self.log_drv, line.strip())
            self.log(self.log_drv, "✅ Xong!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _backup_drivers(self):
        dest = self._drv_path_var.get().strip()
        if not dest:
            messagebox.showwarning("Lỗi", "Chưa chọn thư mục!"); return
        drv_dir = Path(dest) / f"Drivers_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        def task():
            self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 0, 1)
            self.log(self.log_drv, f"💾 Backup driver → {drv_dir} …")
            drv_dir.mkdir(parents=True, exist_ok=True)
            _, out = run_cmd(f'pnputil /export-driver * "{drv_dir}"', timeout=600)
            self.log(self.log_drv, out or "(no output)")
            self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 1, 1)
            self.root.after(0, lambda: messagebox.showinfo(
                "Xong", f"✅ Backup driver xong!\n{drv_dir}"))
            self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 0, 1, "")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()


    def _restore_drivers_standalone(self):
        """Standalone driver restore từ sub-tab Driver trong tab Sao lưu."""
        src = self._drv_rst_var.get().strip()
        if not src or not Path(src).exists():
            messagebox.showwarning("Lỗi", "Chưa chọn hoặc thư mục nguồn không tồn tại!"); return
        if not is_admin():
            messagebox.showwarning("Quyền", "Cài driver cần quyền Administrator!"); return
        if not messagebox.askyesno(
                "Xác nhận khôi phục Driver",
                f"Cài lại driver từ:\n{src}\n\n"
                "Sử dụng: dism /online /add-driver /recurse\nTiếp tục?"): return

        self._drv_rst_status_var.set("⏳ Đang chạy…")
        log_w = self.log_drv

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🔌 KHÔI PHỤC DRIVER — Bắt đầu")
            self.log(log_w, f"   Nguồn: {src}")
            t0 = time.time()
            try:
                ok, fail = self._rst_restore_drivers(Path(src), log_w)
            except Exception as e:
                ok, fail = 0, 1
                self.log(log_w, f"❌ Exception: {e}")
            elapsed = time.time() - t0
            summary = f"✅ ~{ok} OK  ❌ ~{fail} FAIL  ({elapsed:.0f}s)"
            self.log(log_w, f"🔌 Hoàn tất: {summary}")
            self.root.after(0, lambda: self._drv_rst_status_var.set(summary))
            self.root.after(0, lambda: messagebox.showinfo(
                "Khôi phục Driver",
                f"Hoàn tất!\n{summary}\n\n"
                "💡 Khởi động lại máy để driver có hiệu lực."))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _drv_scan_missing(self):
        """Quét driver thiếu / lỗi bằng pnputil /enum-devices /problem."""
        log_w = self.log_drv

        def task():
            self.log(log_w, "🔍 Quét thiết bị lỗi driver…")
            try:
                rc, out = run_cmd("pnputil /enum-devices /problem", timeout=60)
                lines = [l for l in (out or "").splitlines() if l.strip()]
                problem_devices: list[str] = []
                current = ""
                for line in lines:
                    if "Instance ID" in line or "Tên phiên bản" in line:
                        current = line.split(":", 1)[-1].strip()
                    if any(tok in line for tok in ("Problem", "Error", "CM_PROB")):
                        if current:
                            problem_devices.append(current)
                if problem_devices:
                    self.log(log_w, f"⚠ {len(problem_devices)} thiết bị lỗi driver:")
                    for d in problem_devices[:20]:
                        self.log(log_w, f"  ❌ {d}")
                    src = self._drv_rst_var.get().strip()
                    if src and Path(src).exists():
                        self.log(log_w, f"\n💡 Có thể cài lại từ: {src}")
                    else:
                        self.log(log_w, "\n💡 Chọn thư mục driver rồi nhấn [🔄 KHÔI PHỤC DRIVER]")
                else:
                    self.log(log_w, "✅ Không phát hiện thiết bị nào lỗi driver")
                for line in lines[-10:]:
                    if line.strip(): self.log(log_w, f"  {line}")
            except Exception as e:
                self.log(log_w, f"❌ {e}")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _drv_export_dism(self):
        """
        Export toàn bộ driver hiện tại bằng DISM /export-driver.
        Khác pnputil: DISM xuất đầy đủ INF + binary, dùng được để cài lại
        trên máy khác cùng phần cứng (tốt hơn cho máy cổ / thiếu LAN).
        """
        dest = self._drv_path_var.get().strip()
        if not dest:
            messagebox.showwarning("Lỗi", "Chưa chọn thư mục!"); return
        if not is_admin():
            messagebox.showwarning("Quyền", "Export driver cần quyền Administrator!"); return
        drv_dir = Path(dest) / f"DISM_Drivers_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        log_w = self.log_drv

        def task():
            self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 0, 1)
            self.log(log_w, "═" * 52)
            self.log(log_w, "💾 DISM Export Driver — bắt đầu")
            self.log(log_w, f"   Đích: {drv_dir}")
            log_event(f"DISM export-driver → {drv_dir}")
            drv_dir.mkdir(parents=True, exist_ok=True)
            t0 = time.time()
            cmd = f'dism /online /export-driver /destination:"{drv_dir}"'
            rc, out = run_cmd(cmd, timeout=300)
            elapsed = int(time.time() - t0)
            for line in (out or "").splitlines():
                if line.strip(): self.log(log_w, f"  {line}")
            if rc == 0:
                # Đếm số INF xuất được
                inf_count = len(list(drv_dir.rglob("*.inf")))
                msg = f"✅ DISM export xong — {inf_count} INF file  ({elapsed}s)"
                self.log(log_w, msg)
                log_event(f"DISM export OK: {inf_count} INF → {drv_dir}")
                self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 1, 1)
                self.root.after(0, lambda: messagebox.showinfo(
                    "Export Driver xong!",
                    f"{msg}\n\nThư mục: {drv_dir}\n\n"
                    "💡 Dùng thư mục này trong [🔄 Khôi phục Driver] để cài lại."))
            else:
                self.log(log_w, f"❌ DISM export lỗi rc={rc}")
                log_event(f"DISM export FAIL rc={rc}", "ERROR")
                self.log(log_w, "   💡 Thử chạy với quyền Admin hoặc dùng pnputil.")
            self._set_prog(self.prog_drv_var, self.prog_drv_lbl, 0, 1, "")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _drv_integrity_check(self):
        """
        Driver Integrity Check — tìm thiết bị có Error Code qua CIM/WMI.
        Tra cứu ConfigManagerErrorCode:
          0 = OK, 1 = Bad config, 10 = No driver, 28 = No driver installed,
          43 = Device failed (yêu cầu khởi động lại)…
        """
        log_w = self.log_drv
        ERROR_CODES = {
            1:  "Cấu hình sai (Bad Config)",
            3:  "Driver bị hỏng (Driver Corrupted)",
            10: "Không tải được driver",
            12: "Xung đột IRQ/địa chỉ",
            14: "Cần khởi động lại để hoàn tất",
            18: "Cần cài lại driver",
            19: "Registry bị lỗi",
            22: "Thiết bị bị vô hiệu hóa (Disabled)",
            24: "Không tồn tại (Not Present)",
            28: "Chưa cài driver",
            31: "Không hoạt động đúng",
            43: "Windows ngừng thiết bị (Device Failed)",
            45: "Thiết bị không kết nối",
            47: "Cần khởi động lại Windows",
            48: "Driver bị chặn (Policy)",
            52: "Driver chưa ký số (Unsigned)",
        }

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🔍 Driver Integrity Check — quét lỗi ConfigManagerErrorCode …")
            log_event("Driver Integrity Check started")
            ps = r"""
Get-CimInstance -ClassName Win32_PnPEntity |
  Where-Object { $_.ConfigManagerErrorCode -ne 0 } |
  Select-Object Name, DeviceID, ConfigManagerErrorCode, Status |
  Sort-Object ConfigManagerErrorCode |
  ForEach-Object {
    "ERR|{0}|{1}|{2}" -f $_.ConfigManagerErrorCode, $_.Name, $_.DeviceID
  }
"""
            rc, out = run_ps(ps, timeout=60)
            if rc == 127:
                # Fallback: pnputil
                self.log(log_w, "  ⚠ Không có PowerShell → dùng pnputil fallback")
                rc, out = run_cmd("pnputil /enum-devices /problem", timeout=60)
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
                return

            lines = [l for l in (out or "").splitlines() if l.startswith("ERR|")]
            if not lines:
                self.log(log_w, "✅ Không phát hiện driver lỗi!")
                log_event("Driver Integrity: no errors found")
                return

            self.log(log_w, f"⚠ Phát hiện {len(lines)} thiết bị có lỗi driver:")
            self.log(log_w, "─" * 52)
            for raw in lines:
                parts = raw.split("|", 3)
                if len(parts) < 4: continue
                _, code_s, name, dev_id = parts
                try:
                    code = int(code_s)
                except ValueError:
                    code = -1
                desc = ERROR_CODES.get(code, f"Lỗi không xác định (code={code})")
                self.log(log_w, f"  ❌ [{code:>2}] {name}")
                self.log(log_w, f"       → {desc}")
                self.log(log_w, f"       ID: {dev_id}")
                log_event(f"Driver error: [{code}] {name} — {desc}", "WARNING")
            self.log(log_w, "─" * 52)
            self.log(log_w, "💡 Để sửa: chọn thư mục driver → [🔄 Khôi phục Driver]")
            self.log(log_w, "   Hoặc vào Device Manager → Update/Uninstall driver.")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()


    # ─────────────────── WIFI ────────────────────────────────────

