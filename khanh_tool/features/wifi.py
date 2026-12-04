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



class WifiMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_wifi_tab_section(self, f):
        """
        [DEPRECATED] Helper cũ — không gọi trực tiếp.
        WiFi section đã được tích hợp vào _build_repair_tab cột Mạng.
        Giữ lại để tránh AttributeError nếu code cũ gọi.
        """
        pass

    # ─────────────── WIFI BACKUP / RESTORE (v5.9 fixed) ─────────

    def _wifi_get_log(self) -> tk.Text:
        """Resolve đúng log widget: ưu tiên log_net (tab Sửa Windows), fallback log_net_sys."""
        return getattr(self, "log_net",
               getattr(self, "log_net_sys",
               getattr(self, "log_drv", None)))

    def _backup_wifi(self):
        """
        Backup toàn bộ WiFi profiles (kể cả password key=clear).
        FIX v5.9:
          - Dùng PowerShell enum TRƯỚC để lấy danh sách tên profile
          - Export từng profile riêng lẻ bằng netsh wlan export
          - Log từng profile OK/FAIL
          - Kiểm tra quyền Admin (key=clear cần Admin)
          - Thread-safe, không block UI
        """
        dest = self._wifi_path_var.get().strip()
        if not dest:
            messagebox.showwarning("Lỗi", "Chưa chọn thư mục lưu!"); return
        if not is_admin():
            if not messagebox.askyesno(
                    "⚠ Không có Admin",
                    "Export có password (key=clear) cần Admin.\n"
                    "Tiếp tục không có password?\n\n"
                    "Chọn Có → export không có password\n"
                    "Chọn Không → huỷ"):
                return

        log_w = self._wifi_get_log()
        admin = is_admin()

        def task():
            wifi_dir = Path(dest) / f"WiFi_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            try:
                wifi_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                if log_w: self.log(log_w, f"❌ Không tạo được thư mục: {e}")
                return

            if log_w: self.log(log_w, f"📶 Backup WiFi → {wifi_dir.name}/")

            # Bước 1: lấy danh sách profile
            rc, raw = run_cmd("netsh wlan show profiles", timeout=15)
            profiles: list[str] = []
            for line in (raw or "").splitlines():
                # Hỗ trợ cả tiếng Anh lẫn tiếng Việt Windows
                for marker in ("All User Profile", "Cấu hình người dùng", "User Profile"):
                    if marker in line and ":" in line:
                        name = line.split(":", 1)[1].strip()
                        if name:
                            profiles.append(name)
                        break

            if not profiles:
                if log_w: self.log(log_w, "⚠ Không tìm thấy WiFi profile nào")
                return

            if log_w: self.log(log_w, f"  📋 Tìm thấy {len(profiles)} profile")

            # Bước 2: export từng profile
            ok = fail = 0
            key_flag = "key=clear" if admin else ""
            for name in profiles:
                cmd = f'netsh wlan export profile name="{name}" folder="{wifi_dir}" {key_flag}'
                rc2, out2 = run_cmd(cmd, timeout=20)
                if rc2 == 0:
                    ok += 1
                    if log_w: self.log(log_w, f"  ✅ {name}")
                else:
                    fail += 1
                    if log_w: self.log(log_w, f"  ❌ {name}: rc={rc2}")
                    if out2.strip() and log_w:
                        self.log(log_w, f"     {out2.strip()[:120]}")

            # Bước 3: kiểm tra file thực sự được tạo
            xmls = list(wifi_dir.glob("*.xml"))
            msg  = (f"✅ Backup WiFi xong!\n"
                    f"Profile: {ok} OK / {fail} FAIL\n"
                    f"File XML: {len(xmls)}\n"
                    f"Thư mục: {wifi_dir}")
            if log_w: self.log(log_w, f"✅ WiFi backup: {ok} OK | {fail} FAIL | {len(xmls)} XML")
            self.root.after(0, lambda: messagebox.showinfo("Backup WiFi", msg))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _restore_wifi(self):
        """
        Restore WiFi profiles từ thư mục chứa file .xml.
        FIX v5.9:
          - Tìm kiếm đệ quy *.xml (hỗ trợ cả sub-folder WiFi_Profiles/)
          - Kiểm tra quyền Admin
          - Log output từng lệnh, phân biệt lỗi rõ ràng
          - Báo cáo chi tiết sau khi xong
        """
        src = self._wifi_rst_var.get().strip()
        if not src:
            messagebox.showwarning("Lỗi", "Chưa chọn thư mục nguồn!"); return
        src_path = Path(src)
        if not src_path.exists():
            messagebox.showwarning("Lỗi", f"Thư mục không tồn tại:\n{src}"); return
        if not is_admin():
            messagebox.showwarning(
                "⚠ Cần Admin",
                "Restore WiFi profile (user=all) cần quyền Administrator!\n"
                "Vui lòng chạy lại tool với quyền Admin."); return

        log_w = self._wifi_get_log()

        def task():
            if log_w: self.log(log_w, f"📶 Restore WiFi từ: {src_path.name}/")

            # Tìm tất cả .xml kể cả trong sub-folder WiFi_Profiles/
            xmls = list(src_path.rglob("*.xml"))
            # Lọc chỉ file WiFi (có chứa <WLANProfile>)
            wifi_xmls: list[Path] = []
            for x in xmls:
                try:
                    content = x.read_text(encoding="utf-8", errors="ignore")
                    if "WLANProfile" in content:
                        wifi_xmls.append(x)
                except Exception:
                    pass

            if not wifi_xmls:
                if log_w: self.log(log_w, "⚠ Không tìm thấy file XML WiFi hợp lệ")
                self.root.after(0, lambda: messagebox.showwarning(
                    "Restore WiFi",
                    f"Không tìm thấy file XML WiFi trong:\n{src}\n\n"
                    "Đảm bảo thư mục chứa các file *.xml được export bởi netsh."))
                return

            if log_w: self.log(log_w, f"  📋 Tìm thấy {len(wifi_xmls)} file XML WiFi")

            ok = fail = skip = 0
            for xml in wifi_xmls:
                cmd = f'netsh wlan add profile filename="{xml}" user=all'
                rc, out = run_cmd(cmd, timeout=20)
                out_clean = (out or "").strip()

                if rc == 0:
                    ok += 1
                    if log_w: self.log(log_w, f"  ✅ {xml.stem}")
                elif "already exists" in out_clean.lower() or rc == 1:
                    # Profile đã tồn tại — không phải lỗi thực sự
                    skip += 1
                    if log_w: self.log(log_w, f"  ⏭ {xml.stem} (đã tồn tại — bỏ qua)")
                else:
                    fail += 1
                    if log_w:
                        self.log(log_w, f"  ❌ {xml.stem}: rc={rc}")
                        if out_clean:
                            self.log(log_w, f"     {out_clean[:150]}")

            summary = (f"✅ Restore WiFi hoàn tất!\n\n"
                       f"✅ Thêm mới : {ok} profile\n"
                       f"⏭ Đã có   : {skip} profile\n"
                       f"❌ Lỗi     : {fail} profile")
            if log_w:
                self.log(log_w, f"✅ WiFi: thêm={ok} | tồn tại={skip} | lỗi={fail}")
            self.root.after(0, lambda: messagebox.showinfo("Restore WiFi", summary))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _wifi_list_current(self):
        """Liệt kê tất cả WiFi profiles hiện tại trên máy."""
        log_w = self._wifi_get_log()

        def task():
            if log_w: self.log(log_w, "📶 WiFi Profiles trên máy:")
            rc, out = run_cmd("netsh wlan show profiles", timeout=15)
            if log_w:
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
            # Thống kê số lượng
            count = sum(1 for l in (out or "").splitlines()
                        if "Profile" in l and ":" in l and
                        not l.strip().startswith("#"))
            if log_w: self.log(log_w, f"  📊 Tổng: ~{count} profile")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _wifi_show_password(self):
        """Hiển thị SSID + password của tất cả WiFi profiles (cần Admin)."""
        if not is_admin():
            messagebox.showwarning("Cần Admin",
                "Hiển thị password WiFi cần quyền Administrator!")
            return
        log_w = self._wifi_get_log()

        def task():
            if log_w: self.log(log_w, "🔑 WiFi Passwords:")
            # Lấy danh sách profiles
            rc0, raw = run_cmd("netsh wlan show profiles", timeout=15)
            profiles: list[str] = []
            for line in (raw or "").splitlines():
                for marker in ("All User Profile", "Cấu hình người dùng", "User Profile"):
                    if marker in line and ":" in line:
                        name = line.split(":", 1)[1].strip()
                        if name: profiles.append(name)
                        break

            for name in profiles:
                rc, out = run_cmd(
                    f'netsh wlan show profile name="{name}" key=clear', timeout=10)
                password = ""
                for line in (out or "").splitlines():
                    for marker in ("Key Content", "Nội dung khoá"):
                        if marker in line and ":" in line:
                            password = line.split(":", 1)[1].strip()
                if log_w:
                    pw_str = f"  🔑 {password}" if password else "  (Không có password / WPA Enterprise)"
                    self.log(log_w, f"📶 {name}")
                    self.log(log_w, pw_str)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ══════════════════════════════════════════════════════════════
    # CÀI PHẦN MỀM — HANDLERS v5.15
    # ══════════════════════════════════════════════════════════════

