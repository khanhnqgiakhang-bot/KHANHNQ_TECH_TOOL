from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, winreg, queue, subprocess, urllib.request, ctypes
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
from khanh_tool.services import printer_share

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



class PrinterMixin:
    """Mixin — methods được inject vào TechTool."""

    def _print_require_admin(self, action: str = "thao tác này") -> bool:
        """Chặn thao tác cần quyền admin để tránh lỗi im lặng."""
        if is_admin():
            return True
        msg = f"Cần chạy tool bằng quyền Administrator để {action}."
        try:
            self._print_log(f"  ❌ {msg}")
        except Exception:
            pass
        messagebox.showwarning("Cần quyền Admin", msg)
        return False

    def _print_ps_quote(self, name: str) -> str:
        """Escape cho chuỗi nhúng trong PowerShell single-quoted string."""
        return (name or "").replace("'", "''")

    def _print_safe_name(self, name: str) -> str:
        # Allow common printer chars but block command metacharacters
        return re.sub(r'[\\^&|<>;"\'`]' , '_', (name or "").strip()).strip(". ")


    def _build_printer_tab(self, tab, bot=None):
        """
        Tab 🖨 SỬA MÁY IN v5.13 — layout 2 cột:
          Trái : Chẩn đoán tự động + Lỗi phổ biến (8 lỗi mã hex)
          Phải : Lỗi kết nối mạng + Tiện ích + Công cụ Windows + Cài driver
        """
        f, bot = self._scrollable(tab, bot)
        px = self._px
        from khanh_tool.ui.widgets_lib.list_detail import ListDetail

        self._print_status_var = tk.StringVar(
            value="Chưa chẩn đoán — nhấn [🔍 Chẩn đoán] để quét")

        def _head(h):
            self._btn(h, "📋 Liệt kê máy in", self._print_list_printers, side=tk.RIGHT)
            self._btn(h, "🔍 Chẩn đoán tự động", self._print_diagnose, accent=True, side=tk.RIGHT)

        ld = ListDetail(self, f, "Máy in",
                        "Sửa lỗi in theo mã lỗi hoặc triệu chứng, quản lý spooler và driver",
                        log_color="#fbbf24", header_extra=_head)
        self.log_print = ld.log
        tk.Label(ld.header.winfo_children()[0], textvariable=self._print_status_var,
                 bg=C["panel"], fg=C["warning"], font=self._fd,
                 wraplength=px(560), justify=tk.LEFT).pack(anchor="w")
        R = lambda box: self._row(box, pady=px(4))

        FIXES = [
            # (mã lỗi, màu badge, mô tả ngắn, mô tả chi tiết, handler, requires_admin)
            ("0x0000007c",  "#ef4444",
             "RpcAuthnLevel bị chặn",
             "Máy in chia sẻ báo lỗi sau Windows Update. Fix RpcAuthnLevelPrivacyEnabled=0.",
             self._print_fix_7c, True),

            ("0x0000011b",  "#ef4444",
             "RPC Authentication thay đổi",
             "Lỗi sau WU KB5005565+. Fix RpcAuthnLevel + cho phép RPC over NamedPipes/TCP.",
             self._print_fix_11b, True),

            ("0x00000709",  "#ef4444",
             "Cannot set default printer",
             "Không kết nối được máy in chia sẻ hoặc không đặt được máy in mặc định. "
             "Bật RPC qua Named Pipes + restart Spooler (nên chạy trên cả máy chủ lẫn máy trạm). "
             "Nhập tên máy in nếu muốn đặt làm mặc định, để trống nếu chỉ sửa kết nối.",
             self._print_fix_709, True),

            ("0x00000040",  "#f97316",
             "Không thấy máy in trên mạng",
             "File & Printer Sharing bị tắt. Bật firewall rule + Network Discovery.",
             self._print_fix_40, True),

            ("0x00000bc4",  "#ef4444",
             "RPC không tìm thấy endpoint",
             "RPC server không phản hồi. Enable RpcOverTcp + RpcOverNamedPipes.",
             self._print_fix_bc4, True),

            ("0x000006d9",  "#ef4444",
             "Windows Firewall bị dừng",
             "Spooler cần Firewall đang chạy. Khởi động lại MpsSvc.",
             self._print_fix_6d9, True),

            ("0x00000012",  "#ef4444",
             "No printers / port bị mất",
             "Không tìm thấy máy in hoặc port bị mất. Fix RPC + registry ports.",
             self._print_fix_12, True),

            ("0x000003eb",  "#f97316",
             "Operation failed / spooler lỗi",
             "In thất bại, hàng đợi kẹt. Xóa spool + restart spooler + fix registry.",
             self._print_fix_3eb, True),

            ("0x00000771",  "#f97316",
             "Cannot set default (trống list)",
             "Danh sách máy in trống hoặc không đặt mặc định được. Xóa registry Printers.",
             self._print_fix_771, True),

            ("0x000006ba",  "#fbbf24",
             "RPC Server unavailable",
             "RPC service dừng. Khởi động lại RpcSs + RpcEptMapper + Spooler.",
             self._print_fix_6ba, True),

            ("Communication Error", "#fbbf24",
             "Canon LBP 2900/3300 lỗi cổng",
             "Máy in Canon mất kết nối. Reset USB Monitor + xóa spool + restart.",
             self._print_fix_comm, True),

            ("Cannot Connect",  "#fbbf24",
             "Không kết nối được máy in share",
             "7 bước sửa: Firewall, RPC Auth, NamedPipes, TCP, Discovery services.",
             self._print_fix_connect, True),

            ("Driver bị lỗi / in rác",  "#a78bfa",
             "Driver hỏng gây in sai / rác",
             "Gỡ driver cũ hoàn toàn, xóa spool, cài lại driver mới.",
             self._print_fix_driver_corrupt, True),

            ("Máy in offline tự nhiên", "#a78bfa",
             "Online nhưng báo Offline",
             "Xóa cờ UseDefaultOffline + reset port. Không cần gỡ cài lại.",
             self._print_fix_offline, True),

            ("Hàng đợi in bị kẹt",  "#86efac",
             "Lệnh in không chạy, queue đứng",
             "Dừng Spooler, xóa toàn bộ *.spl/*.shd, khởi động lại.",
             self._print_clear_spool, False),

            ("In chậm / mất nhiều thời gian", "#86efac",
             "Spool quá lâu, in mất 2-5 phút",
             "Bật Print directly to printer + tắt EMF spooling cho port máy in.",
             self._print_fix_slow, False),
        ]

        self._print_name_var = tk.StringVar()

        def _name_row(box):
            r = R(box)
            self._label(r, "Tên máy in:")
            self._entry(r, self._print_name_var, width=24)
            self._btn(r, "📋 Lấy danh sách", self._print_fill_names)

        # Cac ban sua can (hoac nhan them) ten may in
        named = (self._print_fix_709, self._print_fix_driver_corrupt, self._print_fix_offline)

        ld.tab("🔴 Lỗi thường gặp")
        for code, _color, short, detail, handler, need_admin in FIXES:
            is_hex = code.startswith("0x")
            box = ld.item("Theo mã lỗi" if is_hex else "Theo triệu chứng",
                          short if is_hex else code,
                          (f"{code} — {detail}" if is_hex else f"{short}. {detail}")
                          + ("\n🔒 Cần quyền Administrator." if need_admin else ""),
                          tag=code if is_hex else "", tag_color="text_dim")
            if handler in named:
                _name_row(box)
            self._btn(R(box), "▶ Sửa ngay", handler, accent=True)
        self._print_share_ui(ld, R)
        box = ld.item("Tất cả", "Sửa tổng hợp (All-in-One)",
                      "Chạy lần lượt các bản sửa phổ biến: RPC, firewall, spooler, registry. "
                      "Dùng khi không rõ mã lỗi.", tag="khuyến nghị", tag_color="success")
        r = R(box)
        self._btn(r, "🔄 Fix All-in-One", self._print_fix_all, accent=True)
        self._btn(r, "🖨 In Test Page", self._print_test_page)

        ld.tab("🔄 Spooler")
        for title, cmd, tip in [
            ("Khởi động lại Spooler", self._print_restart_spooler, "Dừng và khởi động lại dịch vụ Print Spooler."),
            ("Xoá hàng đợi in", self._print_clear_spool, "Dừng spooler → xoá *.spl / *.shd → chạy lại. Lệnh in đang chờ sẽ mất."),
            ("Reset USB Monitor", self._print_reset_usb, "Xoá registry USB Monitor — sửa lỗi mất cổng USB."),
            ("Xem hàng đợi", self._print_show_queue, "Danh sách lệnh in đang chờ."),
            ("Kiểm tra Spooler", self._print_check_spooler, "Trạng thái và cấu hình dịch vụ Spooler."),
        ]:
            self._btn(R(ld.item("Print Spooler", title, tip)), "▶ Chạy", cmd, accent=True)

        ld.tab("💿 Driver")
        for title, cmd, tip, need_name, tag in [
            ("Xoá driver 1 máy in", self._print_remove_one_driver, "Gỡ driver của máy in đã chọn.", True, ""),
            ("Cài lại máy in", self._print_reinstall_printer, "Xoá rồi tự thêm lại máy in theo tên đã nhập.", True, ""),
            ("Cài driver từ INF", self._print_install_inf, "Chọn file .inf để cài driver.", False, ""),
            ("Liệt kê driver", self._print_list_drivers, "Danh sách driver máy in trong DriverStore.", False, ""),
            ("Xoá toàn bộ Driver Store", self._print_clean_all,
             "Xoá TẤT CẢ driver máy in — dùng khi cài lại mãi không được.", False, "không hoàn tác"),
        ]:
            box = ld.item("Driver máy in", title, tip, tag=tag)
            if need_name:
                _name_row(box)
            self._btn(R(box), "▶ Chạy", cmd, accent=True)

        box = ld.item("Tải driver", "Trang driver chính hãng",
                      "Mở trang tải driver của hãng trong trình duyệt.")
        r = R(box)
        for brand, url in [
            ("Canon",  "https://www.canon.com.vn/support/consumer_products/products/printers/"),
            ("HP",     "https://support.hp.com/vn-vi/drivers/printers"),
            ("Epson",  "https://www.epson.com.vn/en/support"),
            ("Brother","https://support.brother.com/g/b/productsearch.aspx"),
        ]:
            self._btn(r, f"🌐 {brand}", lambda u=url: self._print_open_url(u))

        box = ld.item("Công cụ Windows", "Mở công cụ quản lý",
                      "Device Manager, Print Management, Services, Firewall…")
        TOOLS = [
            ("📋 Device Manager",     "devmgmt.msc"),
            ("🖨 Print Management",   "printmanagement.msc"),
            ("⚙ Printer Drivers",     "rundll32 printui.dll,PrintUIEntry /s /t2"),
            ("📁 Devices & Printers", "explorer.exe shell:::{A8A91A66-3A7D-4424-8D24-04E180695C7A}"),
            ("🔧 Services",           "services.msc"),
            ("🔥 Firewall",           "wf.msc"),
        ]
        for i in range(0, len(TOOLS), 3):
            r = R(box)
            for lbl, cmd in TOOLS[i:i + 3]:
                self._btn(r, lbl, lambda c=cmd: self._print_open_tool(c))
        ld.finish()

        # ── Bottom bar ───────────────────────────────────────
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_print))
        self._btn(bot, "🖨 In Test Page", self._print_test_page)
        self._btn(bot, "🔄 Fix All-in-One", self._print_fix_all,
                  accent=True, side=tk.RIGHT)

    # ══════════════════════════════════════════════════════════════
    # PRINTER HELPERS — v5.13
    # ══════════════════════════════════════════════════════════════

    def _print_log(self, msg: str):
        self.log(self.log_print, msg)

    def _print_run(self, cmds: list, done_msg: str = "✅ Hoàn tất!",
                   timeout: int = 60, require_admin: bool = True):
        """Chạy danh sách lệnh tuần tự trong background thread."""
        if require_admin and not self._print_require_admin("chạy lệnh sửa máy in"):
            return
        def _task():
            for c in cmds:
                self._print_log(f"  ▶ {str(c)[:120]}")
                if isinstance(c, (list, tuple)):
                    rc, out = run_cmd_safe(list(c), timeout=timeout)
                else:
                    rc, out = run_cmd(c, timeout=timeout)
                for line in (out or "").splitlines()[:8]:
                    if line.strip():
                        self._print_log(f"    {line.strip()}")
                if rc != 0:
                    self._print_log(f"    ⚠ rc={rc}")
            self._print_log(done_msg)
        if hasattr(self, "tq"):
            self.tq.submit("general", _task)
        else:
            threading.Thread(target=_task, daemon=True).start()

    # ── Chẩn đoán tự động ────────────────────────────────────────

    def _print_diagnose(self):
        """Quét trạng thái hệ thống in — đề xuất fix cụ thể."""
        def task():
            self._print_log("=" * 56)
            self._print_log("🔍 CHẨN ĐOÁN HỆ THỐNG IN …")
            issues: list[str] = []

            # 1. Spooler service
            rc_sp, sp_out = run_cmd("sc query Spooler", timeout=10)
            spooler_running = "RUNNING" in (sp_out or "").upper()
            if not spooler_running:
                self._print_log("  ❌ Print Spooler KHÔNG CHẠY!")
                issues.append("Spooler dừng → nhấn [🔄 Restart Spooler]")
            else:
                self._print_log("  ✅ Print Spooler đang chạy")

            # 2. Đếm máy in
            rc_p, p_out = run_ps(
                "Get-Printer | Select-Object Name,PrinterStatus | Format-Table -AutoSize | Out-String",
                timeout=15)
            printers = [l.strip() for l in (p_out or "").splitlines()
                        if l.strip() and not l.strip().startswith("Name") and "---" not in l]
            self._print_log(f"  📋 Số máy in: {len(printers)}")
            if not printers:
                issues.append("Không có máy in nào → cài driver hoặc add printer")
            else:
                for p in printers[:8]:
                    self._print_log(f"    • {p}")
                bad = [p for p in printers if "PendingDeletion" in p or "Error" in p]
                for p in bad:
                    name = p.split("  ")[0].strip()
                    issues.append(f"Máy in '{name}' lỗi / đang chờ xoá → xoá hàng đợi in để Windows gỡ xong")

            # 3. Hàng đợi kẹt
            spool_dir = r"C:\Windows\System32\spool\PRINTERS"
            try:
                stuck = list(Path(spool_dir).glob("*.spl"))
                if stuck:
                    self._print_log(f"  ⚠ {len(stuck)} file kẹt trong spool queue!")
                    issues.append(f"{len(stuck)} lệnh in kẹt → tab Spooler › Xoá hàng đợi in (hoặc Fix All-in-One)")
                else:
                    self._print_log("  ✅ Hàng đợi trống")
            except Exception:
                pass

            # 4. RpcAuthnLevelPrivacyEnabled
            try:
                import winreg
                with winreg.OpenKey(
                        winreg.HKEY_LOCAL_MACHINE,
                        r"SYSTEM\CurrentControlSet\Control\Print") as k:
                    val = winreg.QueryValueEx(k, "RpcAuthnLevelPrivacyEnabled")[0]
                if val != 0:
                    self._print_log(f"  ⚠ RpcAuthnLevelPrivacyEnabled={val} (nên=0)")
                    issues.append("RpcAuthnLevel bị chặn → có thể gây 0x7c / 0x11b")
                else:
                    self._print_log("  ✅ RpcAuthnLevelPrivacyEnabled=0 (OK)")
            except Exception:
                self._print_log("  ⚠ Không đọc được RpcAuthnLevel registry")

            # 5. Firewall — nhóm "File and Printer Sharing" (theo ID, không phụ thuộc ngôn ngữ)
            st = self._print_fw_sharing_state()
            if st is None:
                self._print_log("  ⚠ Không đọc được trạng thái firewall")
            elif st[1] and st[0] == st[1]:
                self._print_log(f"  ✅ File & Printer Sharing firewall OK ({st[0]}/{st[1]} rule)")
            else:
                self._print_log(f"  ⚠ File & Printer Sharing firewall: chỉ {st[0]}/{st[1]} rule inbound đang bật")
                issues.append("Firewall chặn share printer → nhấn Fix 0x40")

            # 6. RPC services
            for svc in ("RpcSs", "RpcEptMapper"):
                rc_r, r_out = run_cmd(f"sc query {svc}", timeout=5)
                running = "RUNNING" in (r_out or "").upper()
                self._print_log(
                    f"  {'✅' if running else '❌'} {svc}: {'Running' if running else 'STOPPED'}")
                if not running:
                    issues.append(f"{svc} không chạy → gây 0x6ba")

            # 7. USB Monitor registry
            rc_usb, _ = run_cmd(
                r'reg query "HKLM\SYSTEM\CurrentControlSet\Control\Print\Monitors\USB Monitor"',
                timeout=5)
            if rc_usb == 0:
                self._print_log("  ℹ USB Monitor registry tồn tại")

            # 8. Admin check
            admin = is_admin()
            if not admin:
                self._print_log("  ⚠ Không có quyền Admin — một số fix sẽ thất bại!")
                issues.append("Thiếu Admin → chạy lại tool với quyền Admin")
            self._print_log("─" * 56)
            if issues:
                self._print_log(f"⚠ Phát hiện {len(issues)} vấn đề:")
                for iss in issues:
                    self._print_log(f"  → {iss}")
                base = f"⚠ {len(issues)} vấn đề — xem log"
            else:
                self._print_log("✅ Hệ thống in có vẻ ổn!")
                base = "✅ Hệ thống in OK"
            summary = (("✅ Admin" if admin else "⚠️ Không có quyền Admin — nút sửa bị chặn") + " | " + base)
            self.root.after(0, lambda s=summary: self._print_status_var.set(s))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_list_printers(self):
        """Liệt kê tất cả máy in + trạng thái bằng PowerShell."""
        def task():
            self._print_log("─" * 56)
            self._print_log("📋 Danh sách máy in:")
            ps = r"""
Get-Printer | ForEach-Object {
    $def  = if ($_.Default)    {"⭐ Default"} else {""}
    $shr  = if ($_.Shared)     {"🔗 Shared"}  else {""}
    $stat = $_.PrinterStatus
    Write-Output "  🖨 $($_.Name)  [$stat]  port=$($_.PortName)  $def $shr"
}
"""
            rc, out = run_ps(ps, timeout=15)
            if rc == 0 and (out or "").strip():
                for line in out.splitlines():
                    if line.strip():
                        self._print_log(line)
            else:
                # Fallback: net print hoặc reg query
                rc2, out2 = run_cmd(
                    r'reg query "HKLM\SYSTEM\CurrentControlSet\Control\Print\Printers"',
                    timeout=15)
                lines = [l.strip() for l in (out2 or "").splitlines()
                         if l.strip() and l.strip().startswith("HKEY") and "Printers\\" in l]
                if lines:
                    for line in lines[:10]:
                        name = line.rsplit("\\", 1)[-1]
                        self._print_log(f"  • {name}")
                else:
                    self._print_log("  ❌ Không lấy được danh sách máy in")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fill_names(self):
        """Lấy danh sách máy in bằng PowerShell, điền tên đầu tiên vào ô."""
        def task():
            rc, out = run_ps(
                "Get-Printer | Select-Object -ExpandProperty Name", timeout=12)
            # Fallback: đọc từ registry nếu PS không có
            if rc != 0 or not (out or "").strip():
                rc2, out2 = run_cmd(
                    r'reg query "HKLM\SYSTEM\CurrentControlSet\Control\Print\Printers"',
                    timeout=10)
                names = [l.strip().rsplit("\\", 1)[-1]
                         for l in (out2 or "").splitlines()
                         if l.strip().startswith("HKEY") and "Printers\\" in l]
            else:
                names = [l.strip() for l in (out or "").splitlines()
                         if l.strip()]

            # Lọc bỏ dòng lỗi wmic
            names = [n for n in names
                     if not any(bad in n.lower()
                                for bad in ("error", "description", "generic failure",
                                            "node", "admin-"))]
            if names:
                self.root.after(0, lambda: self._print_name_var.set(names[0]))
                self._print_log(f"📋 Máy in tìm thấy: {', '.join(names[:6])}")
                if len(names) > 6:
                    self._print_log(f"    ... và {len(names)-6} máy in khác")
            else:
                self._print_log("⚠ Không tìm thấy máy in — cài driver hoặc Add Printer trước")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Spooler utilities ─────────────────────────────────────────

    def _print_restart_spooler(self):
        if not self._print_require_admin("restart Print Spooler"):
            return
        self._print_log("🔄 Restart Print Spooler …")
        def task():
            self._print_spooler_restart_safe()
            self._print_log("✅ Spooler đã restart!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_clear_spool(self):
        if not self._print_require_admin("xóa hàng đợi in"):
            return
        self._print_log("🗑 Xóa hàng đợi in …")
        def task():
            removed = self._print_purge_spool()
            self._print_log(f"  ✅ Đã xóa {removed} file spool")
            self._print_spooler_restart_safe()
            self._print_log("✅ Hoàn tất xóa hàng đợi in!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_reset_usb(self):
        """Reset USB Monitor registry — bỏ qua nếu key không tồn tại."""
        if not self._print_require_admin("reset USB Monitor registry"):
            return
        self._print_log("🔌 Reset USB Monitor …")
        def task():
            run_cmd("sc stop Spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            time.sleep(1)
            self._print_purge_usb_ports()
            self._print_spooler_restart_safe(task_log=True)
            self._print_log("  ℹ️ Nếu là Canon USB, rút/cắm lại cáp USB sau khi reset.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # Chạy khi Spooler đã DỪNG (nếu không, Spooler ghi lại port từ bộ nhớ).
    # Port USBxxx không nằm ở USB Monitor mà ở interface GUID_DEVINTERFACE_USBPRINT
    # trong DeviceClasses + devnode USBPRINT\... "ma" (thiết bị đã rút).
    # Bỏ qua port đang được máy in đã cài sử dụng và thiết bị đang cắm.
    _PS_PURGE_USB_PORTS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$used = @{}
Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Print\Printers' | ForEach-Object {
  $p = (Get-ItemProperty $_.PSPath).Port
  if ($p) { $p -split ',' | ForEach-Object { $t = $_.Trim().ToUpper(); if ($t) { $used[$t] = 1 } } }
}
Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Print\Monitors\USB Monitor' | ForEach-Object {
  try { Remove-Item $_.PSPath -Recurse -Force -ErrorAction Stop; 'MON|' + $_.PSChildName } catch { 'MONFAIL|' + $_.PSChildName }
}
$present = @{}
$all = @(Get-PnpDevice | Where-Object { $_.InstanceId -like 'USBPRINT\*' })
$all | Where-Object { $_.Present } | ForEach-Object { $present[$_.InstanceId.ToUpper()] = 1 }
$dc = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceClasses\{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'
Get-ChildItem $dc | ForEach-Object {
  $k = $_
  $pn = (Get-ItemProperty (Join-Path $k.PSPath '#\Device Parameters')).'Port Name'
  $inst = [string](Get-ItemProperty $k.PSPath).DeviceInstance
  if (-not $pn) { return }
  if ($used[$pn.ToUpper()]) { 'USED|' + $pn; return }
  if ($inst -and $present[$inst.ToUpper()]) { 'LIVE|' + $pn; return }
  try { Remove-Item $k.PSPath -Recurse -Force -ErrorAction Stop; 'DEL|' + $pn } catch { 'FAIL|' + $pn }
}
$all | Where-Object { -not $_.Present } | ForEach-Object {
  $null = pnputil.exe /remove-device $_.InstanceId
  if ($LASTEXITCODE -eq 0) { 'DEV|' + $_.FriendlyName } else { 'DEVFAIL|' + $_.InstanceId }
}
"""

    def _print_purge_usb_ports(self):
        """Xóa port USB máy in không dùng (yêu cầu Spooler đã dừng)."""
        _, out = run_ps(self._PS_PURGE_USB_PORTS, timeout=120)
        labels = {
            "MON": "✅ Xóa USB Monitor\\{}", "MONFAIL": "⚠ Không xóa được USB Monitor\\{}",
            "DEL": "✅ Xóa port {}", "FAIL": "⚠ Không xóa được port {} (thiếu quyền?)",
            "USED": "ℹ️ Giữ port {} (đang được máy in sử dụng)",
            "LIVE": "ℹ️ Giữ port {} (thiết bị đang cắm)",
            "DEV": "✅ Gỡ thiết bị USB ma: {}", "DEVFAIL": "⚠ Không gỡ được thiết bị {}",
        }
        deleted = 0
        for line in (out or "").splitlines():
            tag, sep, val = line.strip().partition("|")
            if sep and tag in labels:
                deleted += tag == "DEL"
                self._print_log("  " + labels[tag].format(val))
        self._print_log(f"  🔌 Đã xóa {deleted} port USB")
        return deleted

    # ── Firewall "File and Printer Sharing" ─────────────────────────
    # Dùng ID tài nguyên của nhóm thay vì tên hiển thị: tên bị dịch theo
    # ngôn ngữ Windows và không có rule nào tên đúng "File and Printer Sharing"
    # (rule thật là "File and Printer Sharing (SMB-In)", …).
    _FW_GROUP_FPS = "@FirewallAPI.dll,-28502"   # File and Printer Sharing
    _FW_GROUP_ND  = "@FirewallAPI.dll,-32752"   # Network Discovery

    def _print_fw_sharing_state(self):
        """(số rule inbound đang bật, tổng số rule inbound) của nhóm chia sẻ máy in; None nếu không đọc được."""
        _, out = run_ps(
            f"$r = @(Get-NetFirewallRule -Group '{self._FW_GROUP_FPS}' -Direction Inbound "
            "-ErrorAction SilentlyContinue); "
            "\"$(@($r | Where-Object Enabled -eq 'True').Count)/$($r.Count)\"", timeout=20)
        for line in (out or "").splitlines():
            a, sep, b = line.strip().partition("/")
            if sep and a.isdigit() and b.isdigit():
                return int(a), int(b)
        return None

    def _print_enable_sharing_fw(self, discovery: bool = True) -> bool:
        """Bật nhóm rule chia sẻ máy in (+ Network Discovery), rồi đọc lại để xác nhận."""
        groups = [self._FW_GROUP_FPS] + ([self._FW_GROUP_ND] if discovery else [])
        for g in groups:
            run_ps(f"Enable-NetFirewallRule -Group '{g}' -ErrorAction SilentlyContinue", timeout=30)
        st = self._print_fw_sharing_state()
        if st is None:
            # PowerShell không dùng được → thử netsh theo tên tiếng Anh
            run_cmd_safe(["netsh","advfirewall","firewall","set","rule","group=File and Printer Sharing","new","enable=Yes"], timeout=20)
            if discovery:
                run_cmd_safe(["netsh","advfirewall","firewall","set","rule","group=Network Discovery","new","enable=Yes"], timeout=20)
            self._print_log("  ⚠ Không xác nhận được trạng thái firewall (PowerShell lỗi)")
            return False
        on, total = st
        ok = total > 0 and on == total
        self._print_log(f"  {'✅' if ok else '⚠'} File & Printer Sharing firewall: {on}/{total} rule inbound đang bật")
        return ok

    def _print_purge_spool(self) -> int:
        """Dừng Spooler và xoá file trong spool\\PRINTERS. Trả về số file đã xoá (Spooler để dừng)."""
        run_cmd("sc config Spooler start= auto", timeout=10)
        run_cmd("sc stop Spooler", timeout=20)
        run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
        time.sleep(1)
        spool_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "spool" / "PRINTERS"
        removed = 0
        try:
            for fpath in spool_dir.glob("*"):
                try:
                    fpath.unlink()
                    removed += 1
                except Exception as e:
                    self._print_log(f"  ⚠ Không xóa được {fpath.name}: {e}")
        except Exception as e:
            self._print_log(f"  ⚠ Lỗi xóa spool: {e}")
        return removed

    def _print_spooler_restart_safe(self, task_log: bool = False):
        """
        Restart Spooler an toàn:
        - Nếu disabled → enable trước
        - Nếu đang chạy → stop rồi start
        - Nếu đã dừng → start thẳng
        """
        log = self._print_log
        rc_q, q_out = run_cmd("sc query Spooler", timeout=10)
        q_out = (q_out or "").upper()
        run_cmd("sc config Spooler start= auto", timeout=10)
        if "RUNNING" in q_out:
            run_cmd("sc stop Spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            time.sleep(1)
        rc_s, s_out = run_cmd("sc start Spooler", timeout=25)
        if rc_s in (0, 1056):
            log("  ✅ Spooler đang chạy")
        else:
            log(f"  ⚠ Spooler start rc={rc_s}: {(s_out or '').strip()[:120]}")

    def _print_show_queue(self):
        """Hiển thị hàng đợi in hiện tại."""
        def task():
            self._print_log("─" * 52)
            self._print_log("📊 Hàng đợi in hiện tại:")
            spool = Path(r"C:\Windows\System32\spool\PRINTERS")
            try:
                files = list(spool.iterdir())
                if not files:
                    self._print_log("  ✅ Hàng đợi trống")
                else:
                    for fp in sorted(files):
                        size = fp.stat().st_size
                        self._print_log(f"  📄 {fp.name}  ({fmt_size(size)})")
                    self._print_log(f"  Tổng: {len(files)} file")
            except Exception as e:
                self._print_log(f"  ❌ Lỗi: {e}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_check_spooler(self):
        """Xem trạng thái Spooler service chi tiết."""
        def task():
            self._print_log("─" * 52)
            self._print_log("🔍 Kiểm tra Print Spooler:")
            rc, out = run_cmd("sc qc Spooler", timeout=10)
            for line in (out or "").splitlines():
                if line.strip():
                    self._print_log(f"  {line.strip()}")
            rc2, out2 = run_cmd("sc query Spooler", timeout=10)
            for line in (out2 or "").splitlines():
                if line.strip():
                    self._print_log(f"  {line.strip()}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Error fix handlers ────────────────────────────────────────

    def _print_fix_7c(self):
        if not self._print_require_admin("sửa lỗi 0x0000007c"):
            return
        self._print_log("🔧 Fix 0x0000007c — RpcAuthnLevelPrivacyEnabled …")
        def task():
            run_cmd_safe(["reg","add",r"HKLM\SYSTEM\CurrentControlSet\Control\Print","/v","RpcAuthnLevelPrivacyEnabled","/t","REG_DWORD","/d","0","/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("  ⚠ Lưu ý: giảm mức bảo mật RPC in; chỉ dùng trong mạng tin cậy.")
            self._print_log("✅ Fix 0x0000007c xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_11b(self):
        if not self._print_require_admin("sửa lỗi 0x0000011b"):
            return
        self._print_log("🔧 Fix 0x0000011b — RPC Authentication …")
        def task():
            base = r"HKLM\SYSTEM\CurrentControlSet\Control\Print"
            pol = r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC"
            run_cmd_safe(["reg","add",base,"/v","RpcAuthnLevelPrivacyEnabled","/t","REG_DWORD","/d","0","/f"], timeout=10)
            run_cmd_safe(["reg","add",pol,"/v","RpcOverNamedPipes","/t","REG_DWORD","/d","1","/f"], timeout=10)
            run_cmd_safe(["reg","add",pol,"/v","RpcOverTcp","/t","REG_DWORD","/d","1","/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("  ⚠ Lưu ý: workaround giảm bảo mật RPC; cân nhắc cập nhật máy in/share theo hướng dẫn Microsoft.")
            self._print_log("✅ Fix 0x0000011b xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    # ── Them may in chia se qua Local Port ────────────────────────

    def _print_share_ui(self, ld, R):
        self._share_host_var = tk.StringVar()
        self._share_name_var = tk.StringVar()
        self._share_driver_var = tk.StringVar()
        self._share_label_var = tk.StringVar()
        self._share_infs: dict = {}      # {ten driver: file .inf}, chi doc/ghi tren main thread

        box = ld.item("Máy in chia sẻ", "Thêm máy in chia sẻ (Local Port)",
                      "Dùng khi vẫn bị 0x00000709 / 0x0000011b, hoặc Local Port báo "
                      "'The parameter is incorrect'. Chạy trên máy trạm: tự tạo port, cài driver, "
                      "thêm máy in, tắt bidirectional.\n🔒 Cần quyền Administrator.",
                      tag="khuyến nghị", tag_color="success")
        r = R(box)
        self._label(r, "1. IP/tên máy chủ:")
        self._entry(r, self._share_host_var, width=18)
        self._btn(r, "🔍 Quét máy in", self._print_share_scan)
        r = R(box)
        self._label(r, "2. Tên chia sẻ:")
        self._share_combo = ttk.Combobox(r, textvariable=self._share_name_var, width=28)
        self._share_combo.pack(side=tk.LEFT, padx=self._px(4))
        r = R(box)
        self._label(r, "3. Driver:")
        self._share_drv_combo = ttk.Combobox(r, textvariable=self._share_driver_var, width=28, state="readonly")
        self._share_drv_combo.pack(side=tk.LEFT, padx=self._px(4))
        self._btn(r, "📁 Thư mục driver", self._print_share_pick_folder)
        self._btn(r, "📋 Đã cài", self._print_share_installed)
        r = R(box)
        self._label(r, "4. Tên hiển thị (tùy chọn):")
        self._entry(r, self._share_label_var, width=24)
        self._btn(R(box), "▶ Thêm máy in", self._print_share_add, accent=True)

    def _print_share_set_drivers(self, found: dict):
        """Nap danh sach driver vao combobox (main thread)."""
        names = sorted(found, key=str.lower)
        self._share_infs = dict(found)
        self._share_drv_combo.configure(values=names)
        # Chi tu chon khi khong the nham; con lai de nguoi dung chon dung model
        self._share_driver_var.set(names[0] if len(names) == 1 else "")
        if names:
            self._print_log(f"  ✅ {len(names)} driver: {', '.join(names[:6])}" + (" …" if len(names) > 6 else ""))
            if len(names) > 1:
                self._print_log("  ℹ Chọn đúng model máy in ở ô Driver (ưu tiên bản không có chữ XPS)")
        else:
            self._print_log("  ⚠ Không thấy driver máy in phù hợp (cần thư mục đã giải nén, có file .inf)")

    def _print_share_scan(self):
        try:
            host = printer_share.parse_host(self._share_host_var.get())
        except ValueError as e:
            self._print_log(f"  ⚠ {e}")
            return
        self._print_log(f"🔍 Quét máy in chia sẻ trên {host} …")

        def task():
            try:
                shares = printer_share.list_print_shares(host)
            except OSError as e:
                self._print_log(f"  ❌ {e}")
                return

            def ui():
                self._share_combo.configure(values=shares)
                self._share_name_var.set(shares[0] if len(shares) == 1 else "")
            self.root.after(0, ui)
            self._print_log(f"  ✅ Tìm thấy: {', '.join(shares)}" if shares
                            else "  ⚠ Kết nối được nhưng máy chủ chưa chia sẻ máy in nào")
        self.tq.submit("general", task)

    def _print_share_pick_folder(self):
        folder = filedialog.askdirectory(title="Chọn thư mục driver đã giải nén")
        if not folder:
            return
        self._print_log(f"📁 Tìm driver trong {folder} …")

        def task():
            found = printer_share.scan_driver_folder(folder)
            self.root.after(0, lambda: self._print_share_set_drivers(found))
        self.tq.submit("general", task)

    def _print_share_installed(self):
        self._print_log("📋 Driver máy in đã cài:")

        def task():
            _, out = run_ps("Get-PrinterDriver | Select-Object -ExpandProperty Name", timeout=30)
            found = {l.strip(): "" for l in (out or "").splitlines() if l.strip()}
            self.root.after(0, lambda: self._print_share_set_drivers(found))
        self.tq.submit("general", task)

    def _print_share_add(self):
        if not self._print_require_admin("thêm máy in chia sẻ"):
            return
        try:
            host = printer_share.parse_host(self._share_host_var.get())
            share = self._share_name_var.get().strip()
            unc = printer_share.make_unc(host, share)
        except ValueError as e:
            self._print_log(f"  ⚠ {e}")
            return
        driver = self._share_driver_var.get().strip()
        if not driver:
            self._print_log("  ⚠ Chọn driver ở bước 3 trước!")
            return
        inf = self._share_infs.get(driver, "")
        label = self._print_safe_name(self._share_label_var.get()) or f"{share} ({host})"
        self._print_log(f"🖨 Thêm máy in {unc} …")

        def task():
            try:
                shares = printer_share.list_print_shares(host)
                if share.lower() not in [s.lower() for s in shares]:
                    self._print_log(f"  ❌ Máy chủ không có máy in chia sẻ '{share}'. Đang có: {', '.join(shares) or 'không có'}")
                    return
                created = printer_share.add_local_port(unc)
            except OSError as e:
                self._print_log(f"  ❌ {e}")
                return
            self._print_log(f"  ✅ Port {'đã tạo' if created else 'đã có sẵn'}: {unc}")
            if created:
                self._print_spooler_restart_safe()
            if inf:
                rc, out = run_cmd_safe(["pnputil", "/add-driver", inf, "/install"], timeout=180)
                self._print_log(f"  ℹ Nạp driver {Path(inf).name} (rc={rc})")
                if rc not in (0, 259, 3010):
                    for l in (out or "").splitlines()[-4:]:
                        if l.strip():
                            self._print_log(f"    {l.strip()}")
            _, out = run_ps(printer_share.add_printer_script(unc, driver, label), timeout=120)
            lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
            if not lines or lines[-1] != "OK":
                for l in lines[:6] or ["PowerShell không trả kết quả"]:
                    self._print_log(f"    {l[:200]}")
                self._print_log("❌ Chưa thêm được máy in — xem lỗi ở trên. Có thể sửa rồi bấm lại.")
                return
            for l in lines[:-1]:
                self._print_log(f"  ⚠ {l[:200]}")
            self.root.after(0, lambda: self._print_name_var.set(label))
            self._print_log(f"✅ Đã thêm '{label}' — bấm [🖨 In Test Page] để in thử!")
        self.tq.submit("general", task)

    def _print_default_ps(self, name: str) -> str:
        """Script đặt máy in mặc định; dòng cuối in ra OK / NOTFOUND / FAIL."""
        return f"""
$n = '{self._print_ps_quote(name)}'
$p = $null
for ($i = 0; $i -lt 10 -and -not $p; $i++) {{
  if ($i) {{ Start-Sleep -Seconds 1 }}
  $p = Get-CimInstance Win32_Printer -EA SilentlyContinue | Where-Object {{ $_.Name -eq $n }} | Select-Object -First 1
}}
if (-not $p) {{ 'NOTFOUND'; exit 0 }}
try {{ Invoke-CimMethod -InputObject $p -MethodName SetDefaultPrinter -EA Stop | Out-Null }} catch {{ $_.Exception.Message }}
$d = Get-CimInstance Win32_Printer -EA SilentlyContinue | Where-Object {{ $_.Default }} | Select-Object -First 1
if ($d -and $d.Name -eq $n) {{ 'OK' }} else {{ 'FAIL' }}
"""

    def _print_set_default(self, name: str) -> str:
        """Đặt máy in mặc định, trả về OK / NOTFOUND / FAIL."""
        _, out = run_ps(self._print_default_ps(name), timeout=60)
        lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
        status = lines[-1] if lines and lines[-1] in ("OK", "NOTFOUND") else "FAIL"
        if status == "FAIL":
            for l in lines:
                if l != "FAIL":
                    self._print_log(f"    {l[:200]}")
        return status

    def _print_fix_709(self):
        """0x709: RPC Named Pipes cho máy in chia sẻ + (nếu có tên) đặt máy in mặc định."""
        if not self._print_require_admin("sửa lỗi 0x00000709"):
            return
        # Giu nguyen dau \\ cua may in mang (\\MAY\MayIn), khong qua _print_safe_name
        name = self._print_name_var.get().strip()
        self._print_log("🔧 Fix 0x00000709 — RPC máy in chia sẻ + máy in mặc định …")

        def task():
            ok = True

            def _reg(args, label):
                nonlocal ok
                rc, _ = run_cmd_safe(["reg", "add", *args, "/f"], timeout=10)
                ok = ok and rc == 0
                self._print_log(f"  {'✅' if rc == 0 else '⚠'} {label} (rc={rc})")

            pol = r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC"
            win = r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\Windows"
            # May tram ket noi qua Named Pipes; may chu nghe ca Named Pipes lan TCP (0x7)
            _reg([pol, "/v", "RpcUseNamedPipeProtocol", "/t", "REG_DWORD", "/d", "1"],
                 "Máy trạm: kết nối qua Named Pipes")
            _reg([pol, "/v", "RpcProtocols", "/t", "REG_DWORD", "/d", "7"],
                 "Máy chủ: nhận Named Pipes + TCP")
            _reg([win, "/v", "LegacyDefaultPrinterMode", "/t", "REG_DWORD", "/d", "1"],
                 "Tắt Windows tự quản lý máy in mặc định")
            self._print_spooler_restart_safe()

            if name:
                status = self._print_set_default(name)
                if status == "FAIL":
                    self._print_log("  ↻ Xóa giá trị máy in mặc định cũ rồi thử lại …")
                    run_cmd_safe(["reg", "delete", win, "/v", "Device", "/f"], timeout=10)
                    status = self._print_set_default(name)
                if status == "OK":
                    self._print_log(f"  ✅ Máy in mặc định: {name}")
                elif status == "NOTFOUND":
                    ok = False
                    self._print_log(f"  ❌ Không thấy máy in '{name}' — bấm [📋 Lấy danh sách] để lấy đúng tên")
                else:
                    ok = False
                    self._print_log(f"  ❌ Chưa đặt được '{name}' làm mặc định")
            else:
                self._print_log("  ℹ Không nhập tên máy in — bỏ qua bước đặt mặc định")

            self._print_log("  ℹ Máy in chia sẻ: chạy bản sửa này trên cả máy chủ cắm máy in, rồi kết nối lại.")
            if ok:
                self._print_log("✅ Fix 0x00000709 xong — thử lại!")
            else:
                self._print_log("⚠ Fix 0x00000709 chưa hoàn tất — xem các dòng lỗi ở trên.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_40(self):
        if not self._print_require_admin("sửa lỗi 0x00000040"):
            return
        self._print_log("🔧 Fix 0x00000040 — Bật File & Printer Sharing …")
        def task():
            self._print_enable_sharing_fw(discovery=True)
            run_cmd_safe(["reg","add",r"HKLM\SYSTEM\CurrentControlSet\Control\Print","/v","RpcAuthnLevelPrivacyEnabled","/t","REG_DWORD","/d","0","/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x00000040 xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_bc4(self):
        if not self._print_require_admin("sửa lỗi 0x00000bc4"):
            return
        self._print_log("🔧 Fix 0x00000bc4 — RPC Endpoint …")
        def task():
            pol = r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC"
            run_cmd_safe(["reg","add",pol,"/v","RpcOverTcp","/t","REG_DWORD","/d","1","/f"], timeout=10)
            run_cmd_safe(["reg","add",pol,"/v","RpcOverNamedPipes","/t","REG_DWORD","/d","1","/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x00000bc4 xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_6d9(self):
        if not self._print_require_admin("sửa lỗi 0x000006d9"):
            return
        self._print_log("🔧 Fix 0x000006d9 — Windows Firewall service …")
        def task():
            run_cmd_safe(["sc","config","MpsSvc","start=","auto"], timeout=10)
            rc, _ = run_cmd_safe(["sc","start","MpsSvc"], timeout=20)
            self._print_log("  ✅ MpsSvc started" if rc in (0,1056) else f"  ⚠ MpsSvc rc={rc} (có thể bị policy chặn)")
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x000006d9 xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_12(self):
        if not self._print_require_admin("sửa lỗi 0x00000012"):
            return
        self._print_log("🔧 Fix 0x00000012 — No Printers / port bị mất …")
        def task():
            run_cmd_safe(["reg", "add", r"HKLM\SYSTEM\CurrentControlSet\Control\Print", "/v", "RpcAuthnLevelPrivacyEnabled", "/t", "REG_DWORD", "/d", "0", "/f"], timeout=10)
            run_cmd_safe(["reg", "add", r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC", "/v", "RpcOverTcp", "/t", "REG_DWORD", "/d", "1", "/f"], timeout=10)
            run_cmd_safe(["reg", "add", r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC", "/v", "RpcOverNamedPipes", "/t", "REG_DWORD", "/d", "1", "/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x00000012 xong — thử in lại!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_3eb(self):
        if not self._print_require_admin("sửa lỗi 0x000003eb"):
            return
        if not messagebox.askyesno("Cảnh báo", "Fix 0x000003eb sẽ xóa hàng đợi in và reset registry Printers (có thể mất máy in đã cài).\nĐã tự backup registry trước khi xóa.\n\nTiếp tục?"):
            return
        self._print_log("🔧 Fix 0x000003eb — Xóa spool + reset registry …")
        def task():
            bak = Path(os.environ.get("TEMP", ".")) / f"print_reg_{int(time.time())}.reg"
            run_cmd_safe(["reg", "export", r"HKLM\SYSTEM\CurrentControlSet\Control\Print\Printers", str(bak), "/y"], timeout=30)
            self._print_log(f"  📦 Backup registry: {bak}")
            run_cmd("sc stop Spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            time.sleep(1)
            spool_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "spool" / "PRINTERS"
            for fpath in spool_dir.glob("*"):
                try: fpath.unlink()
                except Exception as e: self._print_log(f"  ⚠ {fpath.name}: {e}")
            run_ps(r"Remove-Item 'HKLM:\SYSTEM\CurrentControlSet\Control\Print\Printers\*' -Recurse -Force -EA SilentlyContinue", timeout=20)
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x000003eb xong — thêm lại máy in nếu cần!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_771(self):
        if not self._print_require_admin("sửa lỗi 0x00000771"):
            return
        if not messagebox.askyesno("Cảnh báo", "Fix 0x00000771 sẽ xóa registry máy in của user hiện tại.\nCần thêm lại máy in sau khi sửa.\n\nTiếp tục?"):
            return
        self._print_log("🔧 Fix 0x00000771 — Cannot set default / danh sách trống …")
        def task():
            run_cmd("sc stop Spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            for key in [r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\Devices",
                        r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\PrinterPorts"]:
                rc,_ = run_cmd_safe(["reg","delete",key,"/f"], timeout=10)
                if rc==0: self._print_log(f"  ✅ Xóa {key}")
            run_cmd_safe(["reg","delete",r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\Windows","/v","Device","/f"], timeout=10)
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x00000771 xong — thêm lại máy in!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_comm(self):
        if not self._print_require_admin("sửa lỗi Communication Error"):
            return
        self._print_log("🔧 Fix Communication Error (Canon USB) …")
        def task():
            run_cmd("sc stop Spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            time.sleep(1)
            self._print_purge_usb_ports()
            spool_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "spool" / "PRINTERS"
            for fpath in spool_dir.glob("*"):
                try: fpath.unlink()
                except Exception: pass
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix Canon Communication Error xong — cắm lại USB rồi in!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_connect(self):
        if not self._print_require_admin("sửa lỗi Cannot Connect"):
            return
        self._print_log("🔧 Fix Cannot Connect — sửa share printer …")
        def task():
            self._print_enable_sharing_fw(discovery=True)
            base = r"HKLM\SYSTEM\CurrentControlSet\Control\Print"
            pol = r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC"
            run_cmd_safe(["reg","add",base,"/v","RpcAuthnLevelPrivacyEnabled","/t","REG_DWORD","/d","0","/f"], timeout=10)
            for v in ("RpcOverNamedPipes","RpcOverTcp","RpcUseNamedPipeProtocol"):
                run_cmd_safe(["reg","add",pol,"/v",v,"/t","REG_DWORD","/d","1","/f"], timeout=10)
            for svc in ("Spooler","RpcSs","FDResPub","FDProv"):
                run_cmd_safe(["sc","config",svc,"start=","auto"], timeout=10)
                run_cmd_safe(["sc","start",svc], timeout=15)
            self._print_spooler_restart_safe()
            self._print_log("  ⚠ Lưu ý: đã bật sharing/firewall rules và giảm RPC privacy cho mạng tin cậy.")
            self._print_log("✅ Fix Cannot Connect xong — thử kết nối lại máy in!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_6ba(self):
        if not self._print_require_admin("sửa lỗi 0x000006ba"):
            return
        self._print_log("🔧 Fix 0x000006ba — RPC Server unavailable …")
        def task():
            for svc in ("RpcSs", "RpcEptMapper"):
                rc_q, out_q = run_cmd_safe(["sc","query",svc], timeout=10)
                if "RUNNING" not in (out_q or "").upper():
                    rc_s, _ = run_cmd_safe(["sc","start",svc], timeout=20)
                    self._print_log(f"  {'✅' if rc_s in (0,1056) else '⚠'} {svc} start rc={rc_s}")
                else:
                    self._print_log(f"  ✅ {svc} đang chạy")
            self._print_spooler_restart_safe()
            self._print_log("✅ Fix 0x000006ba xong — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_fix_driver_corrupt(self):
        """Gỡ driver bị hỏng + xóa spool + hướng dẫn cài lại."""
        if not self._print_require_admin("gỡ driver máy in"):
            return
        self._print_log("🔧 Fix Driver bị lỗi / in rác …")
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            if not name:
                self._print_log("  ⚠ Nhập tên máy in vào ô 'Tên máy in' trước!")
                return
            ps_name = self._print_ps_quote(name)
            # Lấy driver trước khi xóa printer
            _, driver_out = run_ps(f"(Get-Printer -Name '{ps_name}' -EA SilentlyContinue).DriverName", timeout=15)
            driver = (driver_out or "").strip().splitlines()[0].strip() if (driver_out or "").strip() else ""
            self._print_log(f"  Xóa máy in: {name}")
            run_cmd_safe(["printui.exe", "/dl", "/n", name], timeout=30)
            if driver and driver.lower() not in ("drivername", ""):
                self._print_log(f"  Xóa driver: {driver}")
                run_cmd_safe(["printui.exe", "/dd", "/m", driver], timeout=30)
                # Tìm published name oem*.inf để pnputil xóa sạch
                rc_i, inf_out = run_ps(
                    f"Get-WindowsDriver -Online | Where-Object {{$_.OriginalFileName -like '*inf' -and $_.Driver -like '*{self._print_ps_quote(driver.split()[0])}*'}} | Select-Object -ExpandProperty Driver | Sort-Object -Unique",
                    timeout=60)
                for inf in (inf_out or "").splitlines():
                    inf = inf.strip()
                    if re.match(r'^oem\d+\.inf$', inf, re.I):
                        self._print_log(f"  pnputil xóa: {inf}")
                        run_cmd_safe(["pnputil", "/delete-driver", inf, "/uninstall", "/force"], timeout=60)
            run_cmd("sc stop spooler", timeout=20)
            run_cmd("taskkill /f /im spoolsv.exe", timeout=10)
            time.sleep(1)
            spool_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "spool" / "PRINTERS"
            for fpath in spool_dir.glob("*"):
                try: fpath.unlink()
                except Exception: pass
            self._print_spooler_restart_safe()
            self._print_log("✅ Đã gỡ — cài lại driver từ trang hãng hoặc Device Manager!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_offline(self):
        """Sửa máy in báo Offline khi thực ra Online."""
        if not self._print_require_admin("sửa trạng thái offline"):
            return
        self._print_log("🔧 Fix máy in tự báo Offline …")
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            if not name:
                self._print_log("  ⚠ Nhập tên máy in vào ô 'Tên máy in' trước!")
                return
            ps_name = self._print_ps_quote(name)
            ps = f"""
$ErrorActionPreference='SilentlyContinue'
$p = Get-CimInstance Win32_Printer -Filter "Name='{ps_name}'"
if ($p) {{
  Invoke-CimMethod -InputObject $p -MethodName SetPrinterState -Arguments @{{State=0}} | Out-Null
  Set-Printer -Name '{ps_name}' -WorkOffline $false
  Write-Output "OK: $($p.Name) -> Online"
}} else {{
  Write-Output "Không tìm thấy máy in: {name}"
}}
"""
            _, out = run_ps(ps, timeout=20)
            for line in (out or "").splitlines():
                if line.strip(): self._print_log(f"  {line.strip()}")
            run_cmd_safe(["reg", "delete", fr"HKCU\Software\Microsoft\Windows NT\CurrentVersion\PrinterPorts", "/v", name, "/f"], timeout=10)
            self._print_log("✅ Reset trạng thái Offline xong — thử in lại!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_fix_slow(self):
        """Tăng tốc in chậm: bật Print directly to printer."""
        if not self._print_require_admin("đổi cấu hình in"):
            return
        self._print_log("🔧 Fix in chậm — Print directly to printer …")
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            if not name:
                self._print_log("  ⚠ Nhập tên máy in trước!")
                return
            ps_name = self._print_ps_quote(name)
            ps = f"""
$p = Get-CimInstance Win32_Printer -Filter "Name='{ps_name}'"
if ($p) {{
  Set-Printer -Name '{ps_name}' -RenderMode Direct -EA SilentlyContinue
  "Print directly to printer: ON for {name}"
}} else {{ "Không tìm thấy: {name}" }}
"""
            _, out = run_ps(ps, timeout=20)
            for line in (out or "").splitlines():
                if line.strip(): self._print_log(f"  {line.strip()}")
            self._print_log("  ⚠ Lưu ý: chế độ Direct có thể làm app chờ lâu hơn với máy in mạng; bật lại spool nếu cần.")
            self._print_log("✅ Hoàn tất!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _print_remove_one_driver(self):
        """Gỡ driver của máy in đã nhập tên."""
        if not self._print_require_admin("gỡ driver máy in"):
            return
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            if not name:
                self._print_log("⚠ Nhập tên máy in trước!")
                return
            self._print_log(f"🗑 Gỡ driver: {name} …")
            run_cmd_safe(["printui.exe","/dl","/n",name], timeout=30)
            run_cmd_safe(["printui.exe","/dd","/m",name], timeout=30)
            self._print_log("✅ Gỡ xong — restart Spooler hoặc máy nếu cần!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_clean_all(self):
        if not self._print_require_admin("xóa driver máy in trong DriverStore"):
            return
        if not messagebox.askyesno("⚠ Xác nhận",
            "Sẽ xóa driver máy in bên thứ 3 trong DriverStore (pnputil).\n"
            "Dùng khi cài đi cài lại driver vẫn lỗi.\n\nTiếp tục?"):
            return
        self._print_log("🧹 FULL CLEAN Driver Store máy in …")
        def task():
            rc, out = run_cmd_safe(["pnputil","/enum-drivers"], timeout=45)
            current = None
            count = 0
            for line in (out or "").splitlines():
                if "Published Name" in line:
                    current = line.split(":",1)[-1].strip()
                if "Class Name" in line and "Printer" in line and current:
                    self._print_log(f"  Xóa: {current}")
                    run_cmd_safe(["pnputil","/delete-driver",current,"/uninstall","/force"], timeout=60)
                    count += 1
                    current = None
            self._print_log(f"✅ Đã xóa {count} driver máy in. Restart máy để hoàn tất.")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_install_inf(self):
        """Cài driver từ file .inf."""
        if not self._print_require_admin("cài driver .inf"):
            return
        def task():
            inf = ""
            if hasattr(self, '_print_inf_var'):
                inf = (self._print_inf_var.get() or "").strip()
            if not inf:
                self._print_log("  ⚠ Chọn/chỉ định file .inf trước!")
                return
            pth = Path(inf)
            if not pth.exists() or pth.suffix.lower() != '.inf':
                self._print_log(f"  ⚠ File .inf không hợp lệ: {inf}")
                return
            self._print_log(f"🖨 Cài driver: {pth.name}")
            rc, out = run_cmd_safe(["pnputil","/add-driver",str(pth),"/install"], timeout=120)
            for line in (out or "").splitlines()[:10]:
                if line.strip(): self._print_log(f"  {line.strip()}")
            self._print_log("✅ Hoàn tất cài .inf!" if rc == 0 else f"⚠ pnputil rc={rc}")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_reinstall_printer(self):
        """Gỡ và thêm lại máy in đã nhập tên."""
        if not self._print_require_admin("gỡ/cài lại máy in"):
            return
        self._print_log("🖨 Gỡ và thêm lại máy in …")
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            ip = (self._print_ip_var.get() or "").strip() if hasattr(self, '_print_ip_var') else ""
            if not name:
                self._print_log("  ⚠ Nhập tên máy in trước!")
                return
            self._print_log(f"  Gỡ: {name}")
            run_cmd_safe(["printui.exe","/dl","/n",name], timeout=30)
            if ip and re.match(r'^\d{1,3}(\.\d{1,3}){3}$', ip):
                port = f"IP_{ip}"
                ps_name = self._print_ps_quote(name)
                self._print_log(f"  Tạo port TCP/IP: {ip}")
                run_ps(f"Add-PrinterPort -Name '{port}' -PrinterHostAddress '{ip}' -EA SilentlyContinue", timeout=30)
                self._print_log(f"  Thêm lại máy in: {name}")
                run_ps(f"Add-Printer -Name '{ps_name}' -PortName '{port}' -DriverName 'Generic / Text Only' -EA SilentlyContinue", timeout=30)
                self._print_log("  ℹ️ Dùng driver Generic; đổi driver đúng hãng trong Printers & Scanners nếu cần.")
            else:
                self._print_log("  ℹ️ Không có IP hợp lệ — đã gỡ máy in, hãy thêm lại thủ công.")
            self._print_log("✅ Hoàn tất!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_list_drivers(self):
        """Liệt kê driver trong DriverStore."""
        def task():
            self._print_log("─" * 52)
            self._print_log("💿 Danh sách Printer Driver:")
            rc, out = run_cmd("pnputil /enum-drivers", timeout=30)
            current = None
            found   = 0
            for line in (out or "").splitlines():
                line = line.strip()
                if line.lower().startswith("published name"):
                    current = line.split(":", 1)[-1].strip()
                elif line.lower().startswith("class name") and current:
                    if "printer" in line.lower():
                        provider = ""
                        self._print_log(f"  💿 {current}  [{line.split(':',1)[-1].strip()}]")
                        found += 1
                    current = None
            self._print_log(f"  Tổng: {found} printer driver")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Fix All-in-One ────────────────────────────────────────────

    def _print_fix_all(self):
        """Fix tổng hợp: RPC Auth + Firewall + Spooler restart an toàn."""
        if not self._print_require_admin("chạy Fix All-in-One"):
            return
        if not messagebox.askyesno(
                "Fix All-in-One",
                "Sẽ áp dụng các sửa chữa phổ biến:\n"
                "• RpcAuthnLevelPrivacyEnabled = 0 (giảm bảo mật RPC)\n"
                "• RPC over NamedPipes/TCP = 1\n"
                "• Bật File & Printer Sharing firewall\n"
                "• Xoá hàng đợi in kẹt (lệnh in đang chờ sẽ mất)\n"
                "• Restart Spooler\n\n"
                "Không xóa máy in/driver. Tiếp tục?"):
            return
        self._print_log("🔧 FIX ALL-IN-ONE …")
        def task():
            steps = [
                (["reg","add",r"HKLM\SYSTEM\CurrentControlSet\Control\Print","/v","RpcAuthnLevelPrivacyEnabled","/t","REG_DWORD","/d","0","/f"], "RpcAuthnLevelPrivacyEnabled = 0"),
                (["reg","add",r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC","/v","RpcOverNamedPipes","/t","REG_DWORD","/d","1","/f"], "RpcOverNamedPipes = 1"),
                (["reg","add",r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC","/v","RpcOverTcp","/t","REG_DWORD","/d","1","/f"], "RpcOverTcp = 1"),
            ]
            for cmd, label in steps:
                rc, _ = run_cmd_safe(cmd, timeout=20)
                self._print_log(f"  {'✅' if rc == 0 else '⚠'} {label} (rc={rc})")
            self._print_enable_sharing_fw(discovery=False)
            removed = self._print_purge_spool()
            self._print_log(f"  ✅ Xoá {removed} file trong hàng đợi in")
            self._print_spooler_restart_safe()
            self._print_log("  ⚠ Workaround mạng tin cậy; không thay thế bản vá/bảo mật Microsoft.")
            self._print_log("✅ Fix All-in-One hoàn tất — thử in lại!")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_test_page(self):
        """In trang test cho máy in đã chọn/nhập."""
        self._print_log("🖨 In trang test …")
        def task():
            name = self._print_safe_name(self._print_name_var.get())
            if not name:
                self._print_log("  ⚠ Nhập tên máy in trước!")
                return
            ps_name = self._print_ps_quote(name)
            ps = f"""
$p = Get-CimInstance Win32_Printer -Filter "Name='{ps_name}'"
if ($p) {{ $p.PrintTestPage() | Out-Null; 'OK' }} else {{ 'Không tìm thấy máy in' }}
"""
            _, out = run_ps(ps, timeout=30)
            for line in (out or "").splitlines():
                if line.strip(): self._print_log(f"  {line.strip()}")
        if hasattr(self, "tq"): self.tq.submit("general", task)
        else: threading.Thread(target=task, daemon=True).start()

    def _print_open_tool(self, cmd):
        try:
            if isinstance(cmd, str):
                subprocess.Popen(cmd, shell=True, creationflags=CREATE_NO_WINDOW)  # known local tool command
            else:
                subprocess.Popen(list(cmd), creationflags=CREATE_NO_WINDOW)
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))

    def _print_open_url(self, url: str):
        import webbrowser
        webbrowser.open(url)

    # ─────────────────── SOURCE / TARGET SELECTORS ──────────────

