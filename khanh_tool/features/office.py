from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, subprocess, urllib.request, ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable

from khanh_tool.core.constants import C, ITEM_KEYS, IGNORE_USERS, DNS_PRESETS, _RE_IPV4, CHECKLIST_ITEMS, APP_TITLE, APP_VERSION, PHONE, CREATE_NO_WINDOW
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



class OfficeMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_office_tab(self, tab, bot=None):
        """
        Tab 📄 OFFICE — bố cục 2 cột:
          Trái : 🛠 Cài đặt & Sửa lỗi  (log màu xanh lá #86efac)
          Phải : 📊 Tiện ích Outlook / Excel  (log màu cam #fdba74)
        """
        px = self._px
        outer, bot = self._scrollable(tab, bot)

        # ── Detect bar ───────────────────────────────────────────
        det_bar = tk.Frame(outer, bg=C["card"], padx=px(8), pady=px(5))
        det_bar.pack(fill=tk.X, padx=px(6), pady=(px(4), 0))
        tk.Label(det_bar, text="📦 Phiên bản Office:",
                 bg=C["card"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT)
        tk.Label(det_bar, textvariable=self._off_detect_var,
                 bg=C["card"], fg=C["accent"], font=self._fnb).pack(side=tk.LEFT, padx=px(6))
        self._btn(det_bar, "🔍 Quét", self._off_detect_version)

        # ── Hai cột chính ────────────────────────────────────────
        cols = tk.Frame(outer, bg=C["panel"])
        cols.pack(fill=tk.BOTH, expand=True, padx=px(6), pady=px(4))
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)

        # ════════════════════════════════════════════════════════
        # CỘT TRÁI — 🛠 CÀI ĐẶT & SỬA LỖI
        # ════════════════════════════════════════════════════════
        lf_setup = tk.LabelFrame(
            cols, text="  🛠 CÀI ĐẶT & SỬA LỖI  ",
            bg=C["panel"], fg="#86efac", font=self._flb,
            bd=2, relief=tk.GROOVE, labelanchor="n")
        lf_setup.grid(row=0, column=0, sticky="nsew",
                      padx=(px(2), px(3)), pady=px(4))

        # ── Nhóm 1: Word — chuẩn hành chính VN ──────────────────
        g1 = self._section(lf_setup, "📄 Thiết lập Word chuẩn VN")
        for text, var in [
            ("📏 Đơn vị: Inch → Centimeter",         self._off_unit_cm_var),
            ("📋 Đặt Normal.dotm (A4, Times 14, lề 3-1.5-2-2)",
                                                       self._off_normal_var),
            ("📄 Mở tài liệu mới trắng khi khởi động", self._off_new_doc_var),
            ("🔤 Tắt kiểm tra chính tả tự động",      self._off_spell_var),
            ("📝 Tắt kiểm tra ngữ pháp tự động",      self._off_grammar_var),
            ("👁 Hiện file sau khi cấu hình",          self._off_show_after_var),
        ]:
            tk.Checkbutton(g1, text=text, variable=var,
                           bg=C["panel"], fg=C["text"], selectcolor=C["success"],
                           activebackground=C["panel"], font=self._fn,
                           cursor="hand2").pack(anchor=tk.W, padx=px(10), pady=px(1))

        r_w = self._row(g1, pady=(px(4), px(5)))
        self._btn(r_w, "📝 Áp dụng Word", self._apply_office_setup, accent=True)
        self._btn(r_w, "📐 Mở Word Options",
                  lambda: run_cmd('start winword /w', timeout=5))

        # ── Nhóm 2: Bảo mật & Hiệu năng ─────────────────────────
        g2 = self._section(lf_setup, "🔒 Bảo mật & Hiệu năng")
        for text, var in [
            ("🔒 Tắt Protected View (Word/Excel/PPT)",   self._off_protview_var),
            ("🖥 Tắt màn hình StartScreen khi mở",       self._off_startscr_var),
            ("☁ Tắt AutoSave OneDrive mặc định",         self._off_autosave_var),
            ("💾 Bật AutoRecover 5 phút",                self._off_autorecover_var),
            ("⚡ Tắt Hardware Acceleration (fix glitch)", self._off_hw_accel_var),
            ("🗑 Xóa Recent Documents list",              self._off_recent_var),
        ]:
            tk.Checkbutton(g2, text=text, variable=var,
                           bg=C["panel"], fg=C["text"], selectcolor=C["success"],
                           activebackground=C["panel"], font=self._fn,
                           cursor="hand2").pack(anchor=tk.W, padx=px(10), pady=px(1))

        r_sec = self._row(g2, pady=(px(4), px(5)))
        self._btn(r_sec, "🔒 Áp dụng Bảo mật & Hiệu năng",
                  self._off_apply_security_perf, accent=True)

        # ── Nhóm 3: Sửa lỗi Office ───────────────────────────────
        g3 = self._section(lf_setup, "🔧 Sửa lỗi & Bảo trì")
        r_rep1 = self._row(g3, pady=px(4))
        self._btn(r_rep1, "⚡ Quick Repair",  self._office_quick_repair, accent=True)
        self._btn(r_rep1, "🌐 Online Repair", self._office_online_repair)
        r_rep2 = self._row(g3, pady=(0, px(4)))
        self._btn(r_rep2, "🗑 Reset Settings",  self._office_reset_settings)
        self._btn(r_rep2, "📋 Liệt kê Office",  self._office_list)
        self._btn(r_rep2, "🔑 Trạng thái License", self._off_check_license)

        # ── Nhóm 4: Add-ins Manager ───────────────────────────────
        g4 = self._section(lf_setup, "🔌 Add-ins Manager")
        r_ad1 = self._row(g4, pady=px(4))
        self._btn(r_ad1, "📋 Liệt kê Add-ins",    self._off_list_addins, accent=True)
        self._btn(r_ad1, "🚫 Disable Add-ins chậm", self._off_disable_slow_addins)
        r_ad2 = self._row(g4, pady=(0, px(5)))
        self._btn(r_ad2, "🔄 Xóa cache Add-ins",   self._off_clear_addin_cache)
        self._btn(r_ad2, "🛡 Thêm Trusted Location", self._off_add_trusted_location)

        # ── Log setup (xanh lá) ──────────────────────────────────
        self.log_off = self._log_widget(lf_setup, color="#86efac", height=10)

        # ════════════════════════════════════════════════════════
        # CỘT PHẢI — 📊 TIỆN ÍCH OUTLOOK / EXCEL
        # ════════════════════════════════════════════════════════
        lf_util = tk.LabelFrame(
            cols, text="  📊 TIỆN ÍCH OUTLOOK / EXCEL  ",
            bg=C["panel"], fg="#fdba74", font=self._flb,
            bd=2, relief=tk.GROOVE, labelanchor="n")
        lf_util.grid(row=0, column=1, sticky="nsew",
                     padx=(px(3), px(2)), pady=px(4))

        # ── Outlook ──────────────────────────────────────────────
        g5 = self._section(lf_util, "📧 Outlook")

        # Profile & OST info
        r_olk0 = self._row(g5, pady=(px(4), px(2)))
        self._label(r_olk0, "Profile:")
        self._entry(r_olk0, self._olk_profile_var, width=22)
        self._btn(r_olk0, "🔄 Quét profile", self._olk_detect_profile)

        r_olk1 = self._row(g5, pady=px(3))
        self._btn(r_olk1, "📋 Thông tin Profile/OST", self._olk_info,    accent=True)
        self._btn(r_olk1, "🧹 Compact OST/PST",        self._olk_compact)

        r_olk2 = self._row(g5, pady=px(3))
        self._label(r_olk2, "Cache:")
        ttk.Combobox(r_olk2, textvariable=self._olk_cache_days_var,
                     values=["30", "60", "90", "180", "365", "All"],
                     state="readonly", width=8).pack(side=tk.LEFT, padx=4)
        self._label(r_olk2, "ngày", dim=True)
        self._btn(r_olk2, "⚙ Set Cache Period", self._olk_set_cache)

        r_olk3 = self._row(g5, pady=px(3))
        self._btn(r_olk3, "🔄 Reset Outlook Profile",  self._olk_reset_profile)
        self._btn(r_olk3, "🗑 Xóa Autocomplete Cache", self._olk_clear_nk2)

        r_olk4 = self._row(g5, pady=px(3))
        self._btn(r_olk4, "📊 Kiểm tra kích thước OST/PST", self._olk_check_size,
                  accent=True)
        self._btn(r_olk4, "⚡ Sửa lỗi Search (MAPI)", self._olk_fix_search)

        r_olk5 = self._row(g5, pady=(0, px(5)))
        self._btn(r_olk5, "🔁 Rebuild Index Outlook",  self._olk_rebuild_index)
        self._btn(r_olk5, "🛡 Safe Mode",
                  lambda: run_cmd("outlook /safe", timeout=5))

        # ── Excel ────────────────────────────────────────────────
        g6 = self._section(lf_util, "📊 Excel")

        r_xl0 = self._row(g6, pady=(px(4), px(3)))
        self._label(r_xl0, "File/Thư mục:")
        self._entry(r_xl0, self._xl_path_var, width=24)
        self._btn(r_xl0, "📁", lambda: self._browse(self._xl_path_var))

        r_xl1 = self._row(g6, pady=px(3))
        self._btn(r_xl1, "🔧 Sửa lỗi file Excel",      self._xl_repair_file, accent=True)
        self._btn(r_xl1, "🔓 Gỡ Password Sheet",        self._xl_remove_sheet_password)

        r_xl2 = self._row(g6, pady=px(3))
        self._btn(r_xl2, "🧹 Xóa XLSTART (file xấu)",   self._xl_clean_xlstart)
        self._btn(r_xl2, "📋 Xóa Named Ranges thừa",    self._xl_clean_names)

        r_xl3 = self._row(g6, pady=px(3))
        self._label(r_xl3, "Calculation:")
        ttk.Combobox(r_xl3, textvariable=self._xl_calc_var,
                     values=["Automatic", "Manual", "AutomaticExceptTables"],
                     state="readonly", width=18).pack(side=tk.LEFT, padx=4)
        self._btn(r_xl3, "✅ Set", self._xl_set_calculation)

        r_xl4 = self._row(g6, pady=px(3))
        self._label(r_xl4, "Sheets mới:")
        ttk.Combobox(r_xl4, textvariable=self._xl_sheet_count_var,
                     values=["1", "2", "3", "4", "5"],
                     state="readonly", width=5).pack(side=tk.LEFT, padx=4)
        self._btn(r_xl4, "✅ Set", self._xl_set_sheet_count)

        r_xl5 = self._row(g6, pady=(0, px(5)))
        self._btn(r_xl5, "🗑 Xóa cache Excel (Temp)",    self._xl_clear_cache)
        self._btn(r_xl5, "🔄 Reset Excel Settings",     self._xl_reset_settings)

        # ── Công cụ chung ─────────────────────────────────────────
        g7 = self._section(lf_util, "🔧 Công cụ chung")
        r_gen1 = self._row(g7, pady=px(4))
        self._btn(r_gen1, "🔑 Activate MAS",          self._act_mas_activate, accent=True)
        self._btn(r_gen1, "📋 Trạng thái License",    self._off_check_license)
        r_gen2 = self._row(g7, pady=(0, px(5)))
        self._btn(r_gen2, "📁 Mở thư mục XLSTART",   self._off_open_xlstart)
        self._btn(r_gen2, "📁 Mở AppData\\Roaming\\Microsoft",
                  self._off_open_roaming)
        self._btn(r_gen2, "🛡 Kiểm tra macro security", self._off_check_macro_security)

        # ── Dọn macro Office (docm/xlsm → docx/xlsx) ─────────────
        self._docx_build_section(lf_util)
        self._docx_build_quarantine_section(lf_util)

        # ── Log tiện ích (cam) ───────────────────────────────────
        self.log_off_util = self._log_widget(lf_util, color="#fdba74", height=10)

        # ── Bottom bar ───────────────────────────────────────────
        self._btn(bot, "🗑 Xóa Log Cài đặt",
                  lambda: self._clear_log(self.log_off))
        self._btn(bot, "🗑 Xóa Log Tiện ích",
                  lambda: self._clear_log(self.log_off_util), side=tk.RIGHT)
        self._btn(bot, "📝 Áp dụng TẤT CẢ",
                  self._off_apply_all, accent=True, side=tk.RIGHT)

    # ─────────────────── TAB: MÁY IN ─────────────────────────────

    # ════════════════════════════════════════════════════════════
    # TAB: 🔵 BSOD ANALYZER
    # ════════════════════════════════════════════════════════════

    def _off_log(self, msg: str, util: bool = False):
        """Route log to correct panel based on utility flag."""
        w = getattr(self, "log_off_util" if util else "log_off", None)
        if w:
            self.log(w, msg)

    def _off_detect_version(self):
        """Quét và hiển thị phiên bản Office đã cài."""
        def task():
            ps = r"""
$versions = @{}
@('16.0','15.0','14.0','12.0') | ForEach-Object {
    $p = "HKLM:\SOFTWARE\Microsoft\Office\$_\Common\InstallRoot"
    if (Test-Path $p) {
        $exe = (Get-ItemProperty $p -EA SilentlyContinue).Path
        if ($exe) { $versions[$_] = $exe }
    }
}
if ($versions.Count -eq 0) {
    Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,
        HKLM:\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* -EA SilentlyContinue |
        Where {$_.DisplayName -match 'Office|365'} |
        Select DisplayName,DisplayVersion |
        Format-Table -AutoSize | Out-String
} else {
    $versions.GetEnumerator() | ForEach-Object {
        $name = switch($_.Key){'16.0'{'Office 2016/2019/2021/365'}
            '15.0'{'Office 2013'}'14.0'{'Office 2010'}'12.0'{'Office 2007'}}
        Write-Host "$name  [v$($_.Key)]  Path: $($_.Value)"
    }
}
"""
            code, out = run_ps_or_cmd(ps, r'reg query "HKLM\Software\Microsoft\Office" /s 2>nul | findstr /i "version\|name"', timeout=30)
            result = out.strip() or "(Không phát hiện Office)"
            first_line = next((l for l in result.splitlines() if l.strip()), result)
            self.root.after(0, lambda: self._off_detect_var.set(first_line[:80]))
            self._off_log("📦 " + result)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_check_license(self):
        """Kiểm tra trạng thái license Office qua ospp.vbs hoặc PowerShell."""
        def task():
            self._off_log("🔑 Kiểm tra license Office …")
            # Tìm ospp.vbs
            ospp_paths = [
                r"C:\Program Files\Microsoft Office\Office16\ospp.vbs",
                r"C:\Program Files (x86)\Microsoft Office\Office16\ospp.vbs",
                r"C:\Program Files\Microsoft Office\Office15\ospp.vbs",
                r"C:\Program Files (x86)\Microsoft Office\Office15\ospp.vbs",
            ]
            ospp = next((p for p in ospp_paths if os.path.exists(p)), None)
            if ospp:
                rc, out = run_cmd(f'cscript //NoLogo "{ospp}" /dstatus', timeout=60)
                for line in (out or "").splitlines():
                    if line.strip(): self._off_log(f"  {line}")
            else:
                ps = r"""
$keys = @(
    'HKLM:\SOFTWARE\Microsoft\Office\16.0\Common\Licensing',
    'HKLM:\SOFTWARE\Wow6432Node\Microsoft\Office\16.0\Common\Licensing'
)
foreach ($k in $keys) {
    if (Test-Path $k) {
        Write-Host "Registry: $k"
        Get-ItemProperty $k -EA SilentlyContinue |
            Select -Property * -ExcludeProperty PS* | Out-String
    }
}
# Check via WMI
Get-CimInstance -ClassName SoftwareLicensingProduct -EA SilentlyContinue |
    Where {$_.Name -match 'Office' -and $_.LicenseStatus -gt 0} |
    Select Name,LicenseStatus,@{n='Status';e={
        switch($_.LicenseStatus){1{'Licensed'}2{'OOB Grace'}3{'OOT Grace'}
            4{'Non-Genuine Grace'}5{'Notification'}default{'Unlicensed'}}
    }} | Format-Table -AutoSize | Out-String
"""
                rc, out = run_ps(ps, timeout=30)
                for line in (out or "").splitlines():
                    if line.strip(): self._off_log(f"  {line}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_apply_security_perf(self):
        """Áp dụng cài đặt bảo mật & hiệu năng qua registry."""
        def task():
            self._off_log("🔒 Áp dụng Bảo mật & Hiệu năng …")
            apps  = ("Word", "Excel", "PowerPoint", "Outlook")
            vers  = ("16.0", "15.0", "14.0")

            if self._off_protview_var.get():
                self._off_log("  🔒 Tắt Protected View …")
                for app in ("Word", "Excel", "PowerPoint"):
                    for ver in vers:
                        base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Security\\ProtectedView"
                        for val in ("DisableAttachmentsInPV", "DisableInternetFilesInPV",
                                    "DisableUnsafeLocationsInPV"):
                            run_cmd(f'reg add "{base}" /v {val} /t REG_DWORD /d 1 /f', timeout=8)
                self._off_log("    ✅ Protected View OFF")

            if self._off_startscr_var.get():
                self._off_log("  🖥 Tắt StartScreen …")
                for app in apps:
                    for ver in vers:
                        base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Options"
                        run_cmd(f'reg add "{base}" /v DisableBootToOfficeStart /t REG_DWORD /d 1 /f', timeout=8)
                self._off_log("    ✅ StartScreen OFF")

            if self._off_autosave_var.get():
                self._off_log("  ☁ Tắt AutoSave OneDrive …")
                for app in ("Word", "Excel", "PowerPoint"):
                    for ver in vers:
                        base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Options"
                        run_cmd(f'reg add "{base}" /v DisableAutoSave /t REG_DWORD /d 1 /f', timeout=8)
                self._off_log("    ✅ AutoSave OneDrive OFF")

            if self._off_autorecover_var.get():
                self._off_log("  💾 Bật AutoRecover 5 phút …")
                for app in ("Word", "Excel", "PowerPoint"):
                    for ver in vers:
                        base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Options"
                        run_cmd(f'reg add "{base}" /v AutoRecoverTime /t REG_DWORD /d 5 /f', timeout=8)
                self._off_log("    ✅ AutoRecover = 5 min")

            if self._off_hw_accel_var.get():
                self._off_log("  ⚡ Tắt Hardware Acceleration …")
                base = r"HKCU\Software\Microsoft\Office\16.0\Common\Graphics"
                run_cmd(f'reg add "{base}" /v DisableHardwareAcceleration /t REG_DWORD /d 1 /f', timeout=8)
                self._off_log("    ✅ HW Acceleration OFF")

            if self._off_recent_var.get():
                self._off_log("  🗑 Xóa Recent Documents …")
                ps = r"""
foreach ($app in @('Word','Excel','PowerPoint','Outlook')) {
    $p = "HKCU:\Software\Microsoft\Office\16.0\$app\File MRU"
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -EA SilentlyContinue }
    $p2 = "HKCU:\Software\Microsoft\Office\16.0\$app\Place MRU"
    if (Test-Path $p2) { Remove-Item $p2 -Recurse -Force -EA SilentlyContinue }
}
Write-Host "Recent list cleared."
"""
                run_ps(ps, timeout=15)
                self._off_log("    ✅ Recent cleared")

            self._off_log("✅ Hoàn tất Bảo mật & Hiệu năng!")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_list_addins(self):
        """Liệt kê tất cả add-ins đang được cài trong Office."""
        def task():
            self._off_log("🔌 Danh sách Add-ins Office …")
            ps = r"""
$apps = @('Word','Excel','PowerPoint','Outlook')
foreach ($app in $apps) {
    $key = "HKCU:\Software\Microsoft\Office\16.0\$app\AddIns"
    if (Test-Path $key) {
        Write-Host "── $app Add-ins ──"
        Get-ChildItem $key -EA SilentlyContinue | ForEach-Object {
            $loaded = (Get-ItemProperty $_.PSPath -EA SilentlyContinue).LoadBehavior
            $status = if ($loaded -band 1) {"[ENABLED]"} else {"[disabled]"}
            Write-Host "  $status  $($_.PSChildName)"
        }
    }
}
# COM Add-ins
$com = "HKCU:\Software\Microsoft\Office\16.0\Common\COM Add-Ins"
if (Test-Path $com) {
    Write-Host "── COM Add-ins ──"
    Get-ChildItem $com -EA SilentlyContinue | ForEach-Object {
        Write-Host "  $($_.PSChildName)"
    }
}
"""
            rc, out = run_ps(ps, timeout=30)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_disable_slow_addins(self):
        """Disable các add-ins bị Office gắn cờ là 'slow' (LoadBehavior)."""
        if not messagebox.askyesno("Xác nhận",
                "Disable các add-ins bị Office đánh dấu slow?\n"
                "(LoadBehavior thành 2 — vẫn có thể bật lại thủ công)\nTiếp tục?"):
            return
        def task():
            self._off_log("🚫 Disable slow add-ins …")
            ps = r"""
$apps = @('Word','Excel','PowerPoint','Outlook')
$disabled = 0
foreach ($app in $apps) {
    $key = "HKCU:\Software\Microsoft\Office\16.0\$app\Resiliency\DisabledItems"
    if (Test-Path $key) {
        Write-Host "Found disabled items in $app"
    }
    $addKey = "HKCU:\Software\Microsoft\Office\16.0\$app\AddIns"
    if (Test-Path $addKey) {
        Get-ChildItem $addKey -EA SilentlyContinue | ForEach-Object {
            $lb = (Get-ItemProperty $_.PSPath -EA SilentlyContinue).LoadBehavior
            if ($lb -eq 3 -or $lb -eq 1) {
                Set-ItemProperty -Path $_.PSPath -Name LoadBehavior -Value 2 -EA SilentlyContinue
                Write-Host "Disabled: $($_.PSChildName)"
                $disabled++
            }
        }
    }
}
Write-Host "Total disabled: $disabled add-ins"
"""
            rc, out = run_ps(ps, timeout=30)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}")
            self._off_log("✅ Xong — khởi động lại Office để thấy hiệu lực")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_clear_addin_cache(self):
        """Xóa cache add-in trong AppData\\Local\\Microsoft\\Office."""
        def task():
            self._off_log("🔄 Xóa cache Add-ins …")
            cache_paths = [
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Office" / "16.0" / "Wef",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Office" / "16.0" / "OfficeFileCache",
                Path(os.environ.get("TEMP",         "")) / "OfficeXMLHandler",
            ]
            total = 0
            for p in cache_paths:
                if p.exists():
                    try:
                        before = get_dir_size(p)
                        shutil.rmtree(p, ignore_errors=True)
                        total += before
                        self._off_log(f"  🗑 {p.name}: {fmt_size(before)}")
                    except Exception as e:
                        self._off_log(f"  ⚠ {p.name}: {e}")
            self._off_log(f"✅ Xóa xong — giải phóng ≈{fmt_size(total)}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_add_trusted_location(self):
        """Thêm thư mục hiện tại hoặc thư mục được chọn vào Trusted Locations."""
        path = tk.filedialog.askdirectory(title="Chọn thư mục Trusted Location")
        if not path:
            return
        def task():
            self._off_log(f"🛡 Thêm Trusted Location: {path}")
            ps = f"""
$apps = @('Word','Excel','PowerPoint')
foreach ($app in $apps) {{
    $key = "HKCU:\\Software\\Microsoft\\Office\\16.0\\$app\\Security\\Trusted Locations"
    $i = 1
    while (Test-Path "$key\\Location$i") {{ $i++ }}
    New-Item "$key\\Location$i" -Force | Out-Null
    Set-ItemProperty "$key\\Location$i" -Name Path -Value "{path}" -Force
    Set-ItemProperty "$key\\Location$i" -Name AllowSubFolders -Value 1 -Type DWord -Force
    Write-Host "Added to $app: Location$i"
}}
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}")
            self._off_log("✅ Đã thêm vào Trusted Locations")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Outlook handlers ──────────────────────────────────────────

    def _olk_detect_profile(self):
        """Quét Outlook profiles từ registry."""
        def task():
            ps = r"""
$key = 'HKCU:\Software\Microsoft\Office\16.0\Outlook\Profiles'
if (Test-Path $key) {
    Get-ChildItem $key | Select -Expand PSChildName
} else {
    $k2 = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Windows Messaging Subsystem\Profiles'
    if (Test-Path $k2) { Get-ChildItem $k2 | Select -Expand PSChildName }
    else { Write-Host "(Không tìm thấy profiles)" }
}
"""
            rc, out = run_ps(ps, timeout=15)
            profiles = [l.strip() for l in (out or "").splitlines() if l.strip()]
            def up():
                if profiles:
                    self._olk_profile_var.set(profiles[0])
                self._off_log(f"📧 Profiles: {', '.join(profiles) or 'N/A'}", util=True)
            self.root.after(0, up)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_info(self):
        """Hiển thị thông tin profile, OST/PST path và kích thước."""
        def task():
            self._off_log("📋 Thông tin Outlook Profile/OST …", util=True)
            ps = r"""
$ostPaths = @()

# Tìm OST/PST từ registry profiles
$profileKey = 'HKCU:\Software\Microsoft\Office\16.0\Outlook\Profiles'
if (Test-Path $profileKey) {
    Get-ChildItem $profileKey -Recurse -EA SilentlyContinue | ForEach-Object {
        $props = Get-ItemProperty $_.PSPath -EA SilentlyContinue
        if ($props) {
            $props.PSObject.Properties | Where {$_.Value -match '\.(ost|pst)$'} |
                ForEach { $ostPaths += $_.Value }
        }
    }
}

if ($ostPaths.Count -eq 0) {
    # Tìm trong AppData
    $appData = [Environment]::GetFolderPath('LocalApplicationData')
    $default = Join-Path $appData "Microsoft\Outlook"
    if (Test-Path $default) {
        Get-ChildItem $default -Filter "*.ost" -EA SilentlyContinue |
            ForEach { $ostPaths += $_.FullName }
        Get-ChildItem $default -Filter "*.pst" -EA SilentlyContinue |
            ForEach { $ostPaths += $_.FullName }
    }
}

foreach ($p in $ostPaths) {
    if (Test-Path $p) {
        $size = (Get-Item $p).Length
        $gb   = [math]::Round($size/1GB, 2)
        $mb   = [math]::Round($size/1MB, 0)
        $warn = if ($gb -gt 10) {"⚠ LỚN"} elseif ($gb -gt 5) {"⚠ Khá lớn"} else {"✅ OK"}
        Write-Host "$warn  $([io.path]::GetFileName($p))  —  ${mb}MB (${gb}GB)"
        Write-Host "    Path: $p"
    }
}
if ($ostPaths.Count -eq 0) { Write-Host "(Không tìm thấy file OST/PST)" }
"""
            rc, out = run_ps(ps, timeout=30)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_check_size(self):
        """Kiểm tra nhanh kích thước OST/PST, cảnh báo nếu > 10GB."""
        self._olk_info()

    def _olk_compact(self):
        """Compact OST/PST để giảm kích thước (dùng scanpst nếu có)."""
        def task():
            self._off_log("🧹 Compact OST/PST …", util=True)
            # Tìm scanpst.exe
            scanpst_paths = [
                r"C:\Program Files\Microsoft Office\root\Office16\SCANPST.EXE",
                r"C:\Program Files (x86)\Microsoft Office\root\Office16\SCANPST.EXE",
                r"C:\Program Files\Microsoft Office\Office16\SCANPST.EXE",
                r"C:\Program Files (x86)\Microsoft Office\Office16\SCANPST.EXE",
            ]
            scanpst = next((p for p in scanpst_paths if os.path.exists(p)), None)
            if scanpst:
                self._off_log(f"  📁 SCANPST: {scanpst}", util=True)
                self._off_log("  💡 Mở SCANPST để scan/repair PST thủ công …", util=True)
                try:
                    subprocess.Popen([scanpst], creationflags=CREATE_NO_WINDOW)
                except Exception as e:
                    self._off_log(f"  ❌ Không mở được: {e}", util=True)
            else:
                self._off_log("  ⚠ Không tìm thấy SCANPST.EXE", util=True)
                self._off_log("  💡 Compact thủ công: Outlook → File → Account Settings → Data Files → Settings → Compact Now", util=True)
            # Chạy compact qua PowerShell nếu Outlook đang đóng
            ps = r"""
$olk = Get-Process -Name OUTLOOK -EA SilentlyContinue
if ($olk) {
    Write-Host "⚠ Outlook đang chạy — đóng trước khi compact!"
} else {
    Write-Host "✅ Outlook không chạy — có thể compact an toàn"
    Write-Host "💡 Dùng SCANPST.EXE đã mở để repair/compact"
}
"""
            rc, out = run_ps(ps, timeout=10)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_set_cache(self):
        """Đặt thời gian cache Outlook Cached Exchange Mode."""
        days = self._olk_cache_days_var.get().strip()
        if not messagebox.askyesno("Xác nhận",
                f"Đặt Outlook cache period = {days} ngày?\n"
                "(Cần khởi động lại Outlook để có hiệu lực)"):
            return
        def task():
            self._off_log(f"⚙ Set Outlook Cache = {days} ngày …", util=True)
            if days == "All":
                val = 0  # 0 = tất cả
            else:
                try: val = int(days)
                except ValueError: val = 90

            ps = f"""
$key = 'HKCU:\\Software\\Microsoft\\Office\\16.0\\Outlook\\Cached Mode'
if (-not (Test-Path $key)) {{ New-Item $key -Force | Out-Null }}
Set-ItemProperty $key -Name SyncWindowSetting  -Value 1   -Type DWord -Force
Set-ItemProperty $key -Name SyncWindowSettingDays -Value {val} -Type DWord -Force
Write-Host "Cache set: {days} days (SyncWindowSettingDays={val})"
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
            self._off_log("✅ Xong — restart Outlook để áp dụng", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_reset_profile(self):
        """Xóa profile Outlook hiện tại và tạo lại."""
        profile = self._olk_profile_var.get().strip()
        if not profile:
            messagebox.showwarning("Lỗi", "Chưa nhập/quét tên profile!"); return
        if not messagebox.askyesno("⚠ Xác nhận Reset Profile",
                f"Xóa profile Outlook: '{profile}'?\n\n"
                "⚠ Email sẽ cần cấu hình lại từ đầu.\n"
                "File OST sẽ bị xóa (nếu Exchange/365).\n\n"
                "Tiếp tục?"): return
        def task():
            self._off_log(f"🔄 Xóa profile: {profile} …", util=True)
            # Dừng Outlook trước
            run_cmd("taskkill /f /im outlook.exe", timeout=10)
            time.sleep(1)
            ps = f"""
$key = 'HKCU:\\Software\\Microsoft\\Office\\16.0\\Outlook\\Profiles\\{profile}'
if (Test-Path $key) {{
    Remove-Item $key -Recurse -Force
    Write-Host "Deleted profile: {profile}"
}} else {{
    Write-Host "Profile not found: {profile}"
}}
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
            self._off_log("✅ Xong — mở Outlook để tạo profile mới", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_clear_nk2(self):
        """Xóa Outlook Autocomplete cache (file .dat / NK2)."""
        def task():
            self._off_log("🗑 Xóa Autocomplete cache Outlook …", util=True)
            # NK2/autocomplete location
            roaming = Path(os.environ.get("APPDATA", ""))
            targets = [
                roaming / "Microsoft" / "Outlook",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Outlook",
            ]
            deleted = 0
            for folder in targets:
                if not folder.exists(): continue
                for ext in ("*.nk2", "*.dat"):
                    for f in folder.glob(ext):
                        if "autocomplete" in f.name.lower() or f.suffix == ".nk2":
                            try:
                                f.unlink()
                                self._off_log(f"  🗑 {f.name}", util=True)
                                deleted += 1
                            except Exception as e:
                                self._off_log(f"  ⚠ {f.name}: {e}", util=True)
            # Xóa qua registry (Outlook 2016+)
            ps = r"""
$key = 'HKCU:\Software\Microsoft\Office\16.0\Outlook\AutoNameCheck'
if (Test-Path $key) {
    Remove-ItemProperty $key -Name * -EA SilentlyContinue
    Write-Host "Cleared registry autocomplete"
}
"""
            run_ps(ps, timeout=10)
            self._off_log(f"✅ Đã xóa {deleted} file autocomplete cache", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_fix_search(self):
        """Sửa lỗi Search/MAPI trong Outlook bằng cách rebuild catalog."""
        def task():
            self._off_log("⚡ Sửa lỗi Search Outlook (MAPI) …", util=True)
            self._off_log("  Bước 1: Reset Windows Search service …", util=True)
            run_cmd("net stop wsearch & net start wsearch", timeout=30)

            self._off_log("  Bước 2: Rebuild Outlook search index …", util=True)
            ps = r"""
# Rebuild Outlook search catalog
$reg = 'HKCU:\Software\Microsoft\Office\16.0\Outlook\Search'
if (-not (Test-Path $reg)) { New-Item $reg -Force | Out-Null }
Set-ItemProperty $reg -Name CatalogCheckComplete -Value 0 -Type DWord -Force
Write-Host "Set CatalogCheckComplete=0 (sẽ rebuild khi mở Outlook)"
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"    {line}", util=True)
            self._off_log("  Bước 3: Xóa index cache …", util=True)
            idx_path = Path(os.environ.get("LOCALAPPDATA", "")) / \
                "Microsoft" / "Outlook" / "Offline Address Books"
            if idx_path.exists():
                shutil.rmtree(idx_path, ignore_errors=True)
                self._off_log(f"    🗑 {idx_path.name}", util=True)
            self._off_log("✅ Xong — mở Outlook để rebuild tự động", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _olk_rebuild_index(self):
        """Rebuild Windows Search Index cho Outlook."""
        def task():
            self._off_log("🔁 Rebuild Search Index …", util=True)
            # Dừng và reset Windows Search
            cmds = [
                ("Stop wsearch",   "net stop wsearch",  20),
                ("Delete catalog", r'del /f /s /q "%ProgramData%\Microsoft\Search\Data\Applications\Windows\Windows.edb" 2>nul', 15),
                ("Start wsearch",  "net start wsearch", 20),
            ]
            for label, cmd, timeout in cmds:
                self._off_log(f"  ▷ {label} …", util=True)
                rc, out = run_cmd(cmd, timeout=timeout)
                self._off_log(f"  ◁ rc={rc}", util=True)
            self._off_log("✅ Index đang rebuild (có thể mất 10-30 phút)", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Excel handlers ────────────────────────────────────────────

    def _xl_repair_file(self):
        """Mở file Excel ở chế độ Open and Repair."""
        path = self._xl_path_var.get().strip()
        if not path or not Path(path).exists():
            messagebox.showwarning("Lỗi", "Chưa chọn file Excel (.xlsx/.xlsm/.xls)!"); return
        def task():
            self._off_log(f"🔧 Repair Excel: {Path(path).name} …", util=True)
            ps = f"""
$excel = New-Object -ComObject Excel.Application
$excel.Visible = $False
$excel.DisplayAlerts = $False
Try {{
    $wb = $excel.Workbooks.Open("{path}", 0, $False, 5, "", "", $True,
        [Microsoft.Office.Interop.Excel.XlPlatform]::xlWindows, "", $False, $False, 0, $True)
    $repaired = "{path}".Replace(".", "_repaired.")
    $wb.SaveAs($repaired)
    $wb.Close($False)
    Write-Host "Repaired: $repaired"
}} Catch {{
    Write-Host "Error: $_"
}} Finally {{
    $excel.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel) | Out-Null
}}
"""
            rc, out = run_ps(ps, timeout=120)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
            if rc != 0 or not out.strip():
                self._off_log("  💡 Thử thủ công: Mở Excel → File → Open → Chọn file → Open and Repair", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_remove_sheet_password(self):
        """
        Gỡ Sheet Protection password trên từng worksheet.

        Phân biệt rõ 2 loại password Excel:
          • Workbook password (mã hoá file, cần biết pass mới mở được)
            → Tool này KHÔNG crack được — thông báo rõ cho user.
          • Sheet Protection password (khoá sửa nội dung sheet)
            → Gỡ được nếu biết pass hoặc pass rỗng.

        Engine: PowerShell COM (Excel.Application) — yêu cầu Excel đã cài.
        Fallback: openpyxl (nếu Excel chưa cài, chỉ hỗ trợ .xlsx/.xlsm).
        """
        path = self._xl_path_var.get().strip()
        if not path or not Path(path).exists():
            messagebox.showwarning("Lỗi", "Chưa chọn file Excel!"); return

        ext = Path(path).suffix.lower()
        if ext not in (".xlsx", ".xlsm", ".xls", ".xlsb"):
            messagebox.showwarning("Lỗi", f"Định dạng không hỗ trợ: {ext}"); return

        # Hỏi pass TRƯỚC khi spawn thread (simpledialog phải chạy trên main thread)
        pwd = tk.simpledialog.askstring(
            "Password Sheet Protection",
            "Nhập password bảo vệ SHEET (để trống nếu pass rỗng):\n\n"
            "⚠ Nếu file bị mã hoá bằng Workbook Password,\n"
            "   tool này sẽ báo lỗi — cần nhập pass đúng để mở file.",
            parent=self.root)
        if pwd is None:          # user nhấn Cancel
            return
        pwd = pwd.strip()

        def task():
            self._off_log(f"🔓 Gỡ Sheet Protection: {Path(path).name} …", util=True)
            ps_path = path.replace("\\", "\\\\").replace('"', '\\"')
            ps_pwd  = pwd.replace('"', '""')

            # ── Thử COM Interop (Excel đã cài) ─────────────────
            ps = f"""
$excel = New-Object -ComObject Excel.Application -EA Stop
$excel.Visible = $False
$excel.DisplayAlerts = $False
$openOk = $False
Try {{
    # Workbook password: tham số Password (tham số thứ 5)
    $wb = $excel.Workbooks.Open("{ps_path}", 0, $False, 5, "{ps_pwd}")
    $openOk = $True
    $unprotected = 0; $skipped = 0
    foreach ($ws in $wb.Worksheets) {{
        Try {{
            $ws.Unprotect("{ps_pwd}")
            Write-Host "OK: $($ws.Name)"
            $unprotected++
        }} Catch {{
            Write-Host "SKIP (wrong pass): $($ws.Name)"
            $skipped++
        }}
    }}
    $wb.Save(); $wb.Close($False)
    Write-Host "RESULT: $unprotected unprotected, $skipped skipped"
}} Catch {{
    if (-not $openOk) {{
        Write-Host "OPEN_FAIL: $_"
    }} else {{
        Write-Host "SAVE_FAIL: $_"
    }}
}} Finally {{
    $excel.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel) | Out-Null
    [GC]::Collect()
}}
"""
            rc, out = run_ps(ps, timeout=90)
            lines = [l.strip() for l in (out or "").splitlines() if l.strip()]

            # Phân tích output
            com_available = not any("cannot be loaded" in l.lower() or
                                    "not recognized" in l.lower() or
                                    rc == 127
                                    for l in lines)
            open_fail     = any(l.startswith("OPEN_FAIL:") for l in lines)
            result_line   = next((l for l in lines if l.startswith("RESULT:")), None)

            for line in lines:
                if line.startswith("OK:"):
                    self._off_log(f"  ✅ Unprotected: {line[3:].strip()}", util=True)
                elif line.startswith("SKIP"):
                    self._off_log(f"  ⚠ Bỏ qua (sai pass?): {line}", util=True)
                elif line.startswith("RESULT:"):
                    self._off_log(f"  📊 {line[7:].strip()}", util=True)
                elif line.startswith("OPEN_FAIL:"):
                    err = line[10:].strip()
                    if "password" in err.lower() or "0x800A03EC" in err:
                        self._off_log("  ❌ File được mã hoá bằng Workbook Password!", util=True)
                        self._off_log("     → Nhập đúng Workbook Password ở ô pass và thử lại.", util=True)
                    else:
                        self._off_log(f"  ❌ Không mở được file: {err}", util=True)
                elif line.startswith("SAVE_FAIL:"):
                    self._off_log(f"  ❌ Lỗi lưu: {line[10:].strip()}", util=True)
                else:
                    self._off_log(f"  {line}", util=True)

            # ── Fallback openpyxl nếu Excel COM không khả dụng ─
            if not com_available or (not open_fail and not result_line
                                     and ext in (".xlsx", ".xlsm")):
                self._off_log("  ℹ Excel COM không khả dụng — thử openpyxl fallback …", util=True)
                try:
                    import openpyxl  # type: ignore
                    wb2 = openpyxl.load_workbook(path)
                    count = 0
                    for ws in wb2.worksheets:
                        if ws.protection and ws.protection.sheet:
                            ws.protection.sheet = False
                            # Không set password=None — openpyxl sẽ raise TypeError
                            # Chỉ cần sheet=False là đủ để disable protection khi lưu lại
                            count += 1
                            self._off_log(f"  ✅ (openpyxl) Unprotected: {ws.title}", util=True)
                    if count:
                        wb2.save(path)
                        self._off_log(f"  📊 openpyxl: {count} sheet(s) unprotected & saved.", util=True)
                    else:
                        self._off_log("  ℹ openpyxl: Không có sheet nào đang bị khoá.", util=True)
                except ImportError:
                    self._off_log("  ⚠ openpyxl chưa cài: pip install openpyxl", util=True)
                except Exception as e_xl:
                    err_s = str(e_xl)
                    if "encrypted" in err_s.lower() or "password" in err_s.lower():
                        self._off_log("  ❌ File có Workbook Password — openpyxl không thể mở.", util=True)
                        self._off_log("     → Cần mở bằng Excel, nhập pass, rồi lưu lại trước.", util=True)
                    else:
                        self._off_log(f"  ❌ openpyxl lỗi: {e_xl}", util=True)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_clean_xlstart(self):
        """Xóa file rác trong thư mục XLSTART gây Excel chạy chậm/lỗi."""
        def task():
            self._off_log("🧹 Xóa XLSTART …", util=True)
            xlstart_paths = [
                Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Excel" / "XLSTART",
                Path(r"C:\Program Files\Microsoft Office\root\Office16\XLSTART"),
                Path(r"C:\Program Files (x86)\Microsoft Office\root\Office16\XLSTART"),
            ]
            total = 0
            for p in xlstart_paths:
                if not p.exists(): continue
                files = list(p.iterdir())
                for f in files:
                    if f.is_file() and f.name.lower() not in ("personal.xlsb",):
                        try:
                            sz = f.stat().st_size
                            f.unlink()
                            total += sz
                            self._off_log(f"  🗑 {f.name} ({fmt_size(sz)})", util=True)
                        except Exception as e:
                            self._off_log(f"  ⚠ {f.name}: {e}", util=True)
            if total == 0:
                self._off_log("  ✅ XLSTART sạch", util=True)
            else:
                self._off_log(f"✅ Đã xóa {fmt_size(total)}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_clean_names(self):
        """Xóa Named Ranges rác (thường gây file Excel phình to)."""
        path = self._xl_path_var.get().strip()
        if not path or not Path(path).exists():
            messagebox.showwarning("Lỗi", "Chưa chọn file Excel!"); return
        def task():
            self._off_log(f"📋 Xóa Named Ranges thừa: {Path(path).name} …", util=True)
            ps = f"""
$excel = New-Object -ComObject Excel.Application
$excel.Visible = $False; $excel.DisplayAlerts = $False
Try {{
    $wb = $excel.Workbooks.Open("{path}")
    $removed = 0
    $names = @($wb.Names)  # snapshot
    foreach ($n in $names) {{
        if ($n.RefersTo -match '#REF!' -or $n.Name -match '^_') {{
            Write-Host "Remove: $($n.Name)"
            $n.Delete(); $removed++
        }}
    }}
    $wb.Save(); $wb.Close($False)
    Write-Host "Removed $removed broken/temp named ranges"
}} Catch {{ Write-Host "Error: $_"
}} Finally {{ $excel.Quit() }}
"""
            rc, out = run_ps(ps, timeout=60)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_set_calculation(self):
        """Đặt chế độ Calculation cho Excel qua registry."""
        mode_map = {"Automatic": 1, "Manual": 3, "AutomaticExceptTables": 2}
        mode = self._xl_calc_var.get()
        val  = mode_map.get(mode, 1)
        def task():
            self._off_log(f"⚙ Set Calculation Mode = {mode} …", util=True)
            base = r"HKCU\Software\Microsoft\Office\16.0\Excel\Options"
            run_cmd(f'reg add "{base}" /v Calculation /t REG_DWORD /d {val} /f', timeout=10)
            self._off_log(f"  ✅ Calculation = {mode} ({val})", util=True)
            self._off_log("  💡 Khởi động lại Excel để có hiệu lực", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_set_sheet_count(self):
        """Đặt số lượng sheet mặc định khi tạo workbook mới."""
        try:
            n = int(self._xl_sheet_count_var.get())
        except ValueError:
            n = 3
        def task():
            self._off_log(f"⚙ Set Default Sheet Count = {n} …", util=True)
            base = r"HKCU\Software\Microsoft\Office\16.0\Excel\Options"
            run_cmd(f'reg add "{base}" /v DefSheets /t REG_DWORD /d {n} /f', timeout=10)
            self._off_log(f"  ✅ DefSheets = {n}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_clear_cache(self):
        """Xóa Excel temp cache trong %TEMP%."""
        def task():
            self._off_log("🗑 Xóa Excel temp cache …", util=True)
            temp = Path(os.environ.get("TEMP", ""))
            xl_patterns = ["Excel*.tmp", "~$*.xlsx", "~$*.xlsm", "~$*.xls"]
            deleted = 0
            for pat in xl_patterns:
                for f in temp.glob(pat):
                    try:
                        f.unlink(); deleted += 1
                    except Exception:
                        pass
            # Xóa thư mục cache Excel
            xl_cache = Path(os.environ.get("LOCALAPPDATA", "")) / \
                "Microsoft" / "Office" / "16.0" / "Excel"
            if xl_cache.exists():
                for sub in xl_cache.iterdir():
                    if sub.is_dir() and "cache" in sub.name.lower():
                        shutil.rmtree(sub, ignore_errors=True)
                        self._off_log(f"  🗑 {sub.name}", util=True)
            self._off_log(f"✅ Đã xóa {deleted} file temp Excel", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _xl_reset_settings(self):
        """Reset Excel user settings về mặc định qua registry."""
        if not messagebox.askyesno("Xác nhận",
                "Reset toàn bộ Excel settings về mặc định?\n"
                "(Không xóa file, không gỡ Excel)\nTiếp tục?"): return
        def task():
            self._off_log("🔄 Reset Excel Settings …", util=True)
            ps = r"""
$key = 'HKCU:\Software\Microsoft\Office\16.0\Excel'
if (Test-Path $key) {
    Remove-Item "$key\Options" -Recurse -Force -EA SilentlyContinue
    Remove-Item "$key\Recent Files" -Recurse -Force -EA SilentlyContinue
    Write-Host "Excel options reset done."
} else { Write-Host "Key not found." }
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
            self._off_log("✅ Reset xong — khởi động lại Excel", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Các handler chung ─────────────────────────────────────────

    def _off_open_xlstart(self):
        """Mở thư mục XLSTART trong Explorer."""
        path = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Excel" / "XLSTART"
        path.mkdir(parents=True, exist_ok=True)
        try: os.startfile(str(path))
        except Exception as e:
            self._off_log(f"❌ Không mở được: {e}")

    def _off_open_roaming(self):
        """Mở AppData\\Roaming\\Microsoft trong Explorer."""
        path = Path(os.environ.get("APPDATA", "")) / "Microsoft"
        try: os.startfile(str(path))
        except Exception as e:
            self._off_log(f"❌ {e}")

    def _off_check_macro_security(self):
        """Kiểm tra cài đặt Macro Security trong Office."""
        def task():
            self._off_log("🛡 Kiểm tra Macro Security …", util=True)
            ps = r"""
$apps = @('Word','Excel','PowerPoint')
foreach ($app in $apps) {
    $key = "HKCU:\Software\Microsoft\Office\16.0\$app\Security"
    if (Test-Path $key) {
        $level = (Get-ItemProperty $key -EA SilentlyContinue).VBAWarnings
        $desc = switch ($level) {
            1 {"EnableAll (⚠ NGUY HIỂM — macro không hỏi)"}
            2 {"DisableWithUI (⚡ Hỏi trước khi chạy)"}
            3 {"DisableAll (🔒 Tắt hết — an toàn nhất)"}
            4 {"DisableExceptSigned (🛡 Chỉ chạy macro có chữ ký)"}
            default {"NotSet (mặc định — tương đương DisableWithUI)"}
        }
        Write-Host "$app  VBAWarnings=$level  →  $desc"
    }
}
"""
            rc, out = run_ps(ps, timeout=15)
            for line in (out or "").splitlines():
                if line.strip(): self._off_log(f"  {line}", util=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _off_apply_all(self):
        """Chạy cả hai: Apply Word setup + Apply Security/Perf."""
        self._apply_office_setup()
        self._off_apply_security_perf()



    def _apply_office_setup(self):
        self.log(self.log_off, "📝 Bắt đầu thiết lập Office...")
        threading.Thread(target=self._office_worker, daemon=True).start()

    def _office_worker(self):
        do_normal   = self._off_normal_var.get()
        do_protview = self._off_protview_var.get()
        do_startscr = self._off_startscr_var.get()
        do_new_doc  = self._off_new_doc_var.get()
        do_show     = self._off_show_after_var.get()
        do_unit_cm  = getattr(self, "_off_unit_cm_var",  tk.BooleanVar(value=True)).get()
        do_spell    = getattr(self, "_off_spell_var",    tk.BooleanVar(value=True)).get()
        do_grammar  = getattr(self, "_off_grammar_var",  tk.BooleanVar(value=True)).get()

        if do_protview:
            self.log(self.log_off, "🔒 Tắt Protected View (registry)...")
            for app in ("Word", "Excel", "PowerPoint"):
                for ver in ("16.0", "15.0", "14.0"):
                    base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Security\\ProtectedView"
                    for val in ("DisableAttachmentsInPV", "DisableInternetFilesInPV",
                                "DisableUnsafeLocationsInPV"):
                        run_cmd(f'reg add "{base}" /v {val} /t REG_DWORD /d 1 /f', timeout=10)
            self.log(self.log_off, "  ✅ Protected View đã tắt")

        if do_startscr:
            self.log(self.log_off, "🖥 Tắt StartScreen (registry)...")
            for app in ("Word", "Excel", "PowerPoint"):
                for ver in ("16.0", "15.0", "14.0"):
                    base = f"HKCU\\Software\\Microsoft\\Office\\{ver}\\{app}\\Options"
                    run_cmd(f'reg add "{base}" /v DisableBootToOfficeStart /t REG_DWORD /d 1 /f', timeout=10)
            self.log(self.log_off, "  ✅ StartScreen đã tắt")

        vbs = self._build_office_vbs(do_normal, do_new_doc, do_show,
                                      do_unit_cm, do_spell, do_grammar)
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(suffix=".vbs")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(vbs)
            self.log(self.log_off, "⚙  Đang chạy VBScript thiết lập Word/Excel/PPT...")
            _, out = run_cmd(f'cscript //NoLogo "{tmp}"', timeout=60)
            for line in (out.splitlines() if out else []):
                self.log(self.log_off, f"  {line}")
            self.log(self.log_off, "✅ Thiết lập Office hoàn tất!")
            self.root.after(0, lambda: messagebox.showinfo(
                "Hoàn tất", "✅ Thiết lập Office xong!\nMở lại Word/Excel/PPT để thấy hiệu lực."))
        except Exception as e:
            self.log(self.log_off, f"❌ Lỗi: {e}")
        finally:
            if tmp and os.path.exists(tmp):
                try: os.remove(tmp)
                except OSError: pass

    def _build_office_vbs(self, do_normal: bool, do_new_doc: bool, do_show: bool,
                          do_unit_cm: bool = True, do_spell: bool = True,
                          do_grammar: bool = True) -> str:
        unit_line   = ('    wdApp.Options.MeasurementUnit = 1\n'
                       '    WScript.Echo "Word: Da doi don vi sang CM"') if do_unit_cm else ""
        spell_lines = ""
        if do_spell or do_grammar:
            spell_lines = (
                "    wdApp.Options.CheckSpellingAsYouType = False\n"
                "    wdApp.Options.CheckGrammarAsYouType = False\n"
                "    wdApp.Options.CheckGrammarWithSpelling = False\n"
                '    WScript.Echo "Word: Da tat chinh ta/ngu phap"'
            )
        normal_block = (
            "    Dim tplPath\n"
            "    tplPath = wdApp.Options.DefaultFilePath(1) & \"\\\\Normal.dotm\"\n"
            "    wdApp.NormalTemplate.SaveAs(tplPath)\n"
            '    WScript.Echo "Word: Da luu Normal.dotm"'
        ) if do_normal else '    WScript.Echo "Word: Bo qua Normal.dotm"'

        return (
            "' ── WORD ─────────────────────────────────────────────\n"
            "On Error Resume Next\n"
            "Dim wdApp\n"
            'Set wdApp = CreateObject("Word.Application")\n'
            "If Err.Number = 0 Then\n"
            "    wdApp.Visible = False\n"
            "    wdApp.Options.DefaultOpenFormat = 0\n"
            "    wdApp.Options.AutoFormatReplaceQuotes = False\n"
            + (unit_line + "\n" if unit_line else "")
            + (spell_lines + "\n" if spell_lines else "")
            + "    Dim wdDoc\n"
            '    Set wdDoc = wdApp.Documents.Add()\n'
            "    With wdDoc.PageSetup\n"
            "        .PaperSize = 9\n"
            "        .TopMargin    = wdApp.CentimetersToPoints(2)\n"
            "        .BottomMargin = wdApp.CentimetersToPoints(2)\n"
            "        .LeftMargin   = wdApp.CentimetersToPoints(3)\n"
            "        .RightMargin  = wdApp.CentimetersToPoints(1.5)\n"
            "    End With\n"
            '    With wdDoc.Styles("Normal").Font\n'
            '        .Name = "Times New Roman"\n'
            "        .Size = 14\n"
            "    End With\n"
            '    With wdDoc.Styles("Normal").ParagraphFormat\n'
            "        .LineSpacingRule = 1\n"
            "        .LineSpacing = wdApp.LinesToPoints(1.15)\n"
            "        .SpaceAfter = 0\n"
            "    End With\n"
            + normal_block + "\n"
            + "    wdDoc.Close False\n"
            '    WScript.Echo "Word: Cau hinh xong (A4, Times 14, le 3-1.5-2-2)"\n'
            "    wdApp.Quit\n"
            "Else\n"
            '    WScript.Echo "Word: Khong tim thay (bo qua)"\n'
            "End If\n"
            "Err.Clear\n"
        )

    # ─────────────────── DRIVE/USER HELPERS ──────────────────────

    def _list_drives(self) -> list[str]:
        seen, drives = set(), []
        for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            p = f"{c}:\\"
            if os.path.exists(p) and p not in seen:
                seen.add(p); drives.append(p)
        return drives

    def _list_users(self, users_dir: Path) -> list[str]:
        if not users_dir.exists(): return []
        try:
            return sorted(
                (p.name for p in users_dir.iterdir()
                 if p.is_dir()
                 and p.name not in IGNORE_USERS
                 and not p.name.lower().startswith("default")),
                key=str.lower)
        except Exception:
            return []

    def _refresh_drives(self):
        all_d = self._list_drives()
        win_d = [d for d in all_d if (Path(d) / "Windows" / "System32").exists()]
        vals  = win_d or all_d
        self.src_status_var.set("✅ Ổ có Windows" if win_d else "⚠ Tất cả ổ")
        if hasattr(self, "drive_combo"):
            self.drive_combo["values"] = vals
        if self.win_drive_var.get() not in vals:
            self.win_drive_var.set(vals[0] if vals else "")

    def _refresh_win_users(self):
        users = self._list_users(sys_drive() / "Users")
        if hasattr(self, "restore_user_combo"):
            self.restore_user_combo["values"] = users
        if users and not self.restore_user_var.get().strip():
            self.restore_user_var.set(users[0])

    def _init_source(self):
        if self._is_winpe:
            self._refresh_drives()
        else:
            cur = Path(os.environ.get("USERPROFILE") or str(Path.home()))
            self.custom_src_var.set(str(cur))
            self._apply_src_home(cur)

    def _init_target(self):
        if self._is_winpe:
            self.items_target = []
            self.target_home_var.set("(WinPE: chọn thủ công)")
            return
        self._refresh_win_users()
        cur = Path(os.environ.get("USERPROFILE") or str(Path.home()))
        if (sys_drive() / "Users") in cur.parents:
            self.restore_user_var.set(cur.name)
        if self.restore_user_var.get().strip():
            self._on_restore_user_change()
        else:
            self._apply_tgt_home(cur)

    def _on_drive_change(self, auto=False):
        drive = self.win_drive_var.get().strip()
        if not drive:
            self.items_source = []; return
        users = self._list_users(Path(drive) / "Users")
        if hasattr(self, "user_combo"):
            self.user_combo["values"] = users
        if users:
            self.user_var.set(users[0]); self._on_user_change()
            if auto and hasattr(self, "log_bak"):
                self.log(self.log_bak, f"🧭 Auto: {drive} / {users[0]}")
        else:
            self.user_var.set(""); self.items_source = []

    def _on_user_change(self):
        drive = self.win_drive_var.get().strip()
        user  = self.user_var.get().strip()
        if drive and user:
            self._apply_src_home(Path(drive) / "Users" / user)

    def _on_restore_user_change(self):
        user = self.restore_user_var.get().strip()
        if user:
            self._apply_tgt_home(sys_drive() / "Users" / user)

    def _browse_src(self):
        p = filedialog.askdirectory(title="Chọn Source")
        if p: self.custom_src_var.set(p)

    def _apply_custom_src(self):
        p = self.custom_src_var.get().strip()
        if not p: messagebox.showwarning("Lỗi", "Chưa chọn!"); return
        h = Path(p)
        if not h.exists(): messagebox.showwarning("Lỗi", "Không tồn tại!"); return
        self._apply_src_home(h)

    def _apply_src_home(self, home: Path):
        self.source_home_var.set(str(home))
        self.items_source = build_items(home)

    def _browse_tgt(self):
        p = filedialog.askdirectory(title="Chọn Target")
        if p: self.custom_tgt_var.set(p)

    def _apply_custom_tgt(self):
        p = self.custom_tgt_var.get().strip()
        if not p: messagebox.showwarning("Lỗi", "Chưa chọn!"); return
        h = Path(p)
        if not h.exists(): messagebox.showwarning("Lỗi", "Không tồn tại!"); return
        self._apply_tgt_home(h)

    def _apply_tgt_home(self, home: Path):
        self.target_home_var.set(str(home))
        self.items_target = build_items(home)

    def _browse(self, var: tk.StringVar):
        p = filedialog.askdirectory()
        if p: var.set(p)

    def _browse_file(self, var: tk.StringVar, default_name: str):
        p = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All", "*.*")],
            initialfile=default_name)
        if p: var.set(p)

    @staticmethod
    def _sanitize(name: str) -> str:
        """[MAINT] Dùng re.sub() — ngắn gọn và rõ ràng hơn vòng lặp ký tự."""
        return re.sub(r'[\\/:*?"<>|]', "_", name).strip().rstrip(". ").strip()


