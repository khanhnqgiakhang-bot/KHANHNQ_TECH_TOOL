from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, subprocess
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



class RepairMixin:
    """Mixin — methods được inject vào TechTool thông qua đa kế thừa."""

    def _build_repair_tab(self, tab, bot=None):
        """
        Tab 🔧 SỬA WINDOWS — kiểu danh sách / chi tiết:
          thanh tab ở trên; trái là danh sách mục chia theo nhóm,
          phải là mô tả + nút thao tác của mục đang chọn, nhật ký chung bên dưới.
        Dọn rác / dịch vụ / hồ sơ hiệu năng nằm ở tab Tối ưu, không lặp lại ở đây.
        """
        px = self._px
        f, bot = self._scrollable(tab, bot)
        sys_btns: list = []
        net_btns: list = []

        # ── Mô tả các mục: tab -> [(nhóm, [(tiêu đề, mô tả, hàm dựng nút, nhãn), ...])]
        def B(text, cmd, lst, accent=False, color=None):
            def make(r):
                b = self._btn(r, text, cmd, accent=accent)
                if color:
                    try: b.configure(bg=C[color], fg="#000000" if color == "warning" else "#ffffff")
                    except Exception: pass
                lst.append(b)
            return make

        def entry(label, var, browse=False, width=26):
            def make(r):
                self._label(r, label)
                self._entry(r, var, width=width)
                if browse:
                    self._btn(r, "📁", lambda: self._browse(var))
            return make

        def dns_pickers(r):
            self._label(r, "Preset:")
            ttk.Combobox(r, textvariable=self.dns_preset_var, values=list(DNS_PRESETS.keys()),
                         state="readonly", width=18).pack(side=tk.LEFT, padx=4)
            self._label(r, "Adapter:")
            self.dns_adapter_combo = ttk.Combobox(r, textvariable=self.dns_adapter_var,
                                                  width=18, state="readonly")
            self.dns_adapter_combo.pack(side=tk.LEFT, padx=4)
            net_btns.append(self._btn(r, "🔄", self._net_refresh_adapters))

        S, N = sys_btns, net_btns
        TABS = [
            ("🖥 Hệ thống", [
                ("Sửa tệp hệ thống", [
                    ("Tam Giác Vàng (DISM → SFC)",
                     "Sửa đầy đủ: DISM RestoreHealth lấy tệp gốc từ Windows Update, rồi SFC thay "
                     "tệp hỏng, cuối cùng dọn Component Store. Cần Internet, mất 20-40 phút. "
                     "Nên khởi động lại máy sau khi xong.",
                     [[B("🔺 Chạy Tam Giác Vàng", self._sys_repair_health, S, accent=True)]],
                     "khuyến nghị"),
                    ("Quét tệp hệ thống (SFC)",
                     "Chỉ chạy sfc /scannow — nhanh hơn, không cần Internet. Nếu SFC báo không sửa "
                     "được thì chạy Tam Giác Vàng.",
                     [[B("🔍 Chạy SFC", self._repair_sfc, S, accent=True)]], ""),
                    ("Sửa offline (WinPE)",
                     "Máy không vào được Windows: khởi động từ WinPE/USB cứu hộ, chọn ổ Windows "
                     "và nguồn install.wim để DISM/SFC sửa từ bên ngoài.",
                     [[B("🔧 Mở Sửa Offline", self._sys_repair_offline, S, accent=True)]], ""),
                ]),
                ("Windows Update", [
                    ("Sửa lỗi Windows Update",
                     "Update treo, báo lỗi 0x8024…/0x800f…: dừng dịch vụ, xoá SoftwareDistribution "
                     "và catroot2 rồi khởi động lại. Lịch sử update sẽ bị xoá.",
                     [[B("🛠️ Sửa Windows Update", self._sys_fix_update, S, accent=True),
                       B("▶ Mở Windows Update", self._repair_wu_run, S)]], ""),
                ]),
                ("Sức khoẻ ổ đĩa", [
                    ("Kiểm tra ổ đĩa (Chkdsk)",
                     "Chế độ chỉ đọc quét ngay, không sửa. Lên lịch /F /R sẽ sửa lỗi ở lần khởi "
                     "động sau — có thể mất hàng giờ với ổ lớn.",
                     [[B("🔍 Chkdsk C: (chỉ đọc)", self._disk_chkdsk_ro, S, accent=True),
                       B("⚙ Lên lịch /F /R", self._disk_chkdsk_schedule, S)]], "khởi động lại"),
                    ("Kiểm tra S.M.A.R.T.",
                     "Đọc trạng thái sức khoẻ ổ cứng/SSD do ổ tự báo.",
                     [[B("🩺 Kiểm tra S.M.A.R.T.", self._health_smart, N, accent=True)]], ""),
                    ("Dung lượng & dọn đĩa",
                     "Xem dung lượng các ổ. Deep Cleanmgr mở Disk Cleanup với mọi mục đã chọn sẵn.",
                     [[B("📊 Dung lượng ổ đĩa", self._disk_space, S, accent=True),
                       B("💾 Deep Cleanmgr", self._sys_deep_clean, S)]], ""),
                ]),
                ("Phần cứng & khởi động", [
                    ("Báo cáo pin",
                     "Tạo battery report (dung lượng thiết kế so với hiện tại, chu kỳ sạc).",
                     [[entry("Lưu vào:", self.battery_out_var, browse=True, width=22)],
                      [B("🔋 Tạo báo cáo pin", self._health_battery, N, accent=True)]], ""),
                    ("Ứng dụng khởi động cùng Windows",
                     "Liệt kê và bật/tắt chương trình chạy lúc khởi động — máy khởi động chậm "
                     "thì xem ở đây trước.",
                     [[B("📋 Liệt kê", self._startup_list, S, accent=True),
                       B("🚀 Bật/Tắt", self._startup_manager, S)],
                      [B("⚙ msconfig", lambda: run_cmd("msconfig", timeout=5), S),
                       B("⚙ services.msc", lambda: run_cmd("services.msc", timeout=5), S)]], ""),
                ]),
            ]),
            ("🔑 Kích hoạt", [
                ("Kích hoạt", [
                    ("Kích hoạt Windows & Office",
                     "Dùng MAS (github.com/massgravel/Microsoft-Activation-Scripts).",
                     [[B("⚡ Kích hoạt (MAS)", self._act_mas_activate, S, accent=True)]], ""),
                    ("Trạng thái bản quyền",
                     "Xem trạng thái license hiện tại và key OA3 gắn trong BIOS (máy có bản quyền sẵn).",
                     [[B("📋 Trạng thái License", self._act_status, S, accent=True),
                       B("🔑 Xem key OA3", self._act_get_key, S)]], ""),
                ]),
            ]),
            ("🌐 Mạng", [
                ("Sửa kết nối", [
                    ("Reset mạng (1-Click)",
                     "Reset Winsock, TCP/IP, DNS và xin lại IP. Cần khởi động lại máy.",
                     [[B("⚡ Reset mạng", self._net_reset_all, N, color="warning")]], "khởi động lại"),
                    ("Làm mới IP / DNS",
                     "Xin lại IP từ router và xoá cache DNS — thử trước khi reset mạng.",
                     [[B("🔄 Làm mới IP", self._net_renew_ip, N, accent=True),
                       B("⚡ Flush DNS", self._net_flush_dns, N)]], ""),
                    ("Thông tin mạng",
                     "ipconfig /all, bảng ARP và các kết nối đang mở.",
                     [[B("📄 ipconfig /all", self._net_ipconfig, N, accent=True),
                       B("🗺 ARP", self._net_arp, N), B("🔌 Netstat", self._net_netstat, N)]], ""),
                ]),
                ("Chẩn đoán", [
                    ("Ping / Latency",
                     "Ping nhiều host một lúc (cách nhau bằng dấu phẩy/khoảng trắng).",
                     [[entry("Host(s):", self.net_ping_hosts_var)],
                      [B("📡 Ping tất cả", self._net_ping_multi, N, accent=True),
                       B("📊 Latency", self._net_check_latency, N)]], ""),
                    ("Tracert",
                     "Dò đường đi tới một host để xem rớt ở chặng nào.",
                     [[entry("Host:", self.tracert_host_var, width=24),
                       B("🗺 Tracert", self._net_tracert, N, accent=True)]], ""),
                ]),
                ("Cấu hình", [
                    ("Đổi DNS",
                     "Đặt nhanh DNS Google, hoặc chọn preset và adapter rồi Áp dụng.",
                     [[B("🌐 DNS Google (8.8.8.8)", self._net_set_dns_google, N, accent=True)],
                      [dns_pickers],
                      [B("✅ Áp dụng DNS", self._net_set_dns, N, accent=True),
                       B("📋 Xem adapter", self._net_list_adapters, N)]], ""),
                    ("Firewall",
                     "Tắt tạm để thử lỗi kết nối/chia sẻ máy in — nhớ bật lại.",
                     [[B("🛡 Bật Firewall", self._net_firewall_on, N, color="success"),
                       B("🔓 Tắt Firewall", self._net_firewall_off, N, color="danger")]], "nhớ bật lại"),
                ]),
                ("WiFi", [
                    ("Sao lưu WiFi",
                     "Xuất toàn bộ profile WiFi (kèm mật khẩu) ra thư mục.",
                     [[entry("Thư mục:", self._wifi_path_var, browse=True, width=22)],
                      [B("💾 Backup WiFi", self._backup_wifi, N, accent=True),
                       B("📋 Liệt kê", self._wifi_list_current, N),
                       B("🔑 Xem mật khẩu", self._wifi_show_password, N)]], ""),
                    ("Khôi phục WiFi",
                     "Nhập lại các profile WiFi đã sao lưu.",
                     [[entry("Thư mục:", self._wifi_rst_var, browse=True, width=22)],
                      [B("🔄 Restore WiFi", self._restore_wifi, N, color="success")]], ""),
                ]),
            ]),
        ]

        from khanh_tool.ui.widgets_lib.list_detail import ListDetail
        ld = ListDetail(self, f, "Sửa Windows",
                        "Sửa tệp hệ thống, ổ đĩa, kích hoạt và mạng — sửa Office nằm ở tab Office",
                        log_color="#c084fc")
        for tab_name, groups in TABS:
            ld.tab(tab_name)
            for group, items in groups:
                for title, desc, layout, tag in items:
                    box = ld.item(group, title, desc, tag=tag)
                    for line in layout:
                        r = self._row(box, pady=(px(4), px(4)))
                        for make in line:
                            make(r)
        ld.finish()
        log_w = ld.log
        # Một log chung — các handler cũ vẫn dùng log_sys / log_net / log_net_sys
        self.log_sys = self.log_net = self.log_net_sys = log_w
        self._sys_btns = sys_btns
        self._net_repair_btns = net_btns

        # ── Bottom bar ─────────────────────────────────────────
        self._btn(bot, "🗑 Xóa log", lambda: self._clear_log(log_w))

    # ════════════════════════════════════════════════════════════
    # SYSTEM MAINTENANCE HANDLERS
    # ════════════════════════════════════════════════════════════

    def _sys_run_guarded(self, name: str, fn, btns: list) -> None:
        """
        [v5.17 PRO] Wrapper thread-safe dung TaskQueue:
          - Slot "sys" chi chay 1 task tai 1 thoi diem
          - Spam click = bi tu choi (khong tao nhieu thread)
          - Disable/enable button qua root.after (Tkinter-safe)
        """
        log_w = getattr(self, "log_sys", None)
        if log_w is None:
            fn(); return

        def _disable():
            for b in btns:
                try: b.configure(state="disabled")
                except Exception: pass

        def _enable():
            for b in btns:
                try: b.configure(state="normal")
                except Exception: pass

        def _worker():
            self.root.after(0, _disable)
            self.log(log_w, "=" * 52)
            self.log(log_w, f"[{name}] Dang chay...")
            t0 = time.time()
            try:
                fn(log_w)
            except Exception as e:
                self.log(log_w, f"[{name}] Loi: {e}")
            finally:
                elapsed = time.time() - t0
                self.log(log_w, f"[{name}] Hoan tat ({elapsed:.1f}s)")
                self.log(log_w, "=" * 52)
                self.root.after(0, _enable)

        def _on_busy():
            self.log(log_w, f"[{name}] Dang chay, vui long cho...")

        if hasattr(self, "tq"):
            self.tq.submit("sys", _worker, on_busy=_on_busy)
        else:
            threading.Thread(target=_worker, daemon=True).start()

    def _net_run_guarded(self, name: str, fn, btns: list) -> None:
        log_w = getattr(self, "log_net_sys",
                        getattr(self, "log_net", None))
        if log_w is None:
            fn(); return

        def _disable():
            for b in btns:
                try: b.configure(state="disabled")
                except Exception: pass

        def _enable():
            for b in btns:
                try: b.configure(state="normal")
                except Exception: pass

        def _worker():
            self.root.after(0, _disable)
            self.log(log_w, "=" * 52)
            self.log(log_w, f"[{name}] Dang chay...")
            t0 = time.time()
            try:
                fn(log_w)
            except Exception as e:
                self.log(log_w, f"[{name}] Loi: {e}")
            finally:
                elapsed = time.time() - t0
                self.log(log_w, f"[{name}] Hoan tat ({elapsed:.1f}s)")
                self.log(log_w, "=" * 52)
                self.root.after(0, _enable)

        def _on_busy():
            self.log(log_w, f"[{name}] Dang chay, vui long cho...")

        if hasattr(self, "tq"):
            self.tq.submit("net", _worker, on_busy=_on_busy)
        else:
            threading.Thread(target=_worker, daemon=True).start()

    def _sys_repair_health(self):
        """
        ╔══════════════════════════════════════════════════════╗
        ║  QUY TRÌNH "TAM GIÁC VÀNG" — Phục hồi hệ thống     ║
        ║  Thứ tự KHÔNG được đảo:                             ║
        ║  Bước 1: DISM /RestoreHealth                        ║
        ║          → Tải bản sao sạch từ Windows Update/ISO   ║
        ║            để làm lành kho Component Store          ║
        ║  Bước 2: SFC /scannow                               ║
        ║          → Lấy dữ liệu từ kho sạch (bước 1) để     ║
        ║            vá các file hệ thống bị hỏng             ║
        ║  Bước 3: DISM /StartComponentCleanup                ║
        ║          → Xóa phiên bản cũ, giải phóng dung lượng ║
        ║            (chỉ thực hiện SAU khi 2 bước trên xong) ║
        ╚══════════════════════════════════════════════════════╝
        Mỗi bước log timestamp bắt đầu/kết thúc + returncode.
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần chạy với quyền Administrator!")
                return

            self.log(log_w, "═" * 56)
            self.log(log_w, "🔺 QUY TRÌNH TAM GIÁC VÀNG — Phục hồi hệ thống")
            self.log(log_w, "   Thứ tự: DISM RestoreHealth → SFC → DISM Cleanup")
            self.log(log_w, "   ⚠ Cần kết nối Internet cho Bước 1")
            self.log(log_w, "═" * 56)

            steps = [
                (
                    "Bước 1/3 — DISM /RestoreHealth",
                    "dism /online /cleanup-image /restorehealth",
                    1800,
                    "Tải bản sao sạch từ Windows Update, làm lành Component Store",
                ),
                (
                    "Bước 2/3 — SFC /scannow",
                    "sfc /scannow",
                    900,
                    "Vá file hệ thống bị hỏng từ Component Store đã được làm sạch",
                ),
                (
                    "Bước 3/3 — DISM /StartComponentCleanup",
                    "dism /online /cleanup-image /startcomponentcleanup",
                    600,
                    "Xóa phiên bản cũ, giải phóng dung lượng WinSxS",
                ),
            ]

            overall_ok = True
            for label, cmd, timeout, desc in steps:
                self.log(log_w, "")
                self.log(log_w, f"  ▷ {label}")
                self.log(log_w, f"    📋 {desc}")
                t_start = datetime.now()
                self.log(log_w, f"    🕐 Bắt đầu: {t_start.strftime('%H:%M:%S')}")
                try:
                    rc, out = run_cmd(cmd, timeout=timeout)
                    t_end   = datetime.now()
                    elapsed = (t_end - t_start).seconds
                    for line in (out or "").splitlines():
                        if line.strip():
                            self.log(log_w, f"    {line}")
                    status = "✅ Thành công" if rc == 0 else f"⚠ Có cảnh báo (rc={rc})"
                    if rc not in (0, 1):   # rc=1 = reboot needed (bình thường)
                        overall_ok = False
                    self.log(log_w,
                             f"  ◁ {label}  →  {status}"
                             f"  ({elapsed // 60}p{elapsed % 60:02d}s)")
                except Exception as e:
                    self.log(log_w, f"  ❌ {label}: {e}")
                    overall_ok = False

            self.log(log_w, "")
            self.log(log_w, "═" * 56)
            if overall_ok:
                self.log(log_w, "🏁 Tam Giác Vàng hoàn tất! ✅")
                self.log(log_w, "   💡 Khởi động lại máy để áp dụng đầy đủ.")
                session_record("repair", "Tam Giác Vàng (DISM + SFC)",
                               "success", "Phục hồi Component Store và file hệ thống")
            else:
                self.log(log_w, "🏁 Hoàn tất — có bước báo lỗi, xem log ở trên.")
                self.log(log_w, "   💡 Nếu DISM lỗi: thử dùng /Source:<ISO> hoặc kiểm tra Internet.")
                session_record("repair", "Tam Giác Vàng (DISM + SFC)",
                               "warning", "Một số bước báo lỗi — xem log")
            self.log(log_w, "═" * 56)

        self._sys_run_guarded(
            "Tam Giác Vàng (DISM→SFC→Cleanup)", _work,
            getattr(self, "_sys_btns", []))

    # ── _sys_repair_offline (WinPE) ──────────────────────────────

    def _sys_repair_offline(self):
        """
        ╔═══════════════════════════════════════════════════════════════╗
        ║  SỬA CHỮA OFFLINE — Dành cho WinPE / môi trường phục hồi    ║
        ║                                                               ║
        ║  Khi hệ thống KHÔNG boot được vào Windows bình thường,       ║
        ║  boot bằng USB WinPE rồi chạy tool này để sửa offline.       ║
        ║                                                               ║
        ║  Cơ chế:                                                      ║
        ║  • DISM /Image:<đường_dẫn> /Cleanup-Image /RestoreHealth     ║
        ║    → Sửa Component Store của Windows bị hỏng                 ║
        ║    → Cần /Source chỉ tới install.wim/esd nếu không có mạng  ║
        ║  • SFC /scannow /OFFBOOTDIR /OFFWINDIR                       ║
        ║    → Vá file hệ thống offline từ Component Store đã sạch     ║
        ║                                                               ║
        ║  Lưu ý:                                                       ║
        ║  • /StartComponentCleanup KHÔNG chạy offline được            ║
        ║  • SFC offline KHÔNG cần Internet                            ║
        ║  • Sau khi xong: tháo USB và boot lại vào Windows            ║
        ╚═══════════════════════════════════════════════════════════════╝
        """
        # ── Mở dialog chọn đường dẫn ─────────────────────────────────
        win = tk.Toplevel(self.root)
        win.title("🔧 Sửa chữa Offline (WinPE)")
        win.geometry("680x560")
        win.configure(bg=C["bg"])
        win.grab_set()
        win.resizable(False, False)

        # ── Header ───────────────────────────────────────────────────
        tk.Label(win,
                 text="🔧 Sửa chữa Offline — WinPE / Recovery",
                 bg=C["bg"], fg=C["accent"], font=self._flb).pack(pady=(12, 2))
        tk.Label(win,
                 text="Dùng khi Windows KHÔNG boot được. Boot từ USB WinPE trước.",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).pack()

        f = tk.Frame(win, bg=C["bg"])
        f.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        # ── Row helper ───────────────────────────────────────────────
        def lbl(parent, text, col):
            tk.Label(parent, text=text, bg=C["bg"], fg=C["text"],
                     font=self._fn, anchor=tk.W).grid(
                row=col, column=0, sticky=tk.W, pady=4, padx=(0, 8))

        def entry_browse(parent, var, row_idx, is_file=False):
            ent = tk.Entry(parent, textvariable=var,
                           bg="#1e2440", fg="#ffffff", insertbackground="#ffffff",
                           font=self._fn, width=36, relief=tk.FLAT)
            ent.grid(row=row_idx, column=1, sticky=tk.EW, padx=(0, 4))
            def _browse():
                if is_file:
                    from tkinter import filedialog as _fd
                    p = _fd.askopenfilename(
                        title="Chọn install.wim / install.esd",
                        filetypes=[("WIM/ESD", "*.wim *.esd"), ("Tất cả", "*.*")])
                else:
                    from tkinter import filedialog as _fd
                    p = _fd.askdirectory(title="Chọn thư mục")
                if p:
                    var.set(p)
            tk.Button(parent, text="📁", command=_browse,
                      bg=C["panel"], fg=C["text"], font=self._fn,
                      relief=tk.FLAT, cursor="hand2").grid(
                row=row_idx, column=2, padx=(0, 0))
        f.columnconfigure(1, weight=1)

        # ── Biến UI ──────────────────────────────────────────────────
        # Tự động gợi ý: tìm phân vùng Windows offline
        def _guess_win_drive():
            """Tìm ổ đĩa có \\Windows\\System32\\ntoskrnl.exe (không phải X:)."""
            import string
            for d in string.ascii_uppercase:
                if d == "X":
                    continue
                p = f"{d}:\\Windows\\System32\\ntoskrnl.exe"
                if os.path.exists(p):
                    return f"{d}:\\"
            return "C:\\"

        win_drive_guess = _guess_win_drive()
        v_win_dir  = tk.StringVar(value=f"{win_drive_guess}Windows")
        v_boot_dir = tk.StringVar(value=win_drive_guess)
        v_source   = tk.StringVar(value="")
        v_idx      = tk.StringVar(value="1")
        v_use_src  = tk.BooleanVar(value=False)
        v_run_sfc  = tk.BooleanVar(value=True)
        v_dism     = tk.BooleanVar(value=True)

        # ── Form ─────────────────────────────────────────────────────
        sec1 = tk.LabelFrame(f, text="  📂 Đường dẫn hệ thống  ",
                             bg=C["bg"], fg=C["accent"], font=self._fn,
                             relief=tk.GROOVE, bd=2)
        sec1.pack(fill=tk.X, pady=(4, 8))
        sec1.columnconfigure(1, weight=1)

        lbl(sec1, "Windows dir:", 0)
        entry_browse(sec1, v_win_dir, 0)
        tk.Label(sec1,
                 text="  ví dụ: D:\\Windows  (thư mục Windows của hệ thống bị lỗi)",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).grid(
            row=1, column=0, columnspan=3, sticky=tk.W, padx=4)

        lbl(sec1, "Boot dir:", 2)
        entry_browse(sec1, v_boot_dir, 2)
        tk.Label(sec1,
                 text="  ví dụ: D:\\   (ổ chứa bootloader — thường là ổ chứa Windows)",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).grid(
            row=3, column=0, columnspan=3, sticky=tk.W, padx=4)

        sec2 = tk.LabelFrame(f, text="  💿 Nguồn sửa chữa (tùy chọn)  ",
                             bg=C["bg"], fg=C["accent"], font=self._fn,
                             relief=tk.GROOVE, bd=2)
        sec2.pack(fill=tk.X, pady=(0, 8))
        sec2.columnconfigure(1, weight=1)

        tk.Checkbutton(sec2, text="Dùng /Source (khi không có mạng — chỉ vào file WIM/ESD)",
                       variable=v_use_src,
                       bg=C["bg"], fg=C["text"], selectcolor=C["panel"],
                       font=self._fn, anchor=tk.W).grid(
            row=0, column=0, columnspan=3, sticky=tk.W, padx=4, pady=(4, 0))
        lbl(sec2, "File WIM/ESD:", 1)
        entry_browse(sec2, v_source, 1, is_file=True)
        tk.Label(sec2,
                 text="  ví dụ: E:\\sources\\install.wim  (từ USB cài Win)",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).grid(
            row=2, column=0, columnspan=3, sticky=tk.W, padx=4)
        lbl(sec2, "Index:", 3)
        tk.Entry(sec2, textvariable=v_idx,
                 bg="#1e2440", fg="#ffffff", font=self._fn,
                 width=6, relief=tk.FLAT).grid(row=3, column=1, sticky=tk.W)
        tk.Label(sec2,
                 text="  Index trong WIM (thường là 1). Dùng: dism /Get-WimInfo /WimFile:<path>",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).grid(
            row=4, column=0, columnspan=3, sticky=tk.W, padx=4, pady=(0, 4))

        sec3 = tk.LabelFrame(f, text="  ⚙ Tùy chọn  ",
                             bg=C["bg"], fg=C["accent"], font=self._fn,
                             relief=tk.GROOVE, bd=2)
        sec3.pack(fill=tk.X, pady=(0, 8))
        tk.Checkbutton(sec3, text="Chạy DISM /RestoreHealth offline",
                       variable=v_dism,
                       bg=C["bg"], fg=C["text"], selectcolor=C["panel"],
                       font=self._fn).pack(anchor=tk.W, padx=8, pady=2)
        tk.Checkbutton(sec3,
                       text="Chạy SFC /scannow offline (sau DISM)",
                       variable=v_run_sfc,
                       bg=C["bg"], fg=C["text"], selectcolor=C["panel"],
                       font=self._fn).pack(anchor=tk.W, padx=8, pady=(0, 4))

        # ── Log output ───────────────────────────────────────────────
        log_frame = tk.Frame(win, bg=C["bg"])
        log_frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 4))
        log_txt = tk.Text(log_frame, height=6,
                          bg="#0d1117", fg="#86efac",
                          font=("Consolas", 9), relief=tk.FLAT,
                          state=tk.DISABLED, wrap=tk.WORD)
        sb_log = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=log_txt.yview)
        log_txt.configure(yscrollcommand=sb_log.set)
        log_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb_log.pack(side=tk.RIGHT, fill=tk.Y)

        def _log(msg):
            log_txt.configure(state=tk.NORMAL)
            log_txt.insert(tk.END, msg + "\n")
            log_txt.see(tk.END)
            log_txt.configure(state=tk.DISABLED)
            log_event(f"[Offline] {msg}")

        # ── Run logic ────────────────────────────────────────────────
        def _run():
            win_dir  = v_win_dir.get().strip().rstrip("\\/")
            boot_dir = v_boot_dir.get().strip().rstrip("\\/")
            use_src  = v_use_src.get()
            src_file = v_source.get().strip()
            src_idx  = v_idx.get().strip() or "1"

            # Validate
            if not win_dir:
                messagebox.showwarning("Thiếu thông tin",
                                       "Chưa nhập Windows dir!", parent=win); return
            if not os.path.isdir(win_dir):
                messagebox.showwarning("Không tìm thấy",
                                       f"Thư mục không tồn tại:\n{win_dir}",
                                       parent=win); return
            if not os.path.isdir(boot_dir):
                messagebox.showwarning("Không tìm thấy",
                                       f"Boot dir không tồn tại:\n{boot_dir}",
                                       parent=win); return
            if use_src and (not src_file or not os.path.isfile(src_file)):
                messagebox.showwarning("Thiếu file WIM/ESD",
                                       "Đã bật /Source nhưng chưa chọn file WIM/ESD!",
                                       parent=win); return

            if not messagebox.askyesno(
                    "Xác nhận",
                    f"Chạy sửa chữa OFFLINE?\n\n"
                    f"  Windows dir : {win_dir}\n"
                    f"  Boot dir    : {boot_dir}\n"
                    f"  Source      : {src_file or '(Windows Update)'}\n\n"
                    "Quá trình có thể mất 15–45 phút.\nTiếp tục?",
                    parent=win):
                return

            btn_run.configure(state=tk.DISABLED)

            def _task():
                _log("═" * 52)
                _log("🔧 BẮT ĐẦU SỬA CHỮA OFFLINE")
                _log(f"   Windows dir : {win_dir}")
                _log(f"   Boot dir    : {boot_dir}")
                overall_ok = True

                # ── Bước 1: DISM offline ─────────────────────────
                if v_dism.get():
                    _log("")
                    _log("  ▷ Bước 1 — DISM /RestoreHealth offline")
                    _log("    📋 Sửa Component Store từ WIM/ESD hoặc Windows Update")

                    dism_cmd = (
                        f'dism /Image:"{win_dir}" '
                        f'/Cleanup-Image /RestoreHealth'
                    )
                    if use_src and src_file:
                        dism_cmd += (
                            f' /Source:wim:"{src_file}":{src_idx}'
                            f' /LimitAccess'
                        )
                        _log(f"    💿 Nguồn: {src_file}  Index={src_idx}")
                    else:
                        _log("    🌐 Nguồn: Windows Update (cần mạng)")

                    t0 = __import__("time").time()
                    rc, out = run_cmd(dism_cmd, timeout=2700)
                    elapsed = int(__import__("time").time() - t0)
                    for line in (out or "").splitlines():
                        if line.strip():
                            _log(f"    {line}")
                    status = "✅ OK" if rc == 0 else f"⚠ rc={rc}"
                    if rc not in (0, 1):
                        overall_ok = False
                    _log(f"  ◁ DISM offline  →  {status}  ({elapsed//60}p{elapsed%60:02d}s)")

                # ── Bước 2: SFC offline ──────────────────────────
                if v_run_sfc.get():
                    _log("")
                    _log("  ▷ Bước 2 — SFC /scannow offline")
                    _log("    📋 Vá file hệ thống từ Component Store vừa sửa")

                    # SFC offline cần OFFBOOTDIR và OFFWINDIR
                    sfc_cmd = (
                        f'sfc /scannow'
                        f' /OFFBOOTDIR="{boot_dir}\\"'
                        f' /OFFWINDIR="{win_dir}"'
                    )
                    t0 = __import__("time").time()
                    rc, out = run_cmd(sfc_cmd, timeout=1800)
                    elapsed = int(__import__("time").time() - t0)
                    for line in (out or "").splitlines():
                        if line.strip():
                            _log(f"    {line}")
                    status = "✅ OK" if rc == 0 else f"⚠ rc={rc}"
                    if rc not in (0, 1):
                        overall_ok = False
                    _log(f"  ◁ SFC offline  →  {status}  ({elapsed//60}p{elapsed%60:02d}s)")

                # ── Kết quả ──────────────────────────────────────
                _log("")
                _log("═" * 52)
                if overall_ok:
                    _log("🏁 Sửa chữa offline hoàn tất! ✅")
                    _log("   💡 Tháo USB WinPE và khởi động lại vào Windows.")
                else:
                    _log("🏁 Hoàn tất — có bước cảnh báo. Xem log ở trên.")
                    _log("   💡 Nếu DISM lỗi: kiểm tra đường dẫn WIM/ESD,")
                    _log("      hoặc thử dism /Get-WimInfo để xem đúng Index.")
                _log("═" * 52)

                win.after(0, lambda: btn_run.configure(state=tk.NORMAL))

            if hasattr(self, "tq"):
                self.tq.submit("general", _task)
            else:
                threading.Thread(target=_task, daemon=True).start()

        # ── Button bar ───────────────────────────────────────────────
        bar = tk.Frame(win, bg=C["bg"])
        bar.pack(pady=(0, 10))
        btn_run = self._btn(bar, "🔧 BẮT ĐẦU SỬA CHỮA", _run, accent=True)
        self._btn(bar, "❌ Đóng", win.destroy)

    # ── _sys_fix_update ───────────────────────────────────────

    def _sys_fix_update(self):
        """
        Sửa lỗi Windows Update:
          1. Dừng wuauserv, bits, cryptsvc, msiserver
          2. Đổi tên SoftwareDistribution → SoftwareDistribution.old
          3. Khởi động lại các service
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return

            cmds = [
                ("Dừng services",
                 "net stop wuauserv & net stop bits & net stop cryptsvc & net stop msiserver",
                 60),
                ("Rename SoftwareDistribution",
                 r'if exist "C:\Windows\SoftwareDistribution" '
                 r'(ren "C:\Windows\SoftwareDistribution" "SoftwareDistribution.old") '
                 r'else (echo Da ren hoac khong ton tai)',
                 30),
                ("Rename catroot2",
                 r'if exist "C:\Windows\System32\catroot2" '
                 r'(ren "C:\Windows\System32\catroot2" "catroot2.old") '
                 r'else (echo Da ren hoac khong ton tai)',
                 30),
                ("Khởi động lại services",
                 "net start wuauserv & net start bits & net start cryptsvc",
                 60),
            ]
            for label, cmd, timeout in cmds:
                self.log(log_w, f"  ▷ {label}")
                try:
                    rc, out = run_cmd(cmd, timeout=timeout)
                    for line in (out or "").splitlines():
                        if line.strip():
                            self.log(log_w, f"    {line}")
                    self.log(log_w,
                             f"  ◁ {'✅' if rc == 0 else f'⚠ rc={rc}'}")
                except Exception as e:
                    self.log(log_w, f"  ❌ {label}: {e}")

            self.log(log_w,
                     "💡 Thử chạy Windows Update lại — nếu vẫn lỗi, thử khởi động lại máy")

        self._sys_run_guarded(
            "Fix lỗi Windows Update", _work,
            getattr(self, "_sys_btns", []))

    # ── _sys_clean_junk ───────────────────────────────────────

    def _sys_clean_junk(self):
        """Xóa %TEMP%, C:\\Windows\\Temp, C:\\Windows\\Prefetch."""
        def _work(log_w):
            sysroot = os.environ.get("SystemRoot", r"C:\Windows")
            targets = [
                os.environ.get("TEMP", ""),
                os.path.join(sysroot, "Temp"),
                os.path.join(sysroot, "Prefetch"),
            ]
            total_freed = 0
            for path_str in targets:
                if not path_str:
                    continue
                p = Path(path_str)
                if not p.exists():
                    self.log(log_w, f"  ⏭ Bỏ qua (không tồn tại): {p}")
                    continue
                try:
                    before = get_dir_size(p)
                    # Xóa từng item trong thư mục (không xóa thư mục gốc)
                    deleted = skip = err = 0
                    for item in p.iterdir():
                        try:
                            if item.is_file():
                                item.unlink(missing_ok=True)
                                deleted += 1
                            elif item.is_dir():
                                shutil.rmtree(item, ignore_errors=True)
                                deleted += 1
                        except Exception:
                            skip += 1
                    after = get_dir_size(p)
                    freed = max(0, before - after)
                    total_freed += freed
                    self.log(log_w,
                             f"  🧹 {p.name:<25} Xóa={deleted}  "
                             f"Skip={skip}  Giải phóng={fmt_size(freed)}")
                except Exception as e:
                    self.log(log_w, f"  ❌ Lỗi {p}: {e}")

            self.log(log_w,
                     f"  💾 Tổng giải phóng: {fmt_size(total_freed)}")

        self._sys_run_guarded(
            "Dọn rác nhanh", _work,
            getattr(self, "_sys_btns", []))

    # ── _sys_deep_clean ───────────────────────────────────────

    def _sys_deep_clean(self):
        """
        Dọn rác sâu bằng Cleanmgr:
          1. cleanmgr /sageset:65535  (chọn tất cả category tự động qua registry)
          2. cleanmgr /sagerun:65535
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return

            # Pre-select tất cả Cleanmgr StateFlags qua registry
            self.log(log_w, "  ⚙ Thiết lập Cleanmgr StateFlags (registry)…")
            ps = _get_ps()
            if ps:
                # Kích hoạt tất cả cleanup handler trong registry
                ps_script = (
                    r'$key = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VolumeCaches"; '
                    r'Get-ChildItem $key | ForEach-Object { '
                    r'  Set-ItemProperty -Path $_.PSPath -Name "StateFlags65535" -Value 2 -Type DWord -EA SilentlyContinue '
                    r'}; Write-Host "StateFlags set OK"'
                )
                try:
                    res = subprocess.run(
                        [ps, "-NoProfile", "-NonInteractive",
                         "-Command", ps_script],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=30, creationflags=CREATE_NO_WINDOW,
                    )
                    self.log(log_w,
                             f"  {'✅' if res.returncode == 0 else '⚠'} "
                             f"{(res.stdout or '').strip()}")
                except Exception as e:
                    self.log(log_w, f"  ⚠ Registry preset lỗi: {e}")

            self.log(log_w,
                     "  ▷ cleanmgr /sagerun:65535  (có thể mất vài phút)…")
            try:
                rc, out = run_cmd("cleanmgr /sagerun:65535", timeout=600)
                for line in (out or "").splitlines():
                    if line.strip():
                        self.log(log_w, f"    {line}")
                self.log(log_w,
                         f"  ◁ Cleanmgr {'✅ OK' if rc == 0 else f'⚠ rc={rc}'}")
            except Exception as e:
                self.log(log_w, f"  ❌ Cleanmgr lỗi: {e}")

        self._sys_run_guarded(
            "Dọn rác Windows Deep", _work,
            getattr(self, "_sys_btns", []))

    # ── _repair_dism_cleanup ──────────────────────────────────

    def _repair_dism_cleanup(self):
        """
        DISM /StartComponentCleanup — đứng riêng (Bước 3 Tam Giác Vàng).
        ⚠ Chỉ chạy SAU KHI đã chạy DISM /RestoreHealth + SFC /scannow thành công.
        Nếu chưa chạy quy trình đầy đủ → dùng nút [🔺 Tam Giác Vàng] thay thế.
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return
            self.log(log_w, "⚠ Lưu ý: Đây là Bước 3/3 của Tam Giác Vàng.")
            self.log(log_w, "   Chỉ chạy sau khi DISM /RestoreHealth + SFC đã hoàn tất.")
            self.log(log_w, "   Nếu chưa, hãy dùng nút [🔺 Tam Giác Vàng] thay thế.")
            self.log(log_w, "─" * 56)
            self.log(log_w,
                     "  ▷ dism /online /cleanup-image /startcomponentcleanup")
            try:
                rc, out = run_cmd(
                    "dism /online /cleanup-image /startcomponentcleanup",
                    timeout=600)
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
                self.log(log_w,
                         f"  ◁ DISM Cleanup {'✅' if rc == 0 else f'⚠ rc={rc}'}")
            except Exception as e:
                self.log(log_w, f"  ❌ {e}")

        self._sys_run_guarded(
            "DISM Component Cleanup (Bước 3 Tam Giác Vàng)", _work,
            getattr(self, "_sys_btns", []))

    # ════════════════════════════════════════════════════════════
    # NETWORK QUICK-ACTION HANDLERS  (log → log_net_sys)
    # ════════════════════════════════════════════════════════════

    def _net_reset_all(self):
        """
        Reset toàn bộ stack mạng:
          netsh winsock reset
          netsh int ip reset
          ipconfig /release
          ipconfig /renew
          ipconfig /flushdns
        Sau đó thông báo cần khởi động lại.
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return

            steps = [
                ("Winsock Reset",   "netsh winsock reset",         30),
                ("IP Stack Reset",  "netsh int ip reset",          30),
                ("Release IP",      "ipconfig /release",           30),
                ("Renew IP",        "ipconfig /renew",             60),
                ("Flush DNS",       "ipconfig /flushdns",          15),
            ]
            for label, cmd, timeout in steps:
                self.log(log_w, f"  ▷ {label}…")
                try:
                    rc, out = run_cmd(cmd, timeout=timeout)
                    for line in (out or "").splitlines():
                        if line.strip(): self.log(log_w, f"    {line}")
                    self.log(log_w,
                             f"  ◁ {'✅' if rc == 0 else f'⚠ rc={rc}'}")
                except Exception as e:
                    self.log(log_w, f"  ❌ {label}: {e}")

            self.log(log_w, "")
            self.log(log_w,
                     "⚠⚠⚠  KHỞI ĐỘNG LẠI MÁY để Winsock & IP Reset có hiệu lực!  ⚠⚠⚠")
            self.root.after(0, lambda: messagebox.showwarning(
                "⚠ Cần Khởi động lại",
                "Reset mạng hoàn tất!\n\n"
                "⚠ Vui lòng KHỞI ĐỘNG LẠI máy tính\n"
                "để các thay đổi Winsock & TCP/IP có hiệu lực."))

        self._net_run_guarded(
            "Reset Mạng 1-Click", _work,
            getattr(self, "_net_repair_btns", []))

    def _net_renew_ip(self):
        """Chỉ Release + Renew IP — không reset stack."""
        def _work(log_w):
            for label, cmd in [("Release IP", "ipconfig /release"),
                                ("Renew IP",   "ipconfig /renew")]:
                self.log(log_w, f"  ▷ {label}…")
                try:
                    rc, out = run_cmd(cmd, timeout=60)
                    for line in (out or "").splitlines():
                        if line.strip(): self.log(log_w, f"    {line}")
                    self.log(log_w, f"  ◁ {'✅' if rc == 0 else f'⚠ rc={rc}'}")
                except Exception as e:
                    self.log(log_w, f"  ❌ {label}: {e}")

        self._net_run_guarded(
            "Làm mới IP", _work,
            getattr(self, "_net_repair_btns", []))

    def _net_set_dns_google(self):
        """
        Tự động phát hiện adapter đang UP và set DNS:
          Primary  : 8.8.8.8
          Secondary: 8.8.4.4
        Dùng PowerShell Set-DnsClientServerAddress,
        fallback netsh nếu không có PS.
        """
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return

            # Phát hiện adapter UP
            ps = _get_ps()
            adapters: list[str] = []
            if ps:
                try:
                    res = subprocess.run(
                        [ps, "-NoProfile", "-NonInteractive", "-Command",
                         "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} "
                         "| Select-Object -ExpandProperty Name"],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=15, creationflags=CREATE_NO_WINDOW,
                    )
                    adapters = [l.strip() for l in
                                res.stdout.splitlines() if l.strip()]
                except Exception:
                    pass

            if not adapters:
                # Fallback: lấy từ netsh
                rc, out = run_cmd(
                    'netsh interface show interface | findstr "Connected"',
                    timeout=15)
                for line in (out or "").splitlines():
                    parts = line.split()
                    if len(parts) >= 4:
                        adapters.append(" ".join(parts[3:]))

            if not adapters:
                self.log(log_w, "  ❌ Không tìm thấy adapter đang hoạt động")
                return

            self.log(log_w,
                     f"  📡 Adapters UP: {', '.join(adapters)}")

            dns_primary   = "8.8.8.8"
            dns_secondary = "8.8.4.4"

            for adapter in adapters:
                self.log(log_w,
                         f"  🌐 Set DNS [{adapter}] → "
                         f"{dns_primary} / {dns_secondary}")
                if ps:
                    ps_cmd = (
                        f'Set-DnsClientServerAddress -InterfaceAlias "{adapter}" '
                        f'-ServerAddresses ("{dns_primary}","{dns_secondary}")'
                    )
                    try:
                        res = subprocess.run(
                            [ps, "-NoProfile", "-NonInteractive",
                             "-Command", ps_cmd],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace",
                            timeout=15, creationflags=CREATE_NO_WINDOW,
                        )
                        rc = res.returncode
                    except Exception as e:
                        self.log(log_w, f"    ⚠ PS lỗi: {e} → fallback netsh")
                        rc = 1
                else:
                    rc = 1

                if rc != 0:
                    # Fallback netsh
                    rc2, _ = run_cmd(
                        f'netsh interface ip set dns "{adapter}" static {dns_primary} & '
                        f'netsh interface ip add dns "{adapter}" {dns_secondary} index=2',
                        timeout=15)
                    rc = rc2

                self.log(log_w,
                         f"  {'✅ OK' if rc == 0 else f'⚠ rc={rc}'}")

            # Flush DNS sau khi đổi
            run_cmd("ipconfig /flushdns", timeout=15)
            self.log(log_w, "  ⚡ Đã flush DNS cache")
            session_record("network", "Đổi DNS sang Google (8.8.8.8 / 8.8.4.4)",
                           "success", f"Adapters: {', '.join(adapters)}")

        self._net_run_guarded(
            "Set DNS Google", _work,
            getattr(self, "_net_repair_btns", []))

    def _net_check_latency(self):
        """
        Ping google.com 5 lần, báo cáo:
          - avg / min / max latency (ms)
          - packet loss (%)
          - chất lượng kết nối: Tốt / Trung bình / Kém
        """
        def _work(log_w):
            target = "google.com"
            count  = 5
            self.log(log_w,
                     f"  📡 Ping {target} ×{count}…")
            try:
                rc, out = run_cmd(
                    f"ping {target} -n {count} -w 2000",
                    timeout=30)

                # Parse packet loss
                m_loss = re.search(
                    r"\((\d+)%\s*(?:loss|mất)\)", out, re.IGNORECASE)
                loss = int(m_loss.group(1)) if m_loss else 100

                # Parse RTT statistics (cuối output)
                rtts: list[int] = []
                for line in out.splitlines():
                    m = re.search(r"time[=<](\d+)ms", line, re.IGNORECASE)
                    if m:
                        rtts.append(int(m.group(1)))

                if rtts:
                    avg_ms = sum(rtts) // len(rtts)
                    min_ms = min(rtts)
                    max_ms = max(rtts)
                else:
                    avg_ms = min_ms = max_ms = -1

                self.log(log_w, f"  📊 Kết quả Latency:")
                self.log(log_w,
                         f"    Loss={loss}%  "
                         f"Min={min_ms}ms  Avg={avg_ms}ms  Max={max_ms}ms")

                # Đánh giá chất lượng
                if loss == 0 and avg_ms >= 0:
                    if avg_ms < 50:
                        quality = "🟢 Tốt  (< 50ms)"
                    elif avg_ms < 150:
                        quality = "🟡 Trung bình  (50–150ms)"
                    else:
                        quality = "🔴 Kém  (> 150ms)"
                elif loss > 0:
                    quality = f"🔴 Mất gói {loss}%  — kết nối không ổn định"
                else:
                    quality = "❌ Không kết nối được"

                self.log(log_w, f"    Chất lượng: {quality}")

            except Exception as e:
                self.log(log_w, f"  ❌ Ping lỗi: {e}")

        self._net_run_guarded(
            "Kiểm tra Latency", _work,
            getattr(self, "_net_repair_btns", []))

    def _net_firewall_off(self):
        """Tắt Windows Firewall tất cả profile."""
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return
            self.log(log_w, "  🔓 Tắt Firewall (allprofiles)…")
            try:
                rc, out = run_cmd(
                    "netsh advfirewall set allprofiles state off",
                    timeout=15)
                self.log(log_w,
                         f"  {'✅ Firewall đã TẮT' if rc == 0 else f'⚠ rc={rc}'}")
                if out.strip(): self.log(log_w, f"  {out.strip()}")
            except Exception as e:
                self.log(log_w, f"  ❌ {e}")

        self._net_run_guarded(
            "Tắt Firewall", _work,
            getattr(self, "_net_repair_btns", []))

    def _net_firewall_on(self):
        """Bật lại Windows Firewall tất cả profile."""
        def _work(log_w):
            if not is_admin():
                self.log(log_w, "⚠ Cần Admin!"); return
            self.log(log_w, "  🛡 Bật Firewall (allprofiles)…")
            try:
                rc, out = run_cmd(
                    "netsh advfirewall set allprofiles state on",
                    timeout=15)
                self.log(log_w,
                         f"  {'✅ Firewall đã BẬT' if rc == 0 else f'⚠ rc={rc}'}")
                if out.strip(): self.log(log_w, f"  {out.strip()}")
            except Exception as e:
                self.log(log_w, f"  ❌ {e}")

        self._net_run_guarded(
            "Bật Firewall", _work,
            getattr(self, "_net_repair_btns", []))

    # ────────────────────────────────────────────────────────────
        f, bot = self._scrollable(tab, bot)
        sec1 = self._section(f, "🌐 Chẩn đoán & Sửa lỗi mạng")
        r1 = self._row(sec1, pady=8)
        self._btn(r1, "📄 ipconfig /all",     self._net_ipconfig, accent=True)
        self._btn(r1, "🔄 Reset TCP/Winsock", self._net_reset)
        self._btn(r1, "⚡ Flush DNS",          self._net_flush_dns)
        self._btn(r1, "🗺 ARP Table",          self._net_arp)
        self._btn(r1, "🔌 Netstat (TCP)",      self._net_netstat)
        sec2 = self._section(f, "📡 Ping / Tracert")
        r2 = self._row(sec2)
        self._label(r2, "Host(s) (phân cách dấu phẩy):")
        self._entry(r2, self.net_ping_hosts_var)
        r2b = self._row(sec2, pady=(0, 6))
        self._btn(r2b, "📡 Ping tất cả (song song)", self._net_ping_multi, accent=True)
        r3 = self._row(sec2)
        self._label(r3, "Tracert host:")
        self._entry(r3, self.tracert_host_var, width=30)
        self._btn(r3, "🗺 Tracert", self._net_tracert)
        sec3 = self._section(f, "🔧 Đổi DNS nhanh")
        r4 = self._row(sec3)
        self._label(r4, "Preset DNS:")
        ttk.Combobox(r4, textvariable=self.dns_preset_var,
                     values=list(DNS_PRESETS.keys()),
                     state="readonly", width=26).pack(side=tk.LEFT, padx=6)
        r5 = self._row(sec3, pady=4)
        self._label(r5, "Adapter:")
        self.dns_adapter_combo = ttk.Combobox(r5, textvariable=self.dns_adapter_var,
                                              width=34, state="readonly")
        self.dns_adapter_combo.pack(side=tk.LEFT, padx=6)
        self._btn(r5, "🔄 Quét", self._net_refresh_adapters)
        r6 = self._row(sec3, pady=(0, 8))
        self._btn(r6, "✅ Áp dụng DNS",  self._net_set_dns,       accent=True)
        self._btn(r6, "📋 Xem adapter",  self._net_list_adapters)
        # ── Port Scanner ─────────────────────────────────────────
        sec_ps = self._section(f, "🔍 Port Scanner (CCNA)")
        r_ps1  = self._row(sec_ps, pady=4)
        self._label(r_ps1, "Host / IP:")
        self._portscan_host_var = tk.StringVar(value="192.168.1.1")
        self._entry(r_ps1, self._portscan_host_var, width=28)
        self._btn(r_ps1, "🔍 Quét cổng phổ biến", self._net_port_scan, accent=True)
        r_ps2 = self._row(sec_ps, pady=(0, 6))
        tk.Label(r_ps2,
                 text="  Kiểm tra: FTP,SSH,HTTP,HTTPS,RDP(3389),SMB,MySQL,VNC,…",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(anchor=tk.W)

        # ── DHCP Info ────────────────────────────────────────────
        sec_dhcp = self._section(f, "📡 DHCP Lease Info (CCNA)")
        r_dh1 = self._row(sec_dhcp, pady=4)
        self._btn(r_dh1, "📡 Xem DHCP Lease chi tiết", self._net_dhcp_info, accent=True)
        self._btn(r_dh1, "🌐 WMI Network Config",      self._net_get_config_wmi)
        r_dh2 = self._row(sec_dhcp, pady=(0, 6))
        tk.Label(r_dh2,
                 text="  Hiển thị: IP, Gateway, DNS, DHCP Server, Lease Obtained/Expires",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(anchor=tk.W)

        # ── CCNA Advanced (v5.17) ────────────────────────────────
        sec_ccna = self._section(f, "🔬 CCNA Advanced Tools (v5.17)")
        r_ccna1 = self._row(sec_ccna, pady=4)
        self._btn(r_ccna1, "🔍 MTU Path Discovery",     self._net_mtu_discover,    accent=True)
        self._btn(r_ccna1, "🔒 Tắt NetBIOS + LLMNR",   self._net_disable_netbios)
        r_ccna2 = self._row(sec_ccna, pady=(0, 6))
        tk.Label(r_ccna2,
                 text="  MTU: Binary search tìm MTU tối ưu | NetBIOS: CCNA Security hardening",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(anchor=tk.W)

        sec4 = self._section(f, "🩺 Sức khỏe phần cứng")
        r7 = self._row(sec4, pady=8)
        self._btn(r7, "🩺 S.M.A.R.T",     self._health_smart, accent=True)
        self._btn(r7, "🔋 Battery Report", self._health_battery)
        r8 = self._row(sec4, pady=(0, 8))
        self._label(r8, "Lưu report tại:")
        self._entry(r8, self.battery_out_var)
        self._btn(r8, "📁", lambda: self._browse(self.battery_out_var))
        self.log_net = self._log_widget(f, color="#60a5fa", height=14)
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_net))


    def _repair_sfc(self):
        """
        SFC /scannow đứng riêng — Bước 2 của Tam Giác Vàng.
        Hiệu quả nhất khi đã chạy DISM /RestoreHealth trước.
        Để chạy đầy đủ quy trình → dùng nút [🔺 Tam Giác Vàng].
        """
        def task():
            self.log(self.log_sys, "🔍 SFC /scannow — Bước 2 Tam Giác Vàng (5-15 phút) …")
            self.log(self.log_sys, "   💡 Hiệu quả nhất khi đã chạy DISM /RestoreHealth trước.")
            if not is_admin(): self.log(self.log_sys, "⚠ Cần Admin!")
            code, out = run_cmd("sfc /scannow", timeout=900)
            for line in out.splitlines()[:400]: self.log(self.log_sys, line)
            if code == 0:
                self.log(self.log_sys, "✅ SFC OK — không phát hiện lỗi.")
            else:
                self.log(self.log_sys, f"⚠ SFC rc={code} — có file bị hỏng.")
                self.log(self.log_sys, "   💡 Nếu chưa chạy DISM trước: dùng [🔺 Tam Giác Vàng] để sửa đúng quy trình.")
        threading.Thread(target=task, daemon=True).start()

    def _repair_dism(self):
        def task():
            self.log(self.log_sys, "🛠 DISM /RestoreHealth (cần Internet, 15-30 phút) …")
            code, out = run_cmd("dism /online /cleanup-image /restorehealth", timeout=1800)
            for line in out.splitlines()[:400]: self.log(self.log_sys, line)
            self.log(self.log_sys, f"rc={code} | {'✅ OK' if code == 0 else '❌ Lỗi DISM'}")
        threading.Thread(target=task, daemon=True).start()

    def _repair_full(self):
        """Alias → gọi _sys_repair_health (Tam Giác Vàng chuẩn)."""
        self._sys_repair_health()

    def _repair_wu_reset(self):
        script = (
            r'net stop wuauserv & net stop cryptSvc & net stop bits & net stop msiserver & '
            r'rmdir /s /q "C:\Windows\SoftwareDistribution" & '
            r'rmdir /s /q "C:\Windows\System32\catroot2" & '
            r'net start wuauserv & net start cryptSvc & net start bits & net start msiserver'
        )
        def task():
            self.log(self.log_sys, "🔄 Reset Windows Update …")
            if not is_admin(): self.log(self.log_sys, "⚠ Cần Admin!")
            code, out = run_cmd(script, timeout=120)
            for line in out.splitlines(): self.log(self.log_sys, line)
            self.log(self.log_sys, f"rc={code} | ✅ Xong. Khởi động lại để có hiệu lực.")
        threading.Thread(target=task, daemon=True).start()

    def _repair_wu_run(self):
        threading.Thread(
            target=lambda: run_cmd("start ms-settings:windowsupdate", timeout=10),
            daemon=True).start()
        self.log(self.log_sys, "▶ Mở Windows Update settings …")

    def _act_status(self):
        def task():
            self.log(self.log_sys, "🔑 Trạng thái license …")
            _, out = run_cmd(r"cscript //nologo %windir%\system32\slmgr.vbs /dli", timeout=60)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
        threading.Thread(target=task, daemon=True).start()

    def _act_mas_activate(self):
        if not messagebox.askyesno(
            "Xác nhận kích hoạt",
            "Sẽ chạy Microsoft Activation Scripts (MAS) từ:\n"
            "https://get.activated.win\n\n"
            "Script mã nguồn mở tại github.com/massgravel/Microsoft-Activation-Scripts\n"
            "Cần kết nối Internet. Sẽ mở cửa sổ PowerShell mới.\n\nTiếp tục?",
        ): return
        self.log(self.log_sys, "⚡ Khởi động Microsoft Activation Scripts …")
        self.log(self.log_sys, "🌐 Tải từ: https://get.activated.win")
        self.log(self.log_sys, "👀 Xem cửa sổ PowerShell vừa mở để thao tác")
        run_ps_visible("irm https://get.activated.win | iex")

    def _act_get_key(self):
        def task():
            self.log(self.log_sys, "🔑 Lấy key OA3 …")
            code, out = run_ps_or_cmd(
                "(Get-CimInstance -ClassName SoftwareLicensingService).OA3xOriginalProductKey",
                r'reg query "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion" /v DigitalProductId',
                timeout=60)
            key = out.strip().replace("OA3xOriginalProductKey=", "").strip()
            if key and len(key) > 10:
                self.log(self.log_sys, f"🔑 OA3 Key: {key}")
            else:
                self.log(self.log_sys, "ℹ Không có key OA3 (dùng Digital License)")
        threading.Thread(target=task, daemon=True).start()

    def _office_list(self):
        def task():
            self.log(self.log_sys, "📋 Office đã cài:")
            self.log(self.log_sys, "─" * 56)
            ps = r"""
Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,
    HKLM:\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* `
    -EA SilentlyContinue |
    Where-Object {$_.DisplayName -like '*Office*' -or $_.DisplayName -like '*Microsoft 365*'} |
    Select-Object DisplayName,DisplayVersion |
    Format-Table -AutoSize | Out-String
"""
            cmd_fb = r'reg query "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall" /s /f "Office" 2>nul'
            code, out = run_ps_or_cmd(ps, cmd_fb, timeout=60)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
            if not out.strip():
                self.log(self.log_sys, "ℹ Không tìm thấy Office")
        threading.Thread(target=task, daemon=True).start()

    def _office_quick_repair(self):
        def task():
            self.log(self.log_sys, "⚡ Quick Repair Office …")
            ps = r"""
$c2r = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Office\ClickToRun\Configuration' -EA SilentlyContinue
if ($c2r) {
    $exe = Join-Path $c2r.ClientFolder 'OfficeC2RClient.exe'
    if (Test-Path $exe) {
        Write-Host "Found: $exe"
        Start-Process $exe -ArgumentList '/repair CLIENTLANGUAGEID=1066' -Wait
        Write-Host "Quick Repair done."
    } else { Write-Host "OfficeC2RClient.exe not found at: $($c2r.ClientFolder)" }
} else { Write-Host "Click-to-Run config not found." }
"""
            code, out = run_ps(ps, timeout=600)
            if code == 127:
                self.log(self.log_sys, "⚠ Không có PS. Mở Programs & Features để sửa thủ công.")
                run_cmd("control appwiz.cpl", timeout=5); return
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
            if "not found" in out.lower() or not out.strip():
                self.log(self.log_sys, "⚠ Không tìm thấy Office tự động.")
                self.log(self.log_sys, "→ Mở Programs & Features, click phải Office → Change → Quick Repair")
                run_cmd("control appwiz.cpl", timeout=5)
            else:
                self.log(self.log_sys, f"rc={code} | {'✅ Quick Repair xong' if code == 0 else '⚠ Có lỗi'}")
        threading.Thread(target=task, daemon=True).start()

    def _office_online_repair(self):
        if not messagebox.askyesno("Xác nhận",
            "Online Repair sẽ tải lại file Office từ Internet.\nCó thể mất 15-60 phút.\nTiếp tục?"): return
        def task():
            self.log(self.log_sys, "🌐 Online Repair Office …")
            ps = r"""
$c2r = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Office\ClickToRun\Configuration' -EA SilentlyContinue
if ($c2r) {
    $exe = Join-Path $c2r.ClientFolder 'OfficeC2RClient.exe'
    if (Test-Path $exe) {
        Write-Host "Starting Online Repair: $exe"
        Start-Process $exe -ArgumentList '/repair CLIENTLANGUAGEID=1066 /forceappshutdown' -Wait
        Write-Host "Online Repair done."
    } else { Write-Host "OfficeC2RClient.exe not found." }
} else { Write-Host "Click-to-Run not found. Use Programs & Features." }
"""
            code, out = run_ps(ps, timeout=3600)
            if code == 127:
                self.log(self.log_sys, "⚠ Mở Programs & Features → Office → Change → Online Repair")
                run_cmd("control appwiz.cpl", timeout=5); return
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
            self.log(self.log_sys, f"rc={code} | {'✅ Online Repair xong' if code == 0 else '⚠ Có lỗi'}")
        threading.Thread(target=task, daemon=True).start()

    def _office_reset_settings(self):
        if not messagebox.askyesno("Xác nhận Reset",
            "Reset sẽ xóa cấu hình Office của user hiện tại trong Registry.\n"
            "Không xóa file, không gỡ Office.\nTiếp tục?"): return
        def task():
            self.log(self.log_sys, "🗑 Reset Office user settings …")
            ps = r"""
$paths = @(
    'HKCU:\Software\Microsoft\Office\16.0\Word\Options',
    'HKCU:\Software\Microsoft\Office\16.0\Excel\Options',
    'HKCU:\Software\Microsoft\Office\16.0\PowerPoint\Options',
    'HKCU:\Software\Microsoft\Office\16.0\Outlook\Options'
)
foreach ($p in $paths) {
    if (Test-Path $p) { Remove-Item -Path $p -Recurse -Force -EA SilentlyContinue; Write-Host "Cleared: $p" }
}
Write-Host "Reset Office settings done."
"""
            code, out = run_ps(ps, timeout=60)
            if code == 127:
                for rp in [r'HKCU\Software\Microsoft\Office\16.0\Word\Options',
                           r'HKCU\Software\Microsoft\Office\16.0\Excel\Options',
                           r'HKCU\Software\Microsoft\Office\16.0\PowerPoint\Options']:
                    run_cmd(f'reg delete "{rp}" /f', timeout=15)
                self.log(self.log_sys, "✅ Reset xong (CMD)."); return
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
            self.log(self.log_sys, "✅ Đã reset. Khởi động lại Office để áp dụng.")
        threading.Thread(target=task, daemon=True).start()

    def _disk_space(self):
        def task():
            self.log(self.log_sys, "📊 Dung lượng ổ đĩa:")
            self.log(self.log_sys, "─" * 56)
            ps_script = r"""
Get-PSDrive -PSProvider FileSystem | Where-Object {$_.Used -ne $null} |
ForEach-Object {
    $t=$_.Used+$_.Free; $pct=if($t -gt 0){[math]::Round($_.Used/$t*100,1)}else{0}
    $bar='#'*[int]($pct/5)+'-'*(20-[int]($pct/5))
    "{0}:  [{1}] {2,5}%  Used:{3:N1}GB  Free:{4:N1}GB  Total:{5:N1}GB" -f `
        $_.Name,$bar,$pct,($_.Used/1GB),($_.Free/1GB),($t/1GB)
}
"""
            code, out = run_ps_or_cmd(ps_script, "fsutil volume diskfree C: 2>nul", timeout=60)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
        threading.Thread(target=task, daemon=True).start()

    def _disk_chkdsk_ro(self):
        def task():
            self.log(self.log_sys, "🔍 Chkdsk C: (read-only) …")
            code, out = run_cmd("chkdsk C:", timeout=300)
            for line in out.splitlines(): self.log(self.log_sys, line)
            self.log(self.log_sys, f"rc={code}")
        threading.Thread(target=task, daemon=True).start()

    def _disk_chkdsk_schedule(self):
        if messagebox.askyesno("Xác nhận",
            "Lên lịch Chkdsk /F /R trên C: sau restart?"):
            def task():
                code, _ = run_cmd("echo Y | chkdsk C: /F /R /X", timeout=30)
                self.log(self.log_sys, f"✅ Đã lên lịch Chkdsk. rc={code}")
            threading.Thread(target=task, daemon=True).start()

    def _startup_list(self):
        def task():
            self.log(self.log_sys, "🚀 Startup items (registry) — dùng [Bật/Tắt Startup] để quản lý:")
            self.log(self.log_sys, "─" * 56)
            ps_script = r"""
@('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run',
  'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run') | ForEach-Object {
    if(Test-Path $_){"[$_]"; (Get-ItemProperty $_).PSObject.Properties |
        Where-Object {$_.Name -notlike 'PS*'} |
        ForEach-Object {"  $($_.Name) = $($_.Value)"}}
}
"""
            cmd_fb = (r'reg query "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" & '
                      r'reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"')
            code, out = run_ps_or_cmd(ps_script, cmd_fb, timeout=60)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_sys, line)
        threading.Thread(target=task, daemon=True).start()

    def _startup_manager(self):
        """
        Mở dialog quản lý Startup Apps — liệt kê từ registry HKCU Run
        và cho phép bật (restore) / tắt (move to RunOnce backup key) từng mục.
        """
        ps_list = r"""
$items = @()
@('HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run',
  'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run') | ForEach-Object {
    $hive = $_
    if (Test-Path $hive) {
        (Get-ItemProperty $hive).PSObject.Properties |
        Where-Object {$_.Name -notlike 'PS*'} |
        ForEach-Object { "ITEM|$hive|$($_.Name)|$($_.Value)" }
    }
}
# Disabled items (stored in ..\RunDisabled backup key)
@('HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\RunDisabled',
  'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\RunDisabled') | ForEach-Object {
    $hive = $_
    if (Test-Path $hive) {
        (Get-ItemProperty $hive).PSObject.Properties |
        Where-Object {$_.Name -notlike 'PS*'} |
        ForEach-Object { "DISABLED|$hive|$($_.Name)|$($_.Value)" }
    }
}
"""
        rc, out = run_ps(ps_list, timeout=15)
        items = []
        for line in (out or "").splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                status, hive, name, val = parts
                items.append({"status": status.strip(), "hive": hive.strip(),
                               "name": name.strip(), "value": val.strip()})

        if not items:
            messagebox.showinfo("Startup Manager",
                "Không tìm thấy startup item nào.\n"
                "(Lưu ý: Task Manager startup có thể dùng Task Scheduler,\n"
                " không nằm trong registry Run key.)")
            return

        # ── Build popup window ─────────────────────────────────
        win = tk.Toplevel(self.root)
        win.title("🚀 Startup Apps Manager")
        win.geometry("820x520")
        win.configure(bg=C["bg"])
        win.grab_set()

        tk.Label(win, text="🚀 Quản lý ứng dụng khởi động cùng Windows",
                 bg=C["bg"], fg=C["accent"], font=self._flb).pack(pady=(10, 4))
        tk.Label(win,
                 text="  ✅ Enabled = khởi động cùng Windows  |  ❌ Disabled = đã tắt (lưu backup, có thể bật lại)",
                 bg=C["bg"], fg=C["text_dim"], font=self._fd).pack()

        frame = tk.Frame(win, bg=C["bg"])
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        cols = ("Status", "Name", "Hive", "Command")
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=15)
        tree.heading("Status",  text="Status",  anchor=tk.W)
        tree.heading("Name",    text="Tên App",  anchor=tk.W)
        tree.heading("Hive",    text="Registry", anchor=tk.W)
        tree.heading("Command", text="Command",  anchor=tk.W)
        tree.column("Status",  width=80,  stretch=False)
        tree.column("Name",    width=160, stretch=False)
        tree.column("Hive",    width=60,  stretch=False)
        tree.column("Command", width=420)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        for it in items:
            hive_short = "HKCU" if "HKCU" in it["hive"] else "HKLM"
            icon = "✅" if it["status"] == "ITEM" else "❌"
            tree.insert("", tk.END, values=(icon, it["name"], hive_short, it["value"]),
                        tags=(it["status"],))

        tree.tag_configure("ITEM",     foreground="#86efac")  # green
        tree.tag_configure("DISABLED", foreground="#f87171")  # red

        # ── Button bar ────────────────────────────────────────
        def _toggle():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Chưa chọn", "Chọn 1 ứng dụng trong danh sách!",
                                       parent=win); return
            idx = tree.index(sel[0])
            it  = items[idx]
            is_enabled = it["status"] == "ITEM"

            hive_run     = it["hive"]
            hive_dis     = it["hive"].replace("\\Run",     "\\RunDisabled") \
                                     .replace("\\RunDisabled", "\\RunDisabled")
            # Ensure base is always the Run key
            if "RunDisabled" in hive_run:
                hive_run = hive_run.replace("\\RunDisabled", "\\Run")
                hive_dis = it["hive"]

            # [SEC] Escape PS injection: dùng -replace để tránh ký tự ' " \ trong
            # tên/giá trị startup entries gây gãy cú pháp PowerShell script.
            # Encode name và value thành Base64 → truyền an toàn tuyệt đối.
            import base64 as _b64
            def _ps_b64(s: str) -> str:
                """Encode string → Base64 UTF-16LE để dùng trong [System.Text.Encoding]"""
                return _b64.b64encode(s.encode("utf-16-le")).decode("ascii")

            name_b64  = _ps_b64(it["name"])
            val_b64   = _ps_b64(it["value"])
            # Decode trong PS: [System.Text.Encoding]::Unicode.GetString([Convert]::FromBase64String(...))
            decode_ps = "[System.Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('{0}'))"
            name_expr = decode_ps.format(name_b64)
            val_expr  = decode_ps.format(val_b64)

            if is_enabled:
                ps = f"""
$n = {name_expr}
$v = {val_expr}
New-Item -Path '{hive_dis}' -Force | Out-Null
Set-ItemProperty -Path '{hive_dis}' -Name $n -Value $v
Remove-ItemProperty -Path '{hive_run}' -Name $n -ErrorAction SilentlyContinue
Write-Host 'DISABLED'
"""
                action = "Tắt"
            else:
                ps = f"""
$n = {name_expr}
$v = {val_expr}
Set-ItemProperty -Path '{hive_run}' -Name $n -Value $v
Remove-ItemProperty -Path '{hive_dis}' -Name $n -ErrorAction SilentlyContinue
Write-Host 'ENABLED'
"""
                action = "Bật"

            rc, out = run_ps(ps, timeout=10)
            if rc == 0:
                it["status"] = "DISABLED" if is_enabled else "ITEM"
                icon = "✅" if not is_enabled else "❌"
                hive_short = "HKCU" if "HKCU" in it["hive"] else "HKLM"
                tree.item(sel[0], values=(icon, it["name"], hive_short, it["value"]),
                          tags=(it["status"],))
                self.log(self.log_sys, f"🚀 Startup '{it['name']}': {action}  (rc={rc})")
                log_event(f"Startup toggle: '{it['name']}' → {action}", "INFO")
            else:
                messagebox.showerror("Lỗi", f"Không thể {action}:\n{out}", parent=win)

        def _open_folder():
            sel = tree.selection()
            if not sel: return
            idx = tree.index(sel[0])
            path_str = items[idx]["value"].split('"')[1] if '"' in items[idx]["value"]                        else items[idx]["value"].split()[0]
            try:
                import subprocess as _sp
                _sp.Popen(f'explorer /select,"{path_str}"')
            except Exception:
                pass

        btn_bar = tk.Frame(win, bg=C["bg"])
        btn_bar.pack(pady=8)
        self._btn(btn_bar, "✅ / ❌  Bật / Tắt", _toggle, accent=True)
        self._btn(btn_bar, "📁 Mở thư mục", _open_folder)
        self._btn(btn_bar, "❌ Đóng", win.destroy)

    # ─────────────────── HỆ THỐNG ────────────────────────────────

    def _svc_apply_profile(self, profile: str):
        """
        Service Optimizer — áp dụng profile dịch vụ:
        • gaming : tắt Printer Spooler, Fax, SysMain (SuperFetch), Windows Search
        • office : bật lại đầy đủ các dịch vụ trên
        • minimal: chỉ giữ dịch vụ cốt lõi (Defender, Audio, Network)
        """
        PROFILES = {
            "gaming": {
                "stop":    ["Spooler", "Fax", "SysMain", "WSearch",
                            "DiagTrack", "RetailDemo", "XblGameSave"],
                "disable": ["Spooler", "Fax", "SysMain", "WSearch",
                            "DiagTrack", "RetailDemo"],
                "label":   "🎮 Gaming Mode",
                "note":    "Đã tắt: In ấn, Fax, SuperFetch, Windows Search, Telemetry.",
            },
            "office": {
                "start":  ["Spooler", "SysMain", "WSearch"],
                "auto":   ["Spooler", "SysMain", "WSearch"],
                "label":  "💼 Office Mode",
                "note":   "Đã bật lại: Spooler (In ấn), SysMain, Windows Search.",
            },
            "minimal": {
                "stop":    ["Spooler", "Fax", "SysMain", "WSearch",
                            "DiagTrack", "RetailDemo", "XblGameSave",
                            "WerSvc", "MapsBroker", "lfsvc"],
                "disable": ["Spooler", "Fax", "SysMain", "WSearch",
                            "DiagTrack", "RetailDemo", "WerSvc",
                            "MapsBroker", "lfsvc"],
                "label":   "⚡ Minimal Mode",
                "note":    "Tắt tối đa dịch vụ không cần thiết — dùng cho máy yếu.",
            },
        }
        p = PROFILES.get(profile)
        if not p:
            return
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần quyền Administrator để thay đổi dịch vụ!")
            return
        if not messagebox.askyesno(
                f"Xác nhận {p['label']}",
                f"Áp dụng {p['label']}?\n\n{p['note']}\n\n"
                "⚠ Một số dịch vụ sẽ bị thay đổi — có thể ảnh hưởng tính năng.\n"
                "Tiếp tục?"):
            return

        log_w = self.log_sys

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, f"⚙  Áp dụng {p['label']} …")
            log_event(f"Service profile: {profile}")

            # Build PS script
            ps_lines = []
            for svc in p.get("stop", []):
                ps_lines.append(f"Stop-Service '{svc}' -Force -EA SilentlyContinue")
            for svc in p.get("disable", []):
                ps_lines.append(f"Set-Service '{svc}' -StartupType Disabled -EA SilentlyContinue")
            for svc in p.get("start", []):
                ps_lines.append(f"Start-Service '{svc}' -EA SilentlyContinue")
            for svc in p.get("auto", []):
                ps_lines.append(f"Set-Service '{svc}' -StartupType Automatic -EA SilentlyContinue")
            ps_lines.append("Write-Host 'PROFILE_DONE'")
            ps_script = "\n".join(ps_lines)

            rc, out = run_ps(ps_script, timeout=60)
            for line in (out or "").splitlines():
                if line.strip(): self.log(log_w, f"  {line}")
            status = "✅ Áp dụng thành công" if "PROFILE_DONE" in out else f"⚠ rc={rc}"
            self.log(log_w, f"{p['label']}: {status}")
            self.log(log_w, f"  📋 {p['note']}")
            log_event(f"Service profile {profile}: {status}")

        threading.Thread(target=task, daemon=True).start()

