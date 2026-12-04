from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, struct, urllib.request, ctypes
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



class BsodMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_bsod_tab(self, tab, bot=None):
        """
        Tab BSOD Analyzer — Phân tích lỗi màn xanh:
        Cột trái : Checklist quy trình + Quick Actions
        Cột phải : Log output
        """
        f, bot = self._scrollable(tab, bot)
        px = self._px

        # ── 2 cột ─────────────────────────────────────────────
        cols = tk.Frame(f, bg=C["bg"])
        cols.pack(fill=tk.BOTH, expand=True, padx=px(4), pady=px(4))
        cols.columnconfigure(0, weight=3)
        cols.columnconfigure(1, weight=2)

        lf_left = tk.LabelFrame(cols,
            text="  🔵 BSOD Analyzer & Hardware Health  ",
            bg=C["panel"], fg="#60a5fa", font=self._flb,
            bd=2, relief=tk.GROOVE, labelanchor="n")
        lf_left.grid(row=0, column=0, sticky="nsew",
                     padx=(px(0), px(3)), pady=px(0))

        lf_right = tk.LabelFrame(cols,
            text="  📋 Checklist Xử lý BSOD  ",
            bg=C["panel"], fg="#a78bfa", font=self._flb,
            bd=2, relief=tk.GROOVE, labelanchor="n")
        lf_right.grid(row=0, column=1, sticky="nsew",
                      padx=(px(3), px(0)), pady=px(0))

        # ════════ CỘT TRÁI ════════

        # ── Nhóm 1: Minidump & Event Log ──────────────────────
        grp1 = self._section(lf_left, "📂 Phân tích Dump & Event Log")
        r1a = self._row(grp1, pady=px(4))
        self._btn(r1a, "📂 Quét Minidump",        self._bsod_scan_dumps,  accent=True)
        self._btn(r1a, "📋 Event Log Critical",    self._bsod_event_critical)
        r1b = self._row(grp1, pady=(0, px(6)))
        self._btn(r1b, "🔍 Phân tích Dump (WinDbg/BSV)", self._bsod_analyze_dump)
        self._btn(r1b, "⚠ Kernel-Power (ID 41)",  self._bsod_kernel_power)

        # ── Nhóm 2: Hardware Health ────────────────────────────
        grp2 = self._section(lf_left, "🩺 Kiểm tra Phần cứng")
        r2a = self._row(grp2, pady=px(4))
        self._btn(r2a, "🔋 Kiểm tra RAM (mdsched)", self._bsod_check_ram, accent=True)
        self._btn(r2a, "💿 S.M.A.R.T chi tiết",    self._bsod_smart_detail)
        r2b = self._row(grp2, pady=(0, px(6)))
        self._btn(r2b, "🌡 Nhiệt độ CPU/GPU",      self._bsod_temperature)
        self._btn(r2b, "📊 Memory Stress Test",    self._bsod_mem_stress)

        # ── Nhóm 3: Driver Integrity ───────────────────────────
        grp3 = self._section(lf_left, "🔌 Driver Integrity")
        r3a = self._row(grp3, pady=px(4))
        self._btn(r3a, "📋 Driver bên thứ 3",     self._bsod_third_party_drivers, accent=True)
        self._btn(r3a, "⚠ Driver chưa ký số",     self._bsod_unsigned_drivers)
        r3b = self._row(grp3, pady=(0, px(6)))
        self._btn(r3b, "🔍 Driver lỗi (Error Code)", self._drv_integrity_check)
        self._btn(r3b, "🛡 sigverif",              lambda: run_cmd("sigverif", timeout=5))

        # ── Nhóm 4: Recovery & Protection ─────────────────────
        grp4 = self._section(lf_left, "🛡 Bảo vệ & Khôi phục")
        r4a = self._row(grp4, pady=px(4))
        self._btn(r4a, "💾 Tạo Restore Point",    self._bsod_create_restore, accent=True)
        self._btn(r4a, "🔄 Xem Restore Points",   self._bsod_list_restore)
        r4b = self._row(grp4, pady=(0, px(6)))
        self._btn(r4b, "🔕 Tắt Auto-Restart BSOD", self._bsod_disable_autorestart)
        self._btn(r4b, "🔔 Bật lại Auto-Restart",  self._bsod_enable_autorestart)

        # ── Nhóm 5: Safe Mode ─────────────────────────────────
        grp5 = self._section(lf_left, "⚙ Safe Mode & Boot")
        r5a = self._row(grp5, pady=px(4))
        self._btn(r5a, "🔐 Boot Safe Mode lần sau", self._bsod_set_safeboot, accent=True)
        self._btn(r5a, "🔓 Tắt Safe Mode",           self._bsod_clear_safeboot)
        r5b = self._row(grp5, pady=(0, px(6)))
        self._btn(r5b, "🔺 Tam Giác Vàng (DISM→SFC)", self._sys_repair_health)
        self._btn(r5b, "🔧 Sửa Offline (WinPE)",      self._sys_repair_offline)

        # ── Nhóm 6: AI Analysis ───────────────────────────────
        grp_ai = self._section(lf_left, "🤖 AI Analysis (Google Gemini)")
        tk.Label(grp_ai,
                 text="  Gửi kết quả phân tích lên Claude AI để được tư vấn chi tiết",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(
            anchor=tk.W, padx=self._px(6), pady=(0, self._px(2)))

        r_ai1 = self._row(grp_ai, pady=self._px(3))
        self._label(r_ai1, "API Key:")
        self._bsod_ai_key_var = tk.StringVar(value="")
        ai_key_entry = tk.Entry(r_ai1, textvariable=self._bsod_ai_key_var,
                                bg="#1e2440", fg="#ffffff",
                                insertbackground="#ffffff",
                                show="*", font=self._fn, width=28, relief=tk.FLAT)
        ai_key_entry.pack(side=tk.LEFT, padx=(0, self._px(4)))

        # Status label — hiện OK / lỗi realtime
        _key_status = tk.StringVar(value="")
        _key_status_lbl = tk.Label(r_ai1, textvariable=_key_status,
                                   bg=C["panel"], font=self._fd, width=4)
        _key_status_lbl.pack(side=tk.LEFT)

        def _on_key_change(*_):
            raw = self._bsod_ai_key_var.get()
            if not raw.strip():
                _key_status.set(""); _key_status_lbl.configure(fg=C["text_dim"]); return
            _, err = self._validate_gemini_key(raw)
            if err:
                _key_status.set("❌"); _key_status_lbl.configure(fg="#f87171")
            else:
                _key_status.set("✅"); _key_status_lbl.configure(fg="#86efac")

        self._bsod_ai_key_var.trace_add("write", _on_key_change)

        # Toggle show/hide key
        def _toggle_key_vis():
            ai_key_entry.configure(
                show="" if ai_key_entry.cget("show") == "*" else "*")
        tk.Button(r_ai1, text="👁",
                  command=_toggle_key_vis,
                  bg=C["panel"], fg=C["text"], font=self._fd,
                  relief=tk.FLAT, cursor="hand2").pack(side=tk.LEFT)

        r_ai2 = self._row(grp_ai, pady=(0, self._px(3)))
        self._label(r_ai2, "Model:")
        self._bsod_ai_model_var = tk.StringVar(value="gemini-1.5-flash")
        ttk.Combobox(r_ai2, textvariable=self._bsod_ai_model_var,
                     values=["gemini-1.5-flash",
                             "gemini-1.5-flash-8b",
                             "gemini-2.0-flash",
                             "gemini-2.0-flash-lite",
                             "gemini-1.5-pro"],
                     state="readonly", width=26,
                     font=self._fn).pack(side=tk.LEFT, padx=(0, self._px(6)))

        r_ai3 = self._row(grp_ai, pady=(0, self._px(6)))
        b_ai_analyze = self._btn(r_ai3, "🤖 Phân tích BSOD bằng AI",
                                 self._bsod_ai_analyze, accent=True)
        b_ai_explain = self._btn(r_ai3, "💬 Giải thích kết quả",
                                 self._bsod_ai_explain)
        b_ai_save    = self._btn(r_ai3, "💾 Lưu báo cáo AI",
                                 self._bsod_ai_save_report)

        # ── Log widget ────────────────────────────────────────
        self.log_bsod = self._log_widget(lf_left, color="#f87171", height=10)

        # ════════ CỘT PHẢI — Checklist ════════
        tk.Label(lf_right,
                 text="  Quy trình 4 bước xử lý BSOD chuyên nghiệp",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(
            anchor=tk.W, padx=px(6), pady=(px(4), 0))

        CHECKLIST_BSOD = [
            ("🔵 Bước 1 — Đọc mã lỗi",       [
                "📂 Quét file Minidump mới nhất",
                "📋 Xem Event Log Critical (ID 41)",
                "🔍 Phân tích Dump → tìm driver gây lỗi",
            ]),
            ("🔌 Bước 2 — Khoanh vùng Driver", [
                "📋 Liệt kê driver bên thứ 3",
                "⚠ Kiểm tra driver chưa ký số",
                "💡 Gỡ hoặc cập nhật driver nghi vấn",
            ]),
            ("🛠 Bước 3 — Sửa hệ thống",      [
                "💾 Tạo Restore Point trước khi sửa",
                "🔺 Chạy Tam Giác Vàng (DISM→SFC)",
                "🔐 Nếu cần: boot Safe Mode để gỡ driver",
            ]),
            ("🩺 Bước 4 — Kiểm tra phần cứng", [
                "🔋 Chạy mdsched kiểm tra RAM",
                "💿 Xem S.M.A.R.T trạng thái ổ cứng",
                "🌡 Kiểm tra nhiệt độ CPU/GPU",
            ]),
        ]

        self._bsod_check_vars = []
        for step_title, items in CHECKLIST_BSOD:
            sf = tk.LabelFrame(lf_right,
                text=f"  {step_title}  ",
                bg=C["panel"], fg=C["accent"], font=self._fnb,
                bd=1, relief=tk.GROOVE)
            sf.pack(fill=tk.X, padx=px(6), pady=px(3))
            for item in items:
                var = tk.BooleanVar(value=False)
                self._bsod_check_vars.append(var)
                tk.Checkbutton(sf, text=item, variable=var,
                               bg=C["panel"], fg=C["text"],
                               selectcolor=C["bg"],
                               activebackground=C["panel"],
                               font=self._fd, anchor=tk.W,
                               command=self._bsod_update_progress).pack(
                    fill=tk.X, padx=px(8), pady=1)

        # Progress bar
        prog_frame = tk.Frame(lf_right, bg=C["panel"])
        prog_frame.pack(fill=tk.X, padx=px(6), pady=px(6))
        self._bsod_prog_lbl = tk.StringVar(value="0 / 12 bước hoàn thành")
        tk.Label(prog_frame, textvariable=self._bsod_prog_lbl,
                 bg=C["panel"], fg=C["accent"], font=self._fnb).pack(anchor=tk.W)
        self._bsod_prog_var = tk.IntVar(value=0)
        ttk.Progressbar(prog_frame, variable=self._bsod_prog_var,
                        maximum=12, length=200).pack(fill=tk.X, pady=(2, 0))
        self._btn(prog_frame, "↺ Reset checklist",
                  lambda: [v.set(False) for v in self._bsod_check_vars]
                          or self._bsod_update_progress(),
                  side=tk.RIGHT)

        # Bottom bar
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_bsod))
        self._btn(bot, "📂 Mở Minidump Folder",
                  lambda: run_cmd(r'explorer C:\Windows\Minidump', timeout=5),
                  side=tk.RIGHT)

    def _bsod_update_progress(self):
        done  = sum(1 for v in self._bsod_check_vars if v.get())
        total = len(self._bsod_check_vars)
        self._bsod_prog_lbl.set(f"{done} / {total} bước hoàn thành")
        self._bsod_prog_var.set(done)

    # ── BSOD: Minidump scanner ─────────────────────────────────

    def _bsod_scan_dumps(self):
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📂 Quét Minidump files …")
            dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
            if not dump_dir.exists():
                self.log(log_w, f"  ⚠ Thư mục không tồn tại: {dump_dir}")
                self.log(log_w, "  💡 Có thể chưa có BSOD, hoặc Dump bị tắt trong System Properties.")
                return
            dumps = sorted(dump_dir.glob("*.dmp"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            if not dumps:
                self.log(log_w, "  ✅ Không tìm thấy file .dmp — máy chưa bị BSOD gần đây.")
                return
            self.log(log_w, f"  Tìm thấy {len(dumps)} file dump:")
            self.log(log_w, "─" * 52)
            for i, p in enumerate(dumps[:15]):
                import time as _t
                mtime = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                size  = fmt_size(p.stat().st_size)
                marker = " ← MỚI NHẤT" if i == 0 else ""
                self.log(log_w, f"  {'🔴' if i==0 else '🔵'} {p.name:<32} {mtime}  {size}{marker}")
            if len(dumps) > 15:
                self.log(log_w, f"  … và {len(dumps)-15} file cũ hơn")
            self.log(log_w, "─" * 52)
            self.log(log_w, f"  💡 File mới nhất: {dumps[0]}")
            self.log(log_w, "  💡 Dùng [🔍 Phân tích Dump] để đọc mã lỗi từ file này.")
            log_event(f"BSOD scan: {len(dumps)} dumps found, latest={dumps[0].name}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_analyze_dump(self):
        """
        Phân tích Minidump:
        1. Parse binary MINIDUMP_HEADER → walk stream directory →
           ExceptionStream (type 6) → lấy ExceptionCode = BugCheck code
        2. Walk ModuleListStream (type 4) → lấy tên module đầu tiên (crash driver)
        3. Fallback: EventLog ID 1001 (không filter provider — Win10/11 compatible)
        4. Fallback: EventLog ID 6008 (unexpected shutdown)
        """
        log_w = self.log_bsod

        # ── Inline Minidump parser ────────────────────────────────────
        def _parse_dmp(path: Path) -> dict:
            """
            Parse MDMP binary. Trả về:
              valid, bugcheck_code, crash_module, timestamp, error
            """
            import struct as _s
            res = {"valid": False, "bugcheck_code": None,
                   "crash_module": None, "timestamp": 0, "error": None}
            try:
                with open(path, "rb") as fh:
                    # Đọc tối đa 4 MB — đủ cho stream directory + module list
                    data = fh.read(4 * 1024 * 1024)
                if len(data) < 32:
                    res["error"] = "File quá nhỏ"; return res
                if data[:4] != b"MDMP":
                    # Một số dump bị nén hoặc có page header — thử tìm MDMP bên trong
                    idx = data.find(b"MDMP")
                    if idx > 0:
                        data = data[idx:]
                    else:
                        res["error"] = f"Signature không hợp lệ: {data[:4].hex()}"
                        return res
                res["valid"]     = True
                res["timestamp"] = _s.unpack_from("<I", data, 20)[0]
                num_streams      = _s.unpack_from("<I", data, 8)[0]
                dir_rva          = _s.unpack_from("<I", data, 12)[0]

                modules_rva = None
                for i in range(min(num_streams, 64)):
                    off = dir_rva + i * 12
                    if off + 12 > len(data): break
                    stype = _s.unpack_from("<I", data, off)[0]
                    ssize = _s.unpack_from("<I", data, off + 4)[0]
                    srva  = _s.unpack_from("<I", data, off + 8)[0]

                    # ExceptionStream (type 6)
                    # ExceptionInformation[0] at srva+40 = actual BugCheck stop code
                    if stype == 6 and srva + 48 <= len(data):
                        exc_code = _s.unpack_from("<I", data, srva + 8)[0]
                        bugcheck = _s.unpack_from("<Q", data, srva + 40)[0]
                        code = bugcheck if 0 < bugcheck <= 0x1FF else exc_code
                        if code:
                            res["bugcheck_code"] = f"0x{code:08X}"

                    # ModuleListStream (type 4)
                    if stype == 4:
                        modules_rva = srva

                # Extract crash module from ModuleListStream
                if modules_rva is not None and modules_rva + 4 <= len(data):
                    num_mods = _s.unpack_from("<I", data, modules_rva)[0]
                    # Each MINIDUMP_MODULE = 108 bytes; ModuleNameRva at offset 56 in entry
                    for m in range(min(num_mods, 32)):
                        entry_off = modules_rva + 4 + m * 108
                        if entry_off + 60 > len(data): break
                        name_rva = _s.unpack_from("<I", data, entry_off + 56)[0]
                        if name_rva + 4 > len(data): continue
                        name_len = _s.unpack_from("<I", data, name_rva)[0]
                        if 0 < name_len < 512 and name_rva + 4 + name_len <= len(data):
                            try:
                                name = data[name_rva+4:name_rva+4+name_len].decode(
                                    "utf-16-le", errors="replace")
                                short = name.replace("\\", "/").split("/")[-1].strip()
                                if short and short.lower() not in ("ntoskrnl.exe", "hal.dll", ""):
                                    res["crash_module"] = short
                                    break
                            except Exception:
                                pass

                # Last resort: regex scan raw bytes for stop code pattern
                if not res["bugcheck_code"]:
                    import re as _re
                    # BSOD stop codes: 0x0000xxxx or 0xCxxxxxx — look for 4-byte aligned
                    for m in _re.finditer(b"\x00\x00[\x00-\x01][\x00-\x01]", data[:65536]):
                        off = m.start()
                        if off % 4 == 0:
                            val = _s.unpack_from("<I", data, off)[0]
                            if 0x00000001 <= val <= 0x000001FF:
                                res["bugcheck_code"] = f"0x{val:08X}"
                                break

            except Exception as e:
                res["error"] = str(e)
            return res

        # ── BugCheck → giải thích + hướng xử lý ─────────────────────
        BUGCHECK_DB = {
            "0x0000001A": ("MEMORY_MANAGEMENT",         "Kiểm tra RAM: [🔋 mdsched]"),
            "0x0000000A": ("IRQL_NOT_LESS_OR_EQUAL",    "Driver lỗi: [📋 Driver bên thứ 3]"),
            "0x0000003B": ("SYSTEM_SERVICE_EXCEPTION",  "Driver/phần mềm: [⚠ Driver chưa ký số]"),
            "0x00000050": ("PAGE_FAULT_IN_NONPAGED_AREA","RAM hoặc driver: chạy mdsched + kiểm tra driver"),
            "0x0000007E": ("SYSTEM_THREAD_EXCEPTION",   "Driver: cập nhật hoặc gỡ driver nghi vấn"),
            "0x000000EF": ("CRITICAL_PROCESS_DIED",     "File hệ thống: [🔺 Tam Giác Vàng]"),
            "0x0000007F": ("UNEXPECTED_KERNEL_MODE_TRAP","RAM/CPU: kiểm tra RAM + nhiệt độ"),
            "0x000000D1": ("DRIVER_IRQL_NOT_LESS_OR_EQUAL","Driver: [📋 Driver bên thứ 3]"),
            "0x000000C5": ("DRIVER_CORRUPTED_EXPOOL",   "Driver lỗi: [🔍 Driver Integrity Check]"),
            "0x0000009F": ("DRIVER_POWER_STATE_FAILURE", "Driver nguồn: cập nhật driver"),
            "0x00000133": ("DPC_WATCHDOG_VIOLATION",    "Driver hoặc SSD firmware: cập nhật driver"),
            "0x0000001E": ("KMODE_EXCEPTION_NOT_HANDLED","Driver hoặc phần mềm lỗi"),
            "0xC000021A": ("STATUS_SYSTEM_PROCESS_TERMINATED","File hệ thống: [🔺 Tam Giác Vàng]"),
            "0xC0000034": ("STATUS_OBJECT_NAME_NOT_FOUND","File boot bị thiếu: sửa bootloader"),
        }

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🔍 Phân tích Dump — tìm nguyên nhân BSOD …")

            dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
            dumps = (sorted(dump_dir.glob("*.dmp"),
                            key=lambda p: p.stat().st_mtime, reverse=True)
                     if dump_dir.exists() else [])

            found_code = None

            # ── Bước 1: Parse Minidump binary ────────────────────────
            if dumps:
                latest = dumps[0]
                self.log(log_w, f"  📂 File: {latest.name}  ({fmt_size(latest.stat().st_size)})")
                self.log(log_w,
                    f"  🕐 BSOD lúc: {datetime.fromtimestamp(latest.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')}")
                res = _parse_dmp(latest)
                if res["valid"]:
                    self.log(log_w, "  ✅ Minidump hợp lệ (MDMP)")
                    if res["bugcheck_code"]:
                        found_code = res["bugcheck_code"]
                        self.log(log_w, f"  🔴 BugCheck Code : {found_code}")
                    if res["crash_module"]:
                        self.log(log_w, f"  🔌 Crash Module  : {res['crash_module']}")
                        log_event(f"BSOD crash module: {res['crash_module']}", "WARNING")
                    if res["error"]:
                        self.log(log_w, f"  ⚠ {res['error']}")
                else:
                    self.log(log_w, f"  ⚠ Không parse được: {res['error']}")
                    self.log(log_w, "  → Thử đọc từ Event Log …")

            # ── Bước 2: EventLog ID 1001 (Win10/11 compatible) ───────
            self.log(log_w, "")
            self.log(log_w, "  📋 Event Log — BugCheck (ID 1001, 6008) …")
            ps = r"""
# ID 1001 = BugCheck / WER (không filter provider — tương thích Win10/11)
$ev1001 = Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001} `
    -MaxEvents 5 -EA SilentlyContinue
# ID 6008 = Unexpected shutdown
$ev6008 = Get-WinEvent -FilterHashtable @{LogName='System'; Id=6008} `
    -MaxEvents 3 -EA SilentlyContinue

($ev1001 + $ev6008) | Sort-Object TimeCreated -Descending | ForEach-Object {
    $code = if($_.Message -match '0x[0-9A-Fa-f]{8,16}') { $Matches[0] } else { '' }
    $line1 = ($_.Message -split "`n" | Select-Object -First 2) -join ' '
    "EVT|{0}|{1}|{2}|{3}" -f $_.TimeCreated.ToString('yyyy-MM-dd HH:mm'),$_.Id,$code,$line1
}
"""
            rc, out = run_ps(ps, timeout=30)
            evt_lines = [l for l in (out or "").splitlines() if l.startswith("EVT|")]

            if not evt_lines and rc == 127:
                # Fallback: wevtutil
                _, out2 = run_cmd(
                    r'wevtutil qe System /c:10 /rd:true /f:text'
                    r' /q:"*[System[(EventID=1001 or EventID=6008)]]"',
                    timeout=20)
                for line in (out2 or "").splitlines():
                    if line.strip():
                        self.log(log_w, f"  {line}")

            for raw in evt_lines[:6]:
                parts = raw.split("|", 4)
                if len(parts) < 4: continue
                ts, evtid, code, msg = parts[1], parts[2], parts[3], parts[4] if len(parts) > 4 else ""
                icon = "🔴" if evtid == "1001" else "🟠"
                self.log(log_w, f"  {icon} [{ts}] ID={evtid}  {code}  {msg[:60]}")
                if code and not found_code:
                    found_code = code
                    log_event(f"BSOD from EventLog: {code}", "WARNING")

            # ── Bước 3: Tra cứu BugCheck → gợi ý ────────────────────
            if found_code:
                self.log(log_w, "")
                self.log(log_w, "─" * 52)
                code_upper = found_code.upper()
                # Normalize: "0x0000001a" → "0x0000001A"
                try:
                    code_norm = f"0x{int(found_code, 16):08X}"
                except Exception:
                    code_norm = code_upper
                if code_norm in BUGCHECK_DB:
                    name, action = BUGCHECK_DB[code_norm]
                    self.log(log_w, f"  📖 {code_norm} = {name}")
                    self.log(log_w, f"  ⚡ Hướng xử lý: {action}")
                else:
                    self.log(log_w, f"  📖 {code_norm} — tra cứu tại: learn.microsoft.com/bug-check")
                log_event(f"BSOD BugCheck: {code_norm}")
            elif not dumps:
                self.log(log_w, "  ✅ Không có Minidump — máy chưa bị BSOD hoặc dump bị tắt.")
                self.log(log_w, "  💡 Bật dump: System Properties → Advanced → Startup & Recovery")
            else:
                self.log(log_w, "  ⚠ Không tìm được mã lỗi qua cả 2 phương pháp.")
                self.log(log_w, "  💡 Dùng WinDbg: windbg -z "" + str(dumps[0]) + """)

            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: AI Analysis ─────────────────────────────────────

    def _call_gemini_with_backoff(
            self,
            url: str,
            payload: bytes,
            log_w,
            max_retries: int = 5) -> dict | None:
        """
        [AI v5.17] Gọi Gemini API với Exponential Backoff + Jitter chuẩn Google.
        - base_delay=1s, max_delay=64s, max_retries=5
        - Jitter ±20% để tránh thundering herd khi nhiều instance cùng retry
        - Đọc Retry-After header nếu API trả về (ưu tiên hơn backoff formula)
        - HTTP 429: retry. Các lỗi khác: raise ngay.
        Trả về dict response JSON hoặc None nếu hết retry.
        """
        import ssl as _ssl
        import urllib.request as _ur
        import urllib.error as _ue
        import json as _json

        ctx_ssl = _ssl.create_default_context()
        base_delay = 1.0
        max_delay  = 64.0

        for attempt in range(max_retries + 1):
            req = _ur.Request(
                url,
                data    = payload,
                headers = {"Content-Type": "application/json"},
                method  = "POST",
            )
            try:
                with _ur.urlopen(req, context=ctx_ssl, timeout=60) as resp:
                    return _json.loads(resp.read())

            except _ue.HTTPError as e:
                if e.code == 429 and attempt < max_retries:
                    # Đọc Retry-After header nếu server cung cấp
                    retry_after = e.headers.get("Retry-After", None)
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except ValueError:
                            wait = base_delay * (2 ** attempt)
                    else:
                        # Exponential backoff + ±20% jitter
                        wait = min(base_delay * (2 ** attempt), max_delay)
                        wait *= (0.8 + 0.4 * random.random())
                    self.log(log_w,
                        f"  ⏳ Rate limit 429 (lần {attempt+1}/{max_retries}). "
                        f"Thử lại sau {wait:.1f}s…")
                    time.sleep(wait)
                    continue
                # Lỗi khác hoặc hết retry — raise để caller xử lý
                raise

        return None  # hết max_retries

    def _bsod_estimate_tokens(self, text: str) -> int:
        """
        [AI v5.17] Ước tính số token của text.
        Rule of thumb: 1 token ≈ 4 ký tự tiếng Anh, ~2.5 ký tự tiếng Việt.
        Dùng mức bảo thủ 3 ký tự/token để tránh undercount với tiếng Việt.
        """
        return max(1, len(text) // 3)

    def _bsod_build_prompt_safe(self, ctx: dict, max_tokens: int = 6500) -> str:
        """
        [AI v5.17] Xây dựng prompt với token budget — tránh HTTP 400 overflow.
        Thứ tự ưu tiên giữ lại (cao → thấp):
          1. Header + OS info + BugCheck + Module  (luôn giữ)
          2. Dump files (tối đa 5 file mới nhất)
          3. Event log (tối đa 8 entries, cắt bớt nếu cần)
          4. Driver list (tối đa 10 driver nghi vấn)
          5. Yêu cầu phân tích (luôn giữ)
        """
        os_info  = ctx.get("os_info",       "N/A")
        ram_info = ctx.get("ram_info",       "N/A")
        bugcheck = ctx.get("bugcheck_code",  "Unknown")
        module   = ctx.get("crash_module",   "Unknown")

        header = (
            f"Bạn là chuyên gia Windows System Engineering. "
            f"Phân tích BSOD sau và đưa ra hướng xử lý cụ thể.\n\n"
            f"## Thông tin hệ thống\n"
            f"- OS      : {os_info}\n"
            f"- RAM     : {ram_info}\n"
            f"- BugCheck: {bugcheck}\n"
            f"- Module  : {module}\n"
        )
        footer = (
            f"\n## Yêu cầu phân tích\n"
            f"1. **Giải thích** mã lỗi {bugcheck} — tên đầy đủ và ý nghĩa\n"
            f"2. **Nguyên nhân** có khả năng cao nhất\n"
            f"3. **Quy trình xử lý** từng bước\n"
            f"4. **Phòng ngừa** — tránh BSOD tương tự\n"
            f"5. **Khi nào cần thay phần cứng**\n\n"
            f"Trả lời bằng tiếng Việt, ngắn gọn và thực tế."
        )
        budget = max_tokens - self._bsod_estimate_tokens(header) \
                            - self._bsod_estimate_tokens(footer) - 100
        parts = []

        # Dump files — tối đa 5
        dumps = ctx.get("dumps", [])[:5]
        if dumps:
            dump_str = "\n".join(
                f"  {d.get('name','?')} | {d.get('time','?')} | "
                f"BugCheck={d.get('bugcheck','?')} | "
                f"Module={d.get('module','?')}"
                for d in dumps
            )
            section = f"\n## Minidump files (mới nhất trước)\n{dump_str}\n"
            cost = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)
                budget -= cost

        # Event log — tối đa 8, cắt nếu cần
        events = ctx.get("event_log", [])[:8]
        while events:
            evt_str  = "\n".join(str(e) for e in events)
            section  = f"\n## Event Log (7 ngày qua)\n{evt_str}\n"
            cost     = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)
                budget -= cost
                break
            events = events[:max(1, len(events) - 2)]  # cắt bớt 2 entry

        # Driver list — tối đa 10
        drivers = ctx.get("third_party_drivers", [])[:10]
        if drivers:
            drv_str = "\n".join(str(d) for d in drivers)
            section = f"\n## Driver bên thứ 3 đang chạy\n{drv_str}\n"
            cost    = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)

        return header + "".join(parts) + footer

    def _validate_gemini_key(self, raw: str) -> tuple[str, str]:
        """
        Validate và sanitize Gemini API key.
        Trả về (clean_key, error_msg).
        error_msg = "" nếu hợp lệ.
        """
        import re as _re
        # Strip whitespace và control characters
        key = _re.sub(r"[\x00-\x1f\x7f\s]", "", raw)
        if not key:
            return "", "API Key trống!"
        if not key.startswith("AIza"):
            return "", (
                f"API Key không hợp lệ!\n\n"
                f"  Key Gemini phải bắt đầu bằng \'AIza\'\n"
                f"  Bạn nhập: {key[:20]!r}{'…' if len(key)>20 else ''}\n\n"
                f"  Lấy key tại: aistudio.google.com → Get API key"
            )
        if len(key) < 30:
            return "", f"API Key quá ngắn ({len(key)} ký tự, cần ~39)."
        if not _re.match(r"^[A-Za-z0-9_\-]+$", key):
            bad = _re.findall(r"[^A-Za-z0-9_\-]", key)[:5]
            return "", (
                f"API Key chứa ký tự không hợp lệ: {bad}\n"
                f"Có thể bạn đã paste nhầm nội dung khác vào ô API Key."
            )
        return key, ""

    def _bsod_collect_context(self) -> dict:
        """
        Thu thập toàn bộ thông tin BSOD hiện có để gửi cho AI:
        - Minidump files list + parse result của file mới nhất
        - Event log (ID 1001, 6008, 41) trong 7 ngày qua
        - OS info, RAM, driver bên thứ 3
        Trả về dict sẵn sàng để format thành prompt.
        """
        import struct as _s

        ctx = {
            "dumps":          [],
            "bugcheck_code":  None,
            "crash_module":   None,
            "event_log":      [],
            "os_info":        "",
            "ram_info":       "",
            "third_party_drv": [],
            "error":          None,
        }

        # ── Minidumps ──────────────────────────────────────────
        dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
        if dump_dir.exists():
            dumps = sorted(dump_dir.glob("*.dmp"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            for d in dumps[:5]:
                ctx["dumps"].append({
                    "name":  d.name,
                    "size":  fmt_size(d.stat().st_size),
                    "mtime": datetime.fromtimestamp(d.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })

        # ── Parse newest dump ──────────────────────────────────
        if ctx["dumps"]:
            latest_path = dump_dir / ctx["dumps"][0]["name"]
            try:
                with open(latest_path, "rb") as fh:
                    data = fh.read(4 * 1024 * 1024)
                if data[:4] == b"MDMP":
                    num_streams = _s.unpack_from("<I", data, 8)[0]
                    dir_rva     = _s.unpack_from("<I", data, 12)[0]
                    for i in range(min(num_streams, 64)):
                        off = dir_rva + i * 12
                        if off + 12 > len(data): break
                        stype = _s.unpack_from("<I", data, off)[0]
                        srva  = _s.unpack_from("<I", data, off + 8)[0]
                        if stype == 6 and srva + 48 <= len(data):
                            # MINIDUMP_EXCEPTION_STREAM layout:
                            #   +0  ThreadId (4), +4 align (4)
                            #   +8  ExceptionCode (4) ← generic (0x80000003 for BSOD)
                            #   +12 ExceptionFlags (4), +16 ExceptionRecord ptr (8)
                            #   +24 ExceptionAddress (8), +32 NumberParameters (4), +36 align (4)
                            #   +40 ExceptionInformation[0] (8) ← ACTUAL BugCheck code
                            exc_code = _s.unpack_from("<I", data, srva + 8)[0]
                            bugcheck = _s.unpack_from("<Q", data, srva + 40)[0]
                            # Prefer ExceptionInformation[0] (real BugCheck stop code)
                            # Fall back to ExceptionCode if bugcheck looks wrong
                            code = bugcheck if 0 < bugcheck <= 0x1FF else exc_code
                            if code and code not in (0x80000003, 0xC0000005, 0):
                                ctx["bugcheck_code"] = f"0x{code:08X}"
                            elif code:
                                ctx["bugcheck_code"] = f"0x{code:08X}"
                        if stype == 4 and srva + 4 <= len(data):
                            num_mods = _s.unpack_from("<I", data, srva)[0]
                            for m in range(min(num_mods, 32)):
                                entry_off = srva + 4 + m * 108
                                if entry_off + 60 > len(data): break
                                name_rva = _s.unpack_from("<I", data, entry_off + 56)[0]
                                if name_rva + 4 > len(data): continue
                                name_len = _s.unpack_from("<I", data, name_rva)[0]
                                if 0 < name_len < 512 and name_rva + 4 + name_len <= len(data):
                                    try:
                                        name = data[name_rva+4:name_rva+4+name_len].decode(
                                            "utf-16-le", errors="replace")
                                        short = name.replace("\\", "/").split("/")[-1].strip()
                                        if short and short.lower() not in ("ntoskrnl.exe","hal.dll",""):
                                            ctx["crash_module"] = short
                                            break
                                    except Exception:
                                        pass
            except Exception as e:
                ctx["error"] = str(e)

        # ── Event Log (PS) ─────────────────────────────────────
        ps_evt = r"""
$since = (Get-Date).AddDays(-7)
$evts = @()
$evts += Get-WinEvent -FilterHashtable @{LogName='System';Id=1001;StartTime=$since} -MaxEvents 5 -EA SilentlyContinue
$evts += Get-WinEvent -FilterHashtable @{LogName='System';Id=6008;StartTime=$since} -MaxEvents 3 -EA SilentlyContinue
$evts += Get-WinEvent -FilterHashtable @{
    LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=$since
} -MaxEvents 5 -EA SilentlyContinue
$evts | Sort-Object TimeCreated -Descending | ForEach-Object {
    $code = if($_.Message -match '0x[0-9A-Fa-f]{8}'){$Matches[0]}else{''}
    "EVT|$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm'))|$($_.Id)|$code|$($_.Message.Split([char]10)[0])"
}
"""
        rc, out = run_ps(ps_evt, timeout=20)
        for line in (out or "").splitlines():
            if line.startswith("EVT|"):
                parts = line.split("|", 4)
                if len(parts) >= 4:
                    ctx["event_log"].append({
                        "time":    parts[1],
                        "id":      parts[2],
                        "code":    parts[3],
                        "message": parts[4][:120] if len(parts) > 4 else "",
                    })
                    if parts[3] and not ctx["bugcheck_code"]:
                        ctx["bugcheck_code"] = parts[3]

        # ── OS + RAM ───────────────────────────────────────────
        ps_hw = r"""
$os  = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,OSArchitecture
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores
$ram = (Get-CimInstance Win32_PhysicalMemory | Measure-Object -Property Capacity -Sum).Sum / 1GB
"OS|$($os.Caption) $($os.Version) Build=$($os.BuildNumber) $($os.OSArchitecture)"
"CPU|$($cpu.Name) ($($cpu.NumberOfCores) cores)"
"RAM|$([math]::Round($ram,1)) GB"
"""
        _, hw_out = run_ps(ps_hw, timeout=15)
        for line in (hw_out or "").splitlines():
            if line.startswith("OS|"):
                ctx["os_info"] = line[3:].strip()
            elif line.startswith("RAM|"):
                ctx["ram_info"] = line[4:].strip()

        # ── Third-party drivers ────────────────────────────────
        _, drv_out = run_cmd("driverquery /fo csv /v 2>nul", timeout=20)
        for line in (drv_out or "").splitlines()[:60]:
            if line and "Microsoft" not in line and not line.startswith('"Module'):
                parts = line.split(",")
                if parts:
                    ctx["third_party_drv"].append(parts[0].strip('"'))
        ctx["third_party_drv"] = ctx["third_party_drv"][:20]

        return ctx

    def _bsod_build_prompt(self, ctx: dict, mode: str = "full") -> str:
        """
        Tạo prompt gửi Claude dựa trên context thu thập được.
        mode = "full"    → phân tích đầy đủ + hướng xử lý
        mode = "explain" → giải thích ngắn gọn bằng tiếng Việt
        """
        bugcheck = ctx.get("bugcheck_code") or "Không xác định"
        module   = ctx.get("crash_module")  or "Không xác định"
        os_info  = ctx.get("os_info")       or "Không rõ"
        ram_info = ctx.get("ram_info")      or "Không rõ"

        # Format event log
        evt_lines = []
        for e in ctx.get("event_log", [])[:6]:
            evt_lines.append(
                f"  - [{e['time']}] EventID={e['id']} Code={e['code']}  {e['message'][:80]}")
        evt_str = "\n".join(evt_lines) if evt_lines else "  (Không có)"

        # Format dumps
        dump_lines = []
        for d in ctx.get("dumps", [])[:3]:
            dump_lines.append(f"  - {d['name']}  ({d['size']})  {d['mtime']}")
        dump_str = "\n".join(dump_lines) if dump_lines else "  (Không có file .dmp)"

        # Format drivers
        drv_str = ", ".join(ctx.get("third_party_drv", [])[:15]) or "(Không có)"

        if mode == "explain":
            return (
                f"Hãy giải thích ngắn gọn bằng tiếng Việt (dễ hiểu, không cần kiến thức kỹ thuật):\n\n"
                f"Máy tính bị lỗi màn xanh (BSOD) với mã lỗi: **{bugcheck}**\n"
                f"Driver liên quan: {module}\n\n"
                f"Hãy trả lời:\n"
                f"1. Lỗi này có nghĩa là gì (1-2 câu)?\n"
                f"2. Nguyên nhân phổ biến nhất là gì?\n"
                f"3. Người dùng cần làm gì ngay bây giờ (3 bước đơn giản nhất)?"
            )

        return f"""Bạn là chuyên gia Windows System Engineering. Hãy phân tích sự cố BSOD sau và đưa ra hướng xử lý cụ thể.

## Thông tin hệ thống
- OS      : {os_info}
- RAM     : {ram_info}
- BugCheck: {bugcheck}
- Module  : {module}

## Minidump files (mới nhất trước)
{dump_str}

## Event Log (7 ngày qua)
{evt_str}

## Driver bên thứ 3 đang chạy
{drv_str}

## Yêu cầu phân tích
1. **Giải thích** mã lỗi {bugcheck} — tên đầy đủ và ý nghĩa kỹ thuật
2. **Nguyên nhân** có khả năng cao nhất dựa trên module "{module}" và driver list
3. **Quy trình xử lý** từng bước (ưu tiên theo hiệu quả):
   - Bước ngay lập tức (không cần restart)
   - Bước cần restart hoặc Safe Mode
   - Bước kiểm tra phần cứng nếu cần
4. **Phòng ngừa** — cách tránh BSOD tương tự trong tương lai
5. **Khi nào cần thay phần cứng** (nếu có)

Trả lời bằng tiếng Việt, ngắn gọn và thực tế. Ưu tiên các lệnh/thao tác cụ thể.
"""

    def _bsod_ai_analyze(self):
        """
        [AI v5.17] Thu thập context → xây dựng prompt an toàn (token-bounded)
        → gọi Gemini với Exponential Backoff → hiển thị kết quả.
        Dùng urllib stdlib — không cần thư viện ngoài.
        """
        raw_key = self._bsod_ai_key_var.get()
        api_key, key_err = self._validate_gemini_key(raw_key)
        if key_err:
            messagebox.showwarning("API Key không hợp lệ", key_err)
            return

        model = self._bsod_ai_model_var.get().strip() or "gemini-1.5-flash"
        log_w = self.log_bsod

        def task():
            import json as _json

            self.log(log_w, "═" * 52)
            self.log(log_w, "🤖 AI Analysis — Gemini đang phân tích BSOD …")
            self.log(log_w, f"   Model: {model}")
            self.log(log_w, "─" * 52)

            # Thu thập context
            self.log(log_w, "  📊 Thu thập thông tin hệ thống …")
            ctx = self._bsod_collect_context()
            self._bsod_last_ctx = ctx

            self.log(log_w, f"  BugCheck: {ctx.get('bugcheck_code') or '?'}")
            self.log(log_w, f"  Module  : {ctx.get('crash_module')  or '?'}")
            self.log(log_w, f"  Dumps   : {len(ctx.get('dumps', []))} files")
            self.log(log_w, f"  Events  : {len(ctx.get('event_log', []))} entries")

            # [AI v5.17] Dùng safe prompt — tự động truncate nếu quá giới hạn token
            prompt = self._bsod_build_prompt_safe(ctx, max_tokens=6500)
            est_tokens = self._bsod_estimate_tokens(prompt)
            self.log(log_w, f"  Prompt  : ~{est_tokens} tokens (giới hạn 6500)")
            self.log(log_w, "")
            self.log(log_w, "  ⏳ Đang gọi Gemini API …")
            self.log(log_w, "─" * 52)

            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            payload = _json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "maxOutputTokens": 1500,
                    "temperature":     0.3,
                },
            }).encode("utf-8")

            try:
                # [AI v5.17] Exponential Backoff thay hard-coded sleep
                data = self._call_gemini_with_backoff(url, payload, log_w)

                if data is None:
                    self.log(log_w, "  ❌ Hết lượt thử (max_retries). Thử lại sau.")
                    return

                if "error" in data:
                    err = data["error"]
                    self.log(log_w,
                        f"  ❌ API lỗi {err.get('code','?')}: "
                        f"{err.get('message','?')[:200]}")
                    log_event(f"Gemini API error: {err}", "ERROR")
                    return

                reply = ""
                for cand in data.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        reply += part.get("text", "")

                self._bsod_last_ai_reply = reply

                self.log(log_w, "🤖 Gemini AI Analysis:")
                self.log(log_w, "")
                for line in reply.splitlines():
                    self.log(log_w, f"  {line}")

                meta = data.get("usageMetadata", {})
                self.log(log_w, "")
                self.log(log_w, "─" * 52)
                self.log(log_w,
                    f"  📊 Tokens: in={meta.get('promptTokenCount',0)}  "
                    f"out={meta.get('candidatesTokenCount',0)}")
                self.log(log_w, "═" * 52)
                log_event(
                    f"Gemini BSOD analysis done. "
                    f"BugCheck={ctx.get('bugcheck_code')}")
                session_record("bsod", "Phân tích BSOD bằng AI (Gemini)",
                               "success",
                               f"BugCheck={ctx.get('bugcheck_code','?')}")

            except Exception as e:
                import urllib.error as _ue
                if isinstance(e, _ue.HTTPError):
                    body = e.read().decode("utf-8", errors="replace")
                    self.log(log_w, f"  ❌ HTTP {e.code}: {body[:300]}")
                    if e.code == 400:
                        self.log(log_w,
                            "  💡 HTTP 400 — model name sai hoặc prompt quá lớn.")
                        self.log(log_w,
                            f"     Prompt hiện tại ~{est_tokens} tokens. "
                            "Thử model gemini-1.5-flash-8b.")
                    elif e.code == 403:
                        self.log(log_w,
                            "  💡 API Key sai hoặc chưa bật tại aistudio.google.com")
                    log_event(f"Gemini API HTTP {e.code}: {body[:80]}", "ERROR")
                else:
                    self.log(log_w, f"  ❌ Lỗi kết nối: {e}")
                    self.log(log_w,
                        "  💡 Kiểm tra Internet và API Key tại aistudio.google.com")
                    log_event(f"Gemini API exception: {e}", "ERROR")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_ai_explain(self):
        """
        Dùng context đã thu thập để gọi Claude với prompt ngắn gọn —
        giải thích cho người dùng không có kiến thức kỹ thuật.
        """
        raw_key = self._bsod_ai_key_var.get()
        api_key, key_err = self._validate_gemini_key(raw_key)
        if key_err:
            messagebox.showwarning("API Key không hợp lệ", key_err); return

        model = self._bsod_ai_model_var.get().strip() or "gemini-1.5-flash"
        log_w = self.log_bsod

        def task():
            import urllib.request, json as _json, ssl

            self.log(log_w, "═" * 52)
            self.log(log_w, "💬 Giải thích BSOD (ngôn ngữ đơn giản) …")

            # Dùng lại context nếu đã có, nếu không thì thu thập mới
            ctx = getattr(self, "_bsod_last_ctx", None) or self._bsod_collect_context()
            self._bsod_last_ctx = ctx
            prompt = self._bsod_build_prompt(ctx, mode="explain")

            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={api_key}")
            payload = _json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 600, "temperature": 0.3},
            }).encode("utf-8")

            req = urllib.request.Request(
                url,
                data    = payload,
                headers = {"Content-Type": "application/json"},
                method  = "POST",
            )
            try:
                ctx_ssl = ssl.create_default_context()
                with urllib.request.urlopen(req, context=ctx_ssl, timeout=30) as resp:
                    data = _json.loads(resp.read())
                if "error" in data:
                    self.log(log_w, f"  ❌ {data['error'].get('message','?')}"); return
                reply = ""
                for cand in data.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        reply += part.get("text", "")
                self.log(log_w, "💬 Giải thích đơn giản:")
                self.log(log_w, "")
                for line in reply.splitlines():
                    self.log(log_w, f"  {line}")
                self.log(log_w, "═" * 52)
                self._bsod_last_ai_reply = reply
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")
                self.log(log_w, f"  ❌ HTTP {e.code}: {body[:200]}")
                if e.code == 403:
                    self.log(log_w, "  💡 API Key sai — lấy tại aistudio.google.com")
                elif e.code == 429:
                    self.log(log_w, "  💡 Vượt quota — thử lại sau 1 phút.")
            except Exception as e:
                self.log(log_w, f"  ❌ {e}")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_ai_save_report(self):
        """
        Lưu báo cáo AI + context vào file .txt trên Desktop.
        """
        reply = getattr(self, "_bsod_last_ai_reply", "")
        ctx   = getattr(self, "_bsod_last_ctx", {})
        if not reply:
            messagebox.showinfo("Chưa có báo cáo",
                "Hãy chạy [🤖 Phân tích BSOD bằng AI] trước!"); return

        ts        = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_dir  = Path.home() / "Desktop"
        save_dir.mkdir(exist_ok=True)
        out_path  = save_dir / f"BSOD_AI_Report_{ts}.txt"

        lines = [
            "=" * 60,
            f"BSOD AI ANALYSIS REPORT — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Generated by KHANHNQ Tool",
            "=" * 60,
            "",
            f"BugCheck Code : {ctx.get('bugcheck_code','?')}",
            f"Crash Module  : {ctx.get('crash_module','?')}",
            f"OS            : {ctx.get('os_info','?')}",
            f"RAM           : {ctx.get('ram_info','?')}",
            "",
            "MINIDUMP FILES:",
            *[f"  - {d['name']}  {d['mtime']}  {d['size']}"
              for d in ctx.get("dumps", [])],
            "",
            "EVENT LOG:",
            *[f"  - [{e['time']}] ID={e['id']} {e['code']}  {e['message'][:80]}"
              for e in ctx.get("event_log", [])],
            "",
            "THIRD-PARTY DRIVERS:",
            f"  {', '.join(ctx.get('third_party_drv',[])[:20])}",
            "",
            "=" * 60,
            "CLAUDE AI ANALYSIS:",
            "=" * 60,
            "",
            reply,
            "",
            "=" * 60,
        ]

        try:
            out_path.write_text("\n".join(lines), encoding="utf-8")
            self.log(self.log_bsod, f"💾 Đã lưu báo cáo: {out_path}")
            log_event(f"BSOD AI report saved: {out_path}")
            if messagebox.askyesno("Lưu thành công",
                    f"Báo cáo đã lưu tại:\n{out_path}\n\nMở ngay?"):
                try: os.startfile(str(out_path))
                except Exception: pass
        except Exception as e:
            self.log(self.log_bsod, f"  ❌ Lỗi lưu file: {e}")

    def _bsod_event_critical(self):
        """Lọc 20 event Error/Critical trong System log 24h qua."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📋 Event Log — Error & Critical (24h qua, tối đa 20) …")
            ps = r"""
$since = (Get-Date).AddHours(-24)
Get-WinEvent -FilterHashtable @{
    LogName='System'; Level=1,2; StartTime=$since
} -MaxEvents 20 -EA SilentlyContinue |
  Sort-Object TimeCreated -Descending |
  ForEach-Object {
    $lv = if($_.Level -eq 1){'CRITICAL'}else{'ERROR'}
    "$($_.TimeCreated.ToString('MM-dd HH:mm'))  [$lv]  ID=$($_.Id)  $($_.ProviderName)  $($_.Message.Split([char]10)[0])"
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127:
                # Fallback: Get-EventLog
                _, out = run_cmd(
                    r'wevtutil qe System /c:20 /rd:true /f:text /q:"*[System[Level<=2]]"',
                    timeout=30)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                for line in lines:
                    icon = "🔴" if "CRITICAL" in line or "Level=1" in line else "🟠"
                    self.log(log_w, f"  {icon} {line}")
            else:
                self.log(log_w, "  ✅ Không có event Critical/Error trong 24h qua.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_kernel_power(self):
        """Kernel-Power Event ID 41 — shutdown bất thường."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "⚡ Kernel-Power (Event ID 41) — tắt máy bất thường …")
            ps = r"""
Get-WinEvent -FilterHashtable @{
    LogName='System'
    ProviderName='Microsoft-Windows-Kernel-Power'
    Id=41
} -MaxEvents 10 -EA SilentlyContinue |
  ForEach-Object {
    "$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'))  ID=41  Kernel-Power  $($_.Message.Split([char]10)[0])"
  }
"""
            rc, out = run_ps(ps, timeout=20)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                self.log(log_w, f"  ⚠ {len(lines)} lần tắt máy bất thường:")
                for line in lines:
                    self.log(log_w, f"  🔴 {line}")
                self.log(log_w, "  💡 ID 41 = mất điện đột ngột hoặc BSOD không ghi được log.")
            else:
                self.log(log_w, "  ✅ Không tìm thấy Kernel-Power ID 41 gần đây.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Hardware Health ──────────────────────────────────

    def _bsod_check_ram(self):
        """Khởi động Windows Memory Diagnostic (mdsched.exe) — lên lịch test RAM."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần quyền Administrator!"); return
        if messagebox.askyesno(
                "Kiểm tra RAM",
                "Lên lịch kiểm tra RAM khi khởi động lại?\n\n"
                "  • Windows Memory Diagnostic sẽ chạy ở lần boot tiếp theo\n"
                "  • Quá trình mất 5–15 phút\n"
                "  • Kết quả hiện sau khi Windows khởi động xong\n\n"
                "Máy sẽ KHÔNG restart ngay. Tiếp tục?"):
            rc, out = run_cmd("mdsched.exe", timeout=10)
            self.log(self.log_bsod, f"🔋 mdsched.exe khởi động (rc={rc})")
            self.log(self.log_bsod, "  💡 Chọn 'Restart now' để test ngay, hoặc 'Next restart'.")
            log_event("mdsched.exe launched for RAM check")

    def _bsod_smart_detail(self):
        """S.M.A.R.T chi tiết hơn — dùng CIM + wmic để lấy status và reallocated sectors."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "💿 S.M.A.R.T — Kiểm tra sức khỏe ổ cứng …")
            ps = r"""
Get-CimInstance -ClassName Win32_DiskDrive |
  Select-Object Index, Model, Size, MediaType, Status,
    @{N='SizeGB';E={[math]::Round($_.Size/1GB,1)}} |
  ForEach-Object {
    $warn = if($_.Status -ne 'OK'){'⚠ CẢNH BÁO!'}else{'✅ OK'}
    "DISK|{0}|{1}|{2}GB|{3}|{4}" -f $_.Index,$_.Model,$_.SizeGB,$_.Status,$warn
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127:
                _, out = run_cmd("wmic diskdrive get Status,Model,Size /format:csv", timeout=20)
            lines = [l for l in (out or "").splitlines() if l.startswith("DISK|")]
            if lines:
                for raw in lines:
                    parts = raw.split("|")
                    if len(parts) >= 6:
                        idx, model, size, status, warn = parts[1], parts[2], parts[3], parts[4], parts[5]
                        self.log(log_w, f"  {warn}  Disk {idx}: {model}  {size}GB  [{status}]")
                        if status != "OK":
                            self.log(log_w, "    ❌ CẢNH BÁO: Ổ cứng có vấn đề — BACKUP DỮ LIỆU NGAY!")
                            log_event(f"SMART WARNING: Disk {idx} {model} status={status}", "WARNING")
            else:
                # Fallback plain output
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
            # Also check WMIC reliability
            self.log(log_w, "")
            self.log(log_w, "  📊 Kiểm tra thêm bằng wmic …")
            _, wout = run_cmd("wmic diskdrive get status", timeout=15)
            for line in (wout or "").splitlines():
                if line.strip():
                    icon = "✅" if "OK" in line else "⚠" if "Status" in line else "❌"
                    self.log(log_w, f"  {icon} {line.strip()}")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_temperature(self):
        """Kiểm tra nhiệt độ CPU qua WMI MSAcpi_ThermalZoneTemperature."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🌡 Nhiệt độ CPU/GPU …")
            ps = r"""
# Method 1: MSAcpi_ThermalZoneTemperature (WMI thermal zones)
$zones = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -EA SilentlyContinue
if ($zones) {
    $zones | ForEach-Object {
        $c = [math]::Round(($_.CurrentTemperature - 2732) / 10, 1)
        $warn = if($c -gt 90){'⚠ QUÁ NÓNG!'}elseif($c -gt 75){'⚠ Cao'}else{'✅ OK'}
        "TEMP|$($_.InstanceName)|$c|$warn"
    }
} else {
    "NOACPI"
}
# Method 2: Win32_PerfFormattedData_Counters_ThermalZoneInformation
$tz = Get-CimInstance -ClassName Win32_PerfFormattedData_Counters_ThermalZoneInformation -EA SilentlyContinue
if ($tz) {
    $tz | ForEach-Object {
        $c = [math]::Round($_.Temperature - 273.15, 1)
        "PERF|$($_.Name)|$c"
    }
}
"""
            rc, out = run_ps(ps, timeout=20)
            found = False
            for line in (out or "").splitlines():
                if line.startswith("TEMP|"):
                    parts = line.split("|")
                    if len(parts) >= 4:
                        name, temp, warn = parts[1], parts[2], parts[3]
                        self.log(log_w, f"  {warn}  {name}: {temp}°C")
                        found = True
                        if float(temp) > 90:
                            log_event(f"Temperature WARNING: {name} = {temp}°C", "WARNING")
                elif line.startswith("PERF|"):
                    parts = line.split("|")
                    if len(parts) >= 3:
                        self.log(log_w, f"  🌡 {parts[1]}: {parts[2]}°C")
                        found = True
                elif line == "NOACPI":
                    self.log(log_w, "  ⚠ WMI ACPI thermal không khả dụng trên máy này.")
            if not found:
                self.log(log_w, "  ⚠ Không đọc được nhiệt độ qua WMI.")
                self.log(log_w, "  💡 Dùng phần mềm như HWiNFO64, Core Temp, hoặc HWMonitor")
                self.log(log_w, "     để đọc nhiệt độ chính xác hơn.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_mem_stress(self):
        """Thông tin về RAM: capacity, speed, slots — stress test hướng dẫn."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "📊 Thông tin RAM chi tiết …")
            ps = r"""
Get-CimInstance -ClassName Win32_PhysicalMemory |
  Select-Object BankLabel,Capacity,Speed,Manufacturer,PartNumber |
  ForEach-Object {
    $gb = [math]::Round($_.Capacity/1GB,1)
    "RAM|$($_.BankLabel)|${gb}GB|$($_.Speed)MHz|$($_.Manufacturer)|$($_.PartNumber)"
  }
"""
            rc, out = run_ps(ps, timeout=15)
            total = 0.0
            for line in (out or "").splitlines():
                if line.startswith("RAM|"):
                    p = line.split("|")
                    if len(p) >= 6:
                        self.log(log_w, f"  🔋 {p[1]}: {p[2]}  @{p[3]}  {p[4].strip()} {p[5].strip()}")
                        try: total += float(p[2].replace("GB",""))
                        except: pass
            if total > 0:
                self.log(log_w, f"  💾 Tổng RAM: {total:.1f} GB")
            self.log(log_w, "  💡 Để stress test RAM: dùng MemTest86 (boot từ USB)")
            self.log(log_w, "     hoặc nhấn [🔋 Kiểm tra RAM (mdsched)] để dùng tool có sẵn.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Driver Integrity ─────────────────────────────────

    def _bsod_third_party_drivers(self):
        """Liệt kê driver không phải Microsoft — nghi vấn gây BSOD."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📋 Driver bên thứ 3 (Non-Microsoft) …")
            ps = r"""
Get-CimInstance -ClassName Win32_SystemDriver |
  Where-Object { $_.State -eq 'Running' -and
                 $_.PathName -notmatch 'Windows\\System32\\drivers' -or
                 ($_.Caption -notmatch 'Microsoft' -and $_.Manufacturer -notmatch 'Microsoft') } |
  Select-Object Name, Caption, Manufacturer, PathName |
  ForEach-Object {
    "DRV|$($_.Name)|$($_.Caption)|$($_.Manufacturer)|$($_.PathName)"
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127 or not any("DRV|" in l for l in (out or "").splitlines()):
                # Fallback: driverquery CSV
                rc, out = run_cmd(
                    'driverquery /v /fo csv 2>nul', timeout=30)
                lines = [l for l in (out or "").splitlines()
                         if l and "Microsoft" not in l and not l.startswith('"Module')]
                self.log(log_w, f"  📋 {len(lines)} driver non-Microsoft (driverquery fallback):")
                for line in lines[:25]:
                    self.log(log_w, f"  🔌 {line[:100]}")
                return

            drv_lines = [l for l in (out or "").splitlines() if l.startswith("DRV|")]
            if drv_lines:
                self.log(log_w, f"  ⚠ {len(drv_lines)} driver bên thứ 3 đang chạy:")
                self.log(log_w, "─" * 52)
                for raw in drv_lines[:30]:
                    p = raw.split("|")
                    if len(p) >= 5:
                        name, caption, mfg, path = p[1], p[2], p[3], p[4]
                        self.log(log_w, f"  🔌 {name:<20} [{mfg.strip() or '?'}]")
                        self.log(log_w, f"     {path.strip()}")
            else:
                self.log(log_w, "  ✅ Không tìm thấy driver bên thứ 3 đang chạy.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_unsigned_drivers(self):
        """Kiểm tra driver chưa ký số bằng sigcheck (nếu có) hoặc PowerShell."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "⚠ Driver chưa ký số (Unsigned Drivers) …")
            ps = r"""
$drv_dir = "$env:SystemRoot\System32\drivers"
Get-ChildItem $drv_dir -Filter *.sys -EA SilentlyContinue |
  ForEach-Object {
    $sig = Get-AuthenticodeSignature $_.FullName -EA SilentlyContinue
    if ($sig -and $sig.Status -ne 'Valid') {
        "UNSIGNED|$($_.Name)|$($sig.Status)|$($sig.SignerCertificate.Subject)"
    }
  }
"""
            rc, out = run_ps(ps, timeout=60)
            unsigned = [l for l in (out or "").splitlines() if l.startswith("UNSIGNED|")]
            if unsigned:
                self.log(log_w, f"  ⚠ {len(unsigned)} driver có chữ ký KHÔNG hợp lệ:")
                self.log(log_w, "─" * 52)
                for raw in unsigned[:20]:
                    p = raw.split("|")
                    if len(p) >= 3:
                        name, status = p[1], p[2]
                        icon = "❌" if status == "NotSigned" else "⚠"
                        self.log(log_w, f"  {icon} {name:<35} [{status}]")
                        log_event(f"Unsigned driver: {name} [{status}]", "WARNING")
                self.log(log_w, "  💡 Driver không ký thường là nguyên nhân BSOD.")
                self.log(log_w, "     Gỡ cài đặt và tải driver chính hãng.")
            else:
                self.log(log_w, "  ✅ Tất cả driver trong System32\\drivers đều có chữ ký hợp lệ.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Recovery & Protection ────────────────────────────

    def _bsod_create_restore(self):
        """Tạo System Restore Point nhanh trước khi sửa."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator để tạo Restore Point!"); return
        desc = f"TruocKhiSuaBSOD_{datetime.now().strftime('%Y%m%d_%H%M')}"
        if not messagebox.askyesno("Tạo Restore Point",
                f"Tạo điểm khôi phục:\n  {desc}\n\nQuá trình mất 1–3 phút. Tiếp tục?"):
            return
        log_w = self.log_bsod
        def task():
            self.log(log_w, f"💾 Tạo Restore Point: {desc} …")
            ps = f'Checkpoint-Computer -Description "{desc}" -RestorePointType MODIFY_SETTINGS'
            rc, out = run_ps(ps, timeout=180)
            if rc == 0:
                self.log(log_w, "  ✅ Tạo Restore Point thành công!")
                log_event(f"Restore Point created: {desc}")
            else:
                self.log(log_w, f"  ⚠ rc={rc} — có thể System Protection chưa được bật.")
                self.log(log_w, "  💡 Bật: System Properties → System Protection → Configure → Turn On")
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_list_restore(self):
        """Liệt kê các Restore Point hiện có."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "🔄 Restore Points hiện có …")
            ps = r"""
Get-ComputerRestorePoint |
  Sort-Object CreationTime -Descending |
  Select-Object -First 10 |
  ForEach-Object {
    "$($_.CreationTime.ToString('yyyy-MM-dd HH:mm'))  [$($_.RestorePointType)]  $($_.Description)"
  }
"""
            rc, out = run_ps(ps, timeout=20)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                for line in lines:
                    self.log(log_w, f"  ✅ {line}")
            else:
                self.log(log_w, "  ⚠ Không có Restore Point nào, hoặc System Protection bị tắt.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_disable_autorestart(self):
        """Tắt Auto-Restart khi BSOD — để đọc mã lỗi kịp."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, _ = run_ps(
            r'Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl" '
            r'-Name AutoReboot -Value 0 -Type DWord', timeout=10)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔕 Auto-Restart BSOD: ĐÃ TẮT ✅")
            self.log(log_w, "  💡 Khi BSOD, màn hình sẽ đứng để bạn chụp mã lỗi.")
            self.log(log_w, "  💡 Nhớ bật lại sau khi xử lý xong!")
            log_event("AutoReboot BSOD = 0 (disabled)")
        else:
            self.log(log_w, f"  ⚠ Lỗi rc={rc}")

    def _bsod_enable_autorestart(self):
        """Bật lại Auto-Restart sau khi đã đọc được mã lỗi."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, _ = run_ps(
            r'Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl" '
            r'-Name AutoReboot -Value 1 -Type DWord', timeout=10)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔔 Auto-Restart BSOD: ĐÃ BẬT ✅")
            log_event("AutoReboot BSOD = 1 (enabled)")
        else:
            self.log(log_w, f"  ⚠ Lỗi rc={rc}")

    # ── BSOD: Safe Mode ────────────────────────────────────────

    def _bsod_set_safeboot(self):
        """bcdedit /set safeboot minimal — boot Safe Mode lần tiếp theo."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        if not messagebox.askyesno("Safe Mode",
                "Đặt chế độ Safe Mode cho lần khởi động tiếp theo?\n\n"
                "  • Lần boot tiếp sẽ vào Windows Safe Mode\n"
                "  • Dùng để gỡ driver xung đột\n"
                "  • Nhớ [Tắt Safe Mode] sau khi xử lý xong!\n\n"
                "Tiếp tục?"):
            return
        rc, out = run_cmd("bcdedit /set {current} safeboot minimal", timeout=15)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔐 Safe Mode: ĐÃ ĐẶT ✅")
            self.log(log_w, "  Khởi động lại để vào Safe Mode.")
            self.log(log_w, "  ⚠ Nhớ nhấn [Tắt Safe Mode] sau khi gỡ driver xong!")
            log_event("bcdedit safeboot minimal set")
        else:
            self.log(log_w, f"  ❌ Lỗi rc={rc}: {out[:80]}")

    def _bsod_clear_safeboot(self):
        """bcdedit /deletevalue safeboot — trở về boot bình thường."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, out = run_cmd("bcdedit /deletevalue {current} safeboot", timeout=15)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔓 Safe Mode: ĐÃ TẮT ✅ — Boot tiếp theo sẽ bình thường.")
            log_event("bcdedit safeboot deleted (normal boot)")
        else:
            self.log(log_w, f"  ⚠ rc={rc} — có thể Safe Mode chưa được đặt. {out[:60]}")

    def _bsod_update_progress(self):
        done  = sum(1 for v in self._bsod_check_vars if v.get())
        total = len(self._bsod_check_vars)
        self._bsod_prog_lbl.set(f"{done} / {total} bước hoàn thành")
        self._bsod_prog_var.set(done)

    # ── BSOD: Minidump scanner ─────────────────────────────────

    def _bsod_scan_dumps(self):
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📂 Quét Minidump files …")
            dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
            if not dump_dir.exists():
                self.log(log_w, f"  ⚠ Thư mục không tồn tại: {dump_dir}")
                self.log(log_w, "  💡 Có thể chưa có BSOD, hoặc Dump bị tắt trong System Properties.")
                return
            dumps = sorted(dump_dir.glob("*.dmp"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            if not dumps:
                self.log(log_w, "  ✅ Không tìm thấy file .dmp — máy chưa bị BSOD gần đây.")
                return
            self.log(log_w, f"  Tìm thấy {len(dumps)} file dump:")
            self.log(log_w, "─" * 52)
            for i, p in enumerate(dumps[:15]):
                import time as _t
                mtime = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                size  = fmt_size(p.stat().st_size)
                marker = " ← MỚI NHẤT" if i == 0 else ""
                self.log(log_w, f"  {'🔴' if i==0 else '🔵'} {p.name:<32} {mtime}  {size}{marker}")
            if len(dumps) > 15:
                self.log(log_w, f"  … và {len(dumps)-15} file cũ hơn")
            self.log(log_w, "─" * 52)
            self.log(log_w, f"  💡 File mới nhất: {dumps[0]}")
            self.log(log_w, "  💡 Dùng [🔍 Phân tích Dump] để đọc mã lỗi từ file này.")
            log_event(f"BSOD scan: {len(dumps)} dumps found, latest={dumps[0].name}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_analyze_dump(self):
        """
        Phân tích Minidump:
        1. Parse binary MINIDUMP_HEADER → walk stream directory →
           ExceptionStream (type 6) → lấy ExceptionCode = BugCheck code
        2. Walk ModuleListStream (type 4) → lấy tên module đầu tiên (crash driver)
        3. Fallback: EventLog ID 1001 (không filter provider — Win10/11 compatible)
        4. Fallback: EventLog ID 6008 (unexpected shutdown)
        """
        log_w = self.log_bsod

        # ── Inline Minidump parser ────────────────────────────────────
        def _parse_dmp(path: Path) -> dict:
            """
            Parse MDMP binary. Trả về:
              valid, bugcheck_code, crash_module, timestamp, error
            """
            import struct as _s
            res = {"valid": False, "bugcheck_code": None,
                   "crash_module": None, "timestamp": 0, "error": None}
            try:
                with open(path, "rb") as fh:
                    # Đọc tối đa 4 MB — đủ cho stream directory + module list
                    data = fh.read(4 * 1024 * 1024)
                if len(data) < 32:
                    res["error"] = "File quá nhỏ"; return res
                if data[:4] != b"MDMP":
                    # Một số dump bị nén hoặc có page header — thử tìm MDMP bên trong
                    idx = data.find(b"MDMP")
                    if idx > 0:
                        data = data[idx:]
                    else:
                        res["error"] = f"Signature không hợp lệ: {data[:4].hex()}"
                        return res
                res["valid"]     = True
                res["timestamp"] = _s.unpack_from("<I", data, 20)[0]
                num_streams      = _s.unpack_from("<I", data, 8)[0]
                dir_rva          = _s.unpack_from("<I", data, 12)[0]

                modules_rva = None
                for i in range(min(num_streams, 64)):
                    off = dir_rva + i * 12
                    if off + 12 > len(data): break
                    stype = _s.unpack_from("<I", data, off)[0]
                    ssize = _s.unpack_from("<I", data, off + 4)[0]
                    srva  = _s.unpack_from("<I", data, off + 8)[0]

                    # ExceptionStream (type 6)
                    # ExceptionInformation[0] at srva+40 = actual BugCheck stop code
                    if stype == 6 and srva + 48 <= len(data):
                        exc_code = _s.unpack_from("<I", data, srva + 8)[0]
                        bugcheck = _s.unpack_from("<Q", data, srva + 40)[0]
                        code = bugcheck if 0 < bugcheck <= 0x1FF else exc_code
                        if code:
                            res["bugcheck_code"] = f"0x{code:08X}"

                    # ModuleListStream (type 4)
                    if stype == 4:
                        modules_rva = srva

                # Extract crash module from ModuleListStream
                if modules_rva is not None and modules_rva + 4 <= len(data):
                    num_mods = _s.unpack_from("<I", data, modules_rva)[0]
                    # Each MINIDUMP_MODULE = 108 bytes; ModuleNameRva at offset 56 in entry
                    for m in range(min(num_mods, 32)):
                        entry_off = modules_rva + 4 + m * 108
                        if entry_off + 60 > len(data): break
                        name_rva = _s.unpack_from("<I", data, entry_off + 56)[0]
                        if name_rva + 4 > len(data): continue
                        name_len = _s.unpack_from("<I", data, name_rva)[0]
                        if 0 < name_len < 512 and name_rva + 4 + name_len <= len(data):
                            try:
                                name = data[name_rva+4:name_rva+4+name_len].decode(
                                    "utf-16-le", errors="replace")
                                short = name.replace("\\", "/").split("/")[-1].strip()
                                if short and short.lower() not in ("ntoskrnl.exe", "hal.dll", ""):
                                    res["crash_module"] = short
                                    break
                            except Exception:
                                pass

                # Last resort: regex scan raw bytes for stop code pattern
                if not res["bugcheck_code"]:
                    import re as _re
                    # BSOD stop codes: 0x0000xxxx or 0xCxxxxxx — look for 4-byte aligned
                    for m in _re.finditer(b"\x00\x00[\x00-\x01][\x00-\x01]", data[:65536]):
                        off = m.start()
                        if off % 4 == 0:
                            val = _s.unpack_from("<I", data, off)[0]
                            if 0x00000001 <= val <= 0x000001FF:
                                res["bugcheck_code"] = f"0x{val:08X}"
                                break

            except Exception as e:
                res["error"] = str(e)
            return res

        # ── BugCheck → giải thích + hướng xử lý ─────────────────────
        BUGCHECK_DB = {
            "0x0000001A": ("MEMORY_MANAGEMENT",         "Kiểm tra RAM: [🔋 mdsched]"),
            "0x0000000A": ("IRQL_NOT_LESS_OR_EQUAL",    "Driver lỗi: [📋 Driver bên thứ 3]"),
            "0x0000003B": ("SYSTEM_SERVICE_EXCEPTION",  "Driver/phần mềm: [⚠ Driver chưa ký số]"),
            "0x00000050": ("PAGE_FAULT_IN_NONPAGED_AREA","RAM hoặc driver: chạy mdsched + kiểm tra driver"),
            "0x0000007E": ("SYSTEM_THREAD_EXCEPTION",   "Driver: cập nhật hoặc gỡ driver nghi vấn"),
            "0x000000EF": ("CRITICAL_PROCESS_DIED",     "File hệ thống: [🔺 Tam Giác Vàng]"),
            "0x0000007F": ("UNEXPECTED_KERNEL_MODE_TRAP","RAM/CPU: kiểm tra RAM + nhiệt độ"),
            "0x000000D1": ("DRIVER_IRQL_NOT_LESS_OR_EQUAL","Driver: [📋 Driver bên thứ 3]"),
            "0x000000C5": ("DRIVER_CORRUPTED_EXPOOL",   "Driver lỗi: [🔍 Driver Integrity Check]"),
            "0x0000009F": ("DRIVER_POWER_STATE_FAILURE", "Driver nguồn: cập nhật driver"),
            "0x00000133": ("DPC_WATCHDOG_VIOLATION",    "Driver hoặc SSD firmware: cập nhật driver"),
            "0x0000001E": ("KMODE_EXCEPTION_NOT_HANDLED","Driver hoặc phần mềm lỗi"),
            "0xC000021A": ("STATUS_SYSTEM_PROCESS_TERMINATED","File hệ thống: [🔺 Tam Giác Vàng]"),
            "0xC0000034": ("STATUS_OBJECT_NAME_NOT_FOUND","File boot bị thiếu: sửa bootloader"),
        }

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🔍 Phân tích Dump — tìm nguyên nhân BSOD …")

            dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
            dumps = (sorted(dump_dir.glob("*.dmp"),
                            key=lambda p: p.stat().st_mtime, reverse=True)
                     if dump_dir.exists() else [])

            found_code = None

            # ── Bước 1: Parse Minidump binary ────────────────────────
            if dumps:
                latest = dumps[0]
                self.log(log_w, f"  📂 File: {latest.name}  ({fmt_size(latest.stat().st_size)})")
                self.log(log_w,
                    f"  🕐 BSOD lúc: {datetime.fromtimestamp(latest.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')}")
                res = _parse_dmp(latest)
                if res["valid"]:
                    self.log(log_w, "  ✅ Minidump hợp lệ (MDMP)")
                    if res["bugcheck_code"]:
                        found_code = res["bugcheck_code"]
                        self.log(log_w, f"  🔴 BugCheck Code : {found_code}")
                    if res["crash_module"]:
                        self.log(log_w, f"  🔌 Crash Module  : {res['crash_module']}")
                        log_event(f"BSOD crash module: {res['crash_module']}", "WARNING")
                    if res["error"]:
                        self.log(log_w, f"  ⚠ {res['error']}")
                else:
                    self.log(log_w, f"  ⚠ Không parse được: {res['error']}")
                    self.log(log_w, "  → Thử đọc từ Event Log …")

            # ── Bước 2: EventLog ID 1001 (Win10/11 compatible) ───────
            self.log(log_w, "")
            self.log(log_w, "  📋 Event Log — BugCheck (ID 1001, 6008) …")
            ps = r"""
# ID 1001 = BugCheck / WER (không filter provider — tương thích Win10/11)
$ev1001 = Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001} `
    -MaxEvents 5 -EA SilentlyContinue
# ID 6008 = Unexpected shutdown
$ev6008 = Get-WinEvent -FilterHashtable @{LogName='System'; Id=6008} `
    -MaxEvents 3 -EA SilentlyContinue

($ev1001 + $ev6008) | Sort-Object TimeCreated -Descending | ForEach-Object {
    $code = if($_.Message -match '0x[0-9A-Fa-f]{8,16}') { $Matches[0] } else { '' }
    $line1 = ($_.Message -split "`n" | Select-Object -First 2) -join ' '
    "EVT|{0}|{1}|{2}|{3}" -f $_.TimeCreated.ToString('yyyy-MM-dd HH:mm'),$_.Id,$code,$line1
}
"""
            rc, out = run_ps(ps, timeout=30)
            evt_lines = [l for l in (out or "").splitlines() if l.startswith("EVT|")]

            if not evt_lines and rc == 127:
                # Fallback: wevtutil
                _, out2 = run_cmd(
                    r'wevtutil qe System /c:10 /rd:true /f:text'
                    r' /q:"*[System[(EventID=1001 or EventID=6008)]]"',
                    timeout=20)
                for line in (out2 or "").splitlines():
                    if line.strip():
                        self.log(log_w, f"  {line}")

            for raw in evt_lines[:6]:
                parts = raw.split("|", 4)
                if len(parts) < 4: continue
                ts, evtid, code, msg = parts[1], parts[2], parts[3], parts[4] if len(parts) > 4 else ""
                icon = "🔴" if evtid == "1001" else "🟠"
                self.log(log_w, f"  {icon} [{ts}] ID={evtid}  {code}  {msg[:60]}")
                if code and not found_code:
                    found_code = code
                    log_event(f"BSOD from EventLog: {code}", "WARNING")

            # ── Bước 3: Tra cứu BugCheck → gợi ý ────────────────────
            if found_code:
                self.log(log_w, "")
                self.log(log_w, "─" * 52)
                code_upper = found_code.upper()
                # Normalize: "0x0000001a" → "0x0000001A"
                try:
                    code_norm = f"0x{int(found_code, 16):08X}"
                except Exception:
                    code_norm = code_upper
                if code_norm in BUGCHECK_DB:
                    name, action = BUGCHECK_DB[code_norm]
                    self.log(log_w, f"  📖 {code_norm} = {name}")
                    self.log(log_w, f"  ⚡ Hướng xử lý: {action}")
                else:
                    self.log(log_w, f"  📖 {code_norm} — tra cứu tại: learn.microsoft.com/bug-check")
                log_event(f"BSOD BugCheck: {code_norm}")
            elif not dumps:
                self.log(log_w, "  ✅ Không có Minidump — máy chưa bị BSOD hoặc dump bị tắt.")
                self.log(log_w, "  💡 Bật dump: System Properties → Advanced → Startup & Recovery")
            else:
                self.log(log_w, "  ⚠ Không tìm được mã lỗi qua cả 2 phương pháp.")
                self.log(log_w, "  💡 Dùng WinDbg: windbg -z "" + str(dumps[0]) + """)

            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: AI Analysis ─────────────────────────────────────

    def _call_gemini_with_backoff(
            self,
            url: str,
            payload: bytes,
            log_w,
            max_retries: int = 5) -> dict | None:
        """
        [AI v5.17] Gọi Gemini API với Exponential Backoff + Jitter chuẩn Google.
        - base_delay=1s, max_delay=64s, max_retries=5
        - Jitter ±20% để tránh thundering herd khi nhiều instance cùng retry
        - Đọc Retry-After header nếu API trả về (ưu tiên hơn backoff formula)
        - HTTP 429: retry. Các lỗi khác: raise ngay.
        Trả về dict response JSON hoặc None nếu hết retry.
        """
        import ssl as _ssl
        import urllib.request as _ur
        import urllib.error as _ue
        import json as _json

        ctx_ssl = _ssl.create_default_context()
        base_delay = 1.0
        max_delay  = 64.0

        for attempt in range(max_retries + 1):
            req = _ur.Request(
                url,
                data    = payload,
                headers = {"Content-Type": "application/json"},
                method  = "POST",
            )
            try:
                with _ur.urlopen(req, context=ctx_ssl, timeout=60) as resp:
                    return _json.loads(resp.read())

            except _ue.HTTPError as e:
                if e.code == 429 and attempt < max_retries:
                    # Đọc Retry-After header nếu server cung cấp
                    retry_after = e.headers.get("Retry-After", None)
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except ValueError:
                            wait = base_delay * (2 ** attempt)
                    else:
                        # Exponential backoff + ±20% jitter
                        wait = min(base_delay * (2 ** attempt), max_delay)
                        wait *= (0.8 + 0.4 * random.random())
                    self.log(log_w,
                        f"  ⏳ Rate limit 429 (lần {attempt+1}/{max_retries}). "
                        f"Thử lại sau {wait:.1f}s…")
                    time.sleep(wait)
                    continue
                # Lỗi khác hoặc hết retry — raise để caller xử lý
                raise

        return None  # hết max_retries

    def _bsod_estimate_tokens(self, text: str) -> int:
        """
        [AI v5.17] Ước tính số token của text.
        Rule of thumb: 1 token ≈ 4 ký tự tiếng Anh, ~2.5 ký tự tiếng Việt.
        Dùng mức bảo thủ 3 ký tự/token để tránh undercount với tiếng Việt.
        """
        return max(1, len(text) // 3)

    def _bsod_build_prompt_safe(self, ctx: dict, max_tokens: int = 6500) -> str:
        """
        [AI v5.17] Xây dựng prompt với token budget — tránh HTTP 400 overflow.
        Thứ tự ưu tiên giữ lại (cao → thấp):
          1. Header + OS info + BugCheck + Module  (luôn giữ)
          2. Dump files (tối đa 5 file mới nhất)
          3. Event log (tối đa 8 entries, cắt bớt nếu cần)
          4. Driver list (tối đa 10 driver nghi vấn)
          5. Yêu cầu phân tích (luôn giữ)
        """
        os_info  = ctx.get("os_info",       "N/A")
        ram_info = ctx.get("ram_info",       "N/A")
        bugcheck = ctx.get("bugcheck_code",  "Unknown")
        module   = ctx.get("crash_module",   "Unknown")

        header = (
            f"Bạn là chuyên gia Windows System Engineering. "
            f"Phân tích BSOD sau và đưa ra hướng xử lý cụ thể.\n\n"
            f"## Thông tin hệ thống\n"
            f"- OS      : {os_info}\n"
            f"- RAM     : {ram_info}\n"
            f"- BugCheck: {bugcheck}\n"
            f"- Module  : {module}\n"
        )
        footer = (
            f"\n## Yêu cầu phân tích\n"
            f"1. **Giải thích** mã lỗi {bugcheck} — tên đầy đủ và ý nghĩa\n"
            f"2. **Nguyên nhân** có khả năng cao nhất\n"
            f"3. **Quy trình xử lý** từng bước\n"
            f"4. **Phòng ngừa** — tránh BSOD tương tự\n"
            f"5. **Khi nào cần thay phần cứng**\n\n"
            f"Trả lời bằng tiếng Việt, ngắn gọn và thực tế."
        )
        budget = max_tokens - self._bsod_estimate_tokens(header) \
                            - self._bsod_estimate_tokens(footer) - 100
        parts = []

        # Dump files — tối đa 5
        dumps = ctx.get("dumps", [])[:5]
        if dumps:
            dump_str = "\n".join(
                f"  {d.get('name','?')} | {d.get('time','?')} | "
                f"BugCheck={d.get('bugcheck','?')} | "
                f"Module={d.get('module','?')}"
                for d in dumps
            )
            section = f"\n## Minidump files (mới nhất trước)\n{dump_str}\n"
            cost = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)
                budget -= cost

        # Event log — tối đa 8, cắt nếu cần
        events = ctx.get("event_log", [])[:8]
        while events:
            evt_str  = "\n".join(str(e) for e in events)
            section  = f"\n## Event Log (7 ngày qua)\n{evt_str}\n"
            cost     = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)
                budget -= cost
                break
            events = events[:max(1, len(events) - 2)]  # cắt bớt 2 entry

        # Driver list — tối đa 10
        drivers = ctx.get("third_party_drivers", [])[:10]
        if drivers:
            drv_str = "\n".join(str(d) for d in drivers)
            section = f"\n## Driver bên thứ 3 đang chạy\n{drv_str}\n"
            cost    = self._bsod_estimate_tokens(section)
            if cost <= budget:
                parts.append(section)

        return header + "".join(parts) + footer

    def _validate_gemini_key(self, raw: str) -> tuple[str, str]:
        """
        Validate và sanitize Gemini API key.
        Trả về (clean_key, error_msg).
        error_msg = "" nếu hợp lệ.
        """
        import re as _re
        # Strip whitespace và control characters
        key = _re.sub(r"[\x00-\x1f\x7f\s]", "", raw)
        if not key:
            return "", "API Key trống!"
        if not key.startswith("AIza"):
            return "", (
                f"API Key không hợp lệ!\n\n"
                f"  Key Gemini phải bắt đầu bằng \'AIza\'\n"
                f"  Bạn nhập: {key[:20]!r}{'…' if len(key)>20 else ''}\n\n"
                f"  Lấy key tại: aistudio.google.com → Get API key"
            )
        if len(key) < 30:
            return "", f"API Key quá ngắn ({len(key)} ký tự, cần ~39)."
        if not _re.match(r"^[A-Za-z0-9_\-]+$", key):
            bad = _re.findall(r"[^A-Za-z0-9_\-]", key)[:5]
            return "", (
                f"API Key chứa ký tự không hợp lệ: {bad}\n"
                f"Có thể bạn đã paste nhầm nội dung khác vào ô API Key."
            )
        return key, ""

    def _bsod_collect_context(self) -> dict:
        """
        Thu thập toàn bộ thông tin BSOD hiện có để gửi cho AI:
        - Minidump files list + parse result của file mới nhất
        - Event log (ID 1001, 6008, 41) trong 7 ngày qua
        - OS info, RAM, driver bên thứ 3
        Trả về dict sẵn sàng để format thành prompt.
        """
        import struct as _s

        ctx = {
            "dumps":          [],
            "bugcheck_code":  None,
            "crash_module":   None,
            "event_log":      [],
            "os_info":        "",
            "ram_info":       "",
            "third_party_drv": [],
            "error":          None,
        }

        # ── Minidumps ──────────────────────────────────────────
        dump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
        if dump_dir.exists():
            dumps = sorted(dump_dir.glob("*.dmp"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            for d in dumps[:5]:
                ctx["dumps"].append({
                    "name":  d.name,
                    "size":  fmt_size(d.stat().st_size),
                    "mtime": datetime.fromtimestamp(d.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })

        # ── Parse newest dump ──────────────────────────────────
        if ctx["dumps"]:
            latest_path = dump_dir / ctx["dumps"][0]["name"]
            try:
                with open(latest_path, "rb") as fh:
                    data = fh.read(4 * 1024 * 1024)
                if data[:4] == b"MDMP":
                    num_streams = _s.unpack_from("<I", data, 8)[0]
                    dir_rva     = _s.unpack_from("<I", data, 12)[0]
                    for i in range(min(num_streams, 64)):
                        off = dir_rva + i * 12
                        if off + 12 > len(data): break
                        stype = _s.unpack_from("<I", data, off)[0]
                        srva  = _s.unpack_from("<I", data, off + 8)[0]
                        if stype == 6 and srva + 48 <= len(data):
                            # MINIDUMP_EXCEPTION_STREAM layout:
                            #   +0  ThreadId (4), +4 align (4)
                            #   +8  ExceptionCode (4) ← generic (0x80000003 for BSOD)
                            #   +12 ExceptionFlags (4), +16 ExceptionRecord ptr (8)
                            #   +24 ExceptionAddress (8), +32 NumberParameters (4), +36 align (4)
                            #   +40 ExceptionInformation[0] (8) ← ACTUAL BugCheck code
                            exc_code = _s.unpack_from("<I", data, srva + 8)[0]
                            bugcheck = _s.unpack_from("<Q", data, srva + 40)[0]
                            # Prefer ExceptionInformation[0] (real BugCheck stop code)
                            # Fall back to ExceptionCode if bugcheck looks wrong
                            code = bugcheck if 0 < bugcheck <= 0x1FF else exc_code
                            if code and code not in (0x80000003, 0xC0000005, 0):
                                ctx["bugcheck_code"] = f"0x{code:08X}"
                            elif code:
                                ctx["bugcheck_code"] = f"0x{code:08X}"
                        if stype == 4 and srva + 4 <= len(data):
                            num_mods = _s.unpack_from("<I", data, srva)[0]
                            for m in range(min(num_mods, 32)):
                                entry_off = srva + 4 + m * 108
                                if entry_off + 60 > len(data): break
                                name_rva = _s.unpack_from("<I", data, entry_off + 56)[0]
                                if name_rva + 4 > len(data): continue
                                name_len = _s.unpack_from("<I", data, name_rva)[0]
                                if 0 < name_len < 512 and name_rva + 4 + name_len <= len(data):
                                    try:
                                        name = data[name_rva+4:name_rva+4+name_len].decode(
                                            "utf-16-le", errors="replace")
                                        short = name.replace("\\", "/").split("/")[-1].strip()
                                        if short and short.lower() not in ("ntoskrnl.exe","hal.dll",""):
                                            ctx["crash_module"] = short
                                            break
                                    except Exception:
                                        pass
            except Exception as e:
                ctx["error"] = str(e)

        # ── Event Log (PS) ─────────────────────────────────────
        ps_evt = r"""
$since = (Get-Date).AddDays(-7)
$evts = @()
$evts += Get-WinEvent -FilterHashtable @{LogName='System';Id=1001;StartTime=$since} -MaxEvents 5 -EA SilentlyContinue
$evts += Get-WinEvent -FilterHashtable @{LogName='System';Id=6008;StartTime=$since} -MaxEvents 3 -EA SilentlyContinue
$evts += Get-WinEvent -FilterHashtable @{
    LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=$since
} -MaxEvents 5 -EA SilentlyContinue
$evts | Sort-Object TimeCreated -Descending | ForEach-Object {
    $code = if($_.Message -match '0x[0-9A-Fa-f]{8}'){$Matches[0]}else{''}
    "EVT|$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm'))|$($_.Id)|$code|$($_.Message.Split([char]10)[0])"
}
"""
        rc, out = run_ps(ps_evt, timeout=20)
        for line in (out or "").splitlines():
            if line.startswith("EVT|"):
                parts = line.split("|", 4)
                if len(parts) >= 4:
                    ctx["event_log"].append({
                        "time":    parts[1],
                        "id":      parts[2],
                        "code":    parts[3],
                        "message": parts[4][:120] if len(parts) > 4 else "",
                    })
                    if parts[3] and not ctx["bugcheck_code"]:
                        ctx["bugcheck_code"] = parts[3]

        # ── OS + RAM ───────────────────────────────────────────
        ps_hw = r"""
$os  = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,OSArchitecture
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores
$ram = (Get-CimInstance Win32_PhysicalMemory | Measure-Object -Property Capacity -Sum).Sum / 1GB
"OS|$($os.Caption) $($os.Version) Build=$($os.BuildNumber) $($os.OSArchitecture)"
"CPU|$($cpu.Name) ($($cpu.NumberOfCores) cores)"
"RAM|$([math]::Round($ram,1)) GB"
"""
        _, hw_out = run_ps(ps_hw, timeout=15)
        for line in (hw_out or "").splitlines():
            if line.startswith("OS|"):
                ctx["os_info"] = line[3:].strip()
            elif line.startswith("RAM|"):
                ctx["ram_info"] = line[4:].strip()

        # ── Third-party drivers ────────────────────────────────
        _, drv_out = run_cmd("driverquery /fo csv /v 2>nul", timeout=20)
        for line in (drv_out or "").splitlines()[:60]:
            if line and "Microsoft" not in line and not line.startswith('"Module'):
                parts = line.split(",")
                if parts:
                    ctx["third_party_drv"].append(parts[0].strip('"'))
        ctx["third_party_drv"] = ctx["third_party_drv"][:20]

        return ctx

    def _bsod_build_prompt(self, ctx: dict, mode: str = "full") -> str:
        """
        Tạo prompt gửi Claude dựa trên context thu thập được.
        mode = "full"    → phân tích đầy đủ + hướng xử lý
        mode = "explain" → giải thích ngắn gọn bằng tiếng Việt
        """
        bugcheck = ctx.get("bugcheck_code") or "Không xác định"
        module   = ctx.get("crash_module")  or "Không xác định"
        os_info  = ctx.get("os_info")       or "Không rõ"
        ram_info = ctx.get("ram_info")      or "Không rõ"

        # Format event log
        evt_lines = []
        for e in ctx.get("event_log", [])[:6]:
            evt_lines.append(
                f"  - [{e['time']}] EventID={e['id']} Code={e['code']}  {e['message'][:80]}")
        evt_str = "\n".join(evt_lines) if evt_lines else "  (Không có)"

        # Format dumps
        dump_lines = []
        for d in ctx.get("dumps", [])[:3]:
            dump_lines.append(f"  - {d['name']}  ({d['size']})  {d['mtime']}")
        dump_str = "\n".join(dump_lines) if dump_lines else "  (Không có file .dmp)"

        # Format drivers
        drv_str = ", ".join(ctx.get("third_party_drv", [])[:15]) or "(Không có)"

        if mode == "explain":
            return (
                f"Hãy giải thích ngắn gọn bằng tiếng Việt (dễ hiểu, không cần kiến thức kỹ thuật):\n\n"
                f"Máy tính bị lỗi màn xanh (BSOD) với mã lỗi: **{bugcheck}**\n"
                f"Driver liên quan: {module}\n\n"
                f"Hãy trả lời:\n"
                f"1. Lỗi này có nghĩa là gì (1-2 câu)?\n"
                f"2. Nguyên nhân phổ biến nhất là gì?\n"
                f"3. Người dùng cần làm gì ngay bây giờ (3 bước đơn giản nhất)?"
            )

        return f"""Bạn là chuyên gia Windows System Engineering. Hãy phân tích sự cố BSOD sau và đưa ra hướng xử lý cụ thể.

## Thông tin hệ thống
- OS      : {os_info}
- RAM     : {ram_info}
- BugCheck: {bugcheck}
- Module  : {module}

## Minidump files (mới nhất trước)
{dump_str}

## Event Log (7 ngày qua)
{evt_str}

## Driver bên thứ 3 đang chạy
{drv_str}

## Yêu cầu phân tích
1. **Giải thích** mã lỗi {bugcheck} — tên đầy đủ và ý nghĩa kỹ thuật
2. **Nguyên nhân** có khả năng cao nhất dựa trên module "{module}" và driver list
3. **Quy trình xử lý** từng bước (ưu tiên theo hiệu quả):
   - Bước ngay lập tức (không cần restart)
   - Bước cần restart hoặc Safe Mode
   - Bước kiểm tra phần cứng nếu cần
4. **Phòng ngừa** — cách tránh BSOD tương tự trong tương lai
5. **Khi nào cần thay phần cứng** (nếu có)

Trả lời bằng tiếng Việt, ngắn gọn và thực tế. Ưu tiên các lệnh/thao tác cụ thể.
"""

    def _bsod_ai_analyze(self):
        """
        [AI v5.17] Thu thập context → xây dựng prompt an toàn (token-bounded)
        → gọi Gemini với Exponential Backoff → hiển thị kết quả.
        Dùng urllib stdlib — không cần thư viện ngoài.
        """
        raw_key = self._bsod_ai_key_var.get()
        api_key, key_err = self._validate_gemini_key(raw_key)
        if key_err:
            messagebox.showwarning("API Key không hợp lệ", key_err)
            return

        model = self._bsod_ai_model_var.get().strip() or "gemini-1.5-flash"
        log_w = self.log_bsod

        def task():
            import json as _json

            self.log(log_w, "═" * 52)
            self.log(log_w, "🤖 AI Analysis — Gemini đang phân tích BSOD …")
            self.log(log_w, f"   Model: {model}")
            self.log(log_w, "─" * 52)

            # Thu thập context
            self.log(log_w, "  📊 Thu thập thông tin hệ thống …")
            ctx = self._bsod_collect_context()
            self._bsod_last_ctx = ctx

            self.log(log_w, f"  BugCheck: {ctx.get('bugcheck_code') or '?'}")
            self.log(log_w, f"  Module  : {ctx.get('crash_module')  or '?'}")
            self.log(log_w, f"  Dumps   : {len(ctx.get('dumps', []))} files")
            self.log(log_w, f"  Events  : {len(ctx.get('event_log', []))} entries")

            # [AI v5.17] Dùng safe prompt — tự động truncate nếu quá giới hạn token
            prompt = self._bsod_build_prompt_safe(ctx, max_tokens=6500)
            est_tokens = self._bsod_estimate_tokens(prompt)
            self.log(log_w, f"  Prompt  : ~{est_tokens} tokens (giới hạn 6500)")
            self.log(log_w, "")
            self.log(log_w, "  ⏳ Đang gọi Gemini API …")
            self.log(log_w, "─" * 52)

            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            payload = _json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "maxOutputTokens": 1500,
                    "temperature":     0.3,
                },
            }).encode("utf-8")

            try:
                # [AI v5.17] Exponential Backoff thay hard-coded sleep
                data = self._call_gemini_with_backoff(url, payload, log_w)

                if data is None:
                    self.log(log_w, "  ❌ Hết lượt thử (max_retries). Thử lại sau.")
                    return

                if "error" in data:
                    err = data["error"]
                    self.log(log_w,
                        f"  ❌ API lỗi {err.get('code','?')}: "
                        f"{err.get('message','?')[:200]}")
                    log_event(f"Gemini API error: {err}", "ERROR")
                    return

                reply = ""
                for cand in data.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        reply += part.get("text", "")

                self._bsod_last_ai_reply = reply

                self.log(log_w, "🤖 Gemini AI Analysis:")
                self.log(log_w, "")
                for line in reply.splitlines():
                    self.log(log_w, f"  {line}")

                meta = data.get("usageMetadata", {})
                self.log(log_w, "")
                self.log(log_w, "─" * 52)
                self.log(log_w,
                    f"  📊 Tokens: in={meta.get('promptTokenCount',0)}  "
                    f"out={meta.get('candidatesTokenCount',0)}")
                self.log(log_w, "═" * 52)
                log_event(
                    f"Gemini BSOD analysis done. "
                    f"BugCheck={ctx.get('bugcheck_code')}")
                session_record("bsod", "Phân tích BSOD bằng AI (Gemini)",
                               "success",
                               f"BugCheck={ctx.get('bugcheck_code','?')}")

            except Exception as e:
                import urllib.error as _ue
                if isinstance(e, _ue.HTTPError):
                    body = e.read().decode("utf-8", errors="replace")
                    self.log(log_w, f"  ❌ HTTP {e.code}: {body[:300]}")
                    if e.code == 400:
                        self.log(log_w,
                            "  💡 HTTP 400 — model name sai hoặc prompt quá lớn.")
                        self.log(log_w,
                            f"     Prompt hiện tại ~{est_tokens} tokens. "
                            "Thử model gemini-1.5-flash-8b.")
                    elif e.code == 403:
                        self.log(log_w,
                            "  💡 API Key sai hoặc chưa bật tại aistudio.google.com")
                    log_event(f"Gemini API HTTP {e.code}: {body[:80]}", "ERROR")
                else:
                    self.log(log_w, f"  ❌ Lỗi kết nối: {e}")
                    self.log(log_w,
                        "  💡 Kiểm tra Internet và API Key tại aistudio.google.com")
                    log_event(f"Gemini API exception: {e}", "ERROR")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_ai_explain(self):
        """
        Dùng context đã thu thập để gọi Claude với prompt ngắn gọn —
        giải thích cho người dùng không có kiến thức kỹ thuật.
        """
        raw_key = self._bsod_ai_key_var.get()
        api_key, key_err = self._validate_gemini_key(raw_key)
        if key_err:
            messagebox.showwarning("API Key không hợp lệ", key_err); return

        model = self._bsod_ai_model_var.get().strip() or "gemini-1.5-flash"
        log_w = self.log_bsod

        def task():
            import urllib.request, json as _json, ssl

            self.log(log_w, "═" * 52)
            self.log(log_w, "💬 Giải thích BSOD (ngôn ngữ đơn giản) …")

            # Dùng lại context nếu đã có, nếu không thì thu thập mới
            ctx = getattr(self, "_bsod_last_ctx", None) or self._bsod_collect_context()
            self._bsod_last_ctx = ctx
            prompt = self._bsod_build_prompt(ctx, mode="explain")

            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={api_key}")
            payload = _json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 600, "temperature": 0.3},
            }).encode("utf-8")

            req = urllib.request.Request(
                url,
                data    = payload,
                headers = {"Content-Type": "application/json"},
                method  = "POST",
            )
            try:
                ctx_ssl = ssl.create_default_context()
                with urllib.request.urlopen(req, context=ctx_ssl, timeout=30) as resp:
                    data = _json.loads(resp.read())
                if "error" in data:
                    self.log(log_w, f"  ❌ {data['error'].get('message','?')}"); return
                reply = ""
                for cand in data.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        reply += part.get("text", "")
                self.log(log_w, "💬 Giải thích đơn giản:")
                self.log(log_w, "")
                for line in reply.splitlines():
                    self.log(log_w, f"  {line}")
                self.log(log_w, "═" * 52)
                self._bsod_last_ai_reply = reply
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")
                self.log(log_w, f"  ❌ HTTP {e.code}: {body[:200]}")
                if e.code == 403:
                    self.log(log_w, "  💡 API Key sai — lấy tại aistudio.google.com")
                elif e.code == 429:
                    self.log(log_w, "  💡 Vượt quota — thử lại sau 1 phút.")
            except Exception as e:
                self.log(log_w, f"  ❌ {e}")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_ai_save_report(self):
        """
        Lưu báo cáo AI + context vào file .txt trên Desktop.
        """
        reply = getattr(self, "_bsod_last_ai_reply", "")
        ctx   = getattr(self, "_bsod_last_ctx", {})
        if not reply:
            messagebox.showinfo("Chưa có báo cáo",
                "Hãy chạy [🤖 Phân tích BSOD bằng AI] trước!"); return

        ts        = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_dir  = Path.home() / "Desktop"
        save_dir.mkdir(exist_ok=True)
        out_path  = save_dir / f"BSOD_AI_Report_{ts}.txt"

        lines = [
            "=" * 60,
            f"BSOD AI ANALYSIS REPORT — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Generated by KHANHNQ Tool",
            "=" * 60,
            "",
            f"BugCheck Code : {ctx.get('bugcheck_code','?')}",
            f"Crash Module  : {ctx.get('crash_module','?')}",
            f"OS            : {ctx.get('os_info','?')}",
            f"RAM           : {ctx.get('ram_info','?')}",
            "",
            "MINIDUMP FILES:",
            *[f"  - {d['name']}  {d['mtime']}  {d['size']}"
              for d in ctx.get("dumps", [])],
            "",
            "EVENT LOG:",
            *[f"  - [{e['time']}] ID={e['id']} {e['code']}  {e['message'][:80]}"
              for e in ctx.get("event_log", [])],
            "",
            "THIRD-PARTY DRIVERS:",
            f"  {', '.join(ctx.get('third_party_drv',[])[:20])}",
            "",
            "=" * 60,
            "CLAUDE AI ANALYSIS:",
            "=" * 60,
            "",
            reply,
            "",
            "=" * 60,
        ]

        try:
            out_path.write_text("\n".join(lines), encoding="utf-8")
            self.log(self.log_bsod, f"💾 Đã lưu báo cáo: {out_path}")
            log_event(f"BSOD AI report saved: {out_path}")
            if messagebox.askyesno("Lưu thành công",
                    f"Báo cáo đã lưu tại:\n{out_path}\n\nMở ngay?"):
                try: os.startfile(str(out_path))
                except Exception: pass
        except Exception as e:
            self.log(self.log_bsod, f"  ❌ Lỗi lưu file: {e}")

    def _bsod_event_critical(self):
        """Lọc 20 event Error/Critical trong System log 24h qua."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📋 Event Log — Error & Critical (24h qua, tối đa 20) …")
            ps = r"""
$since = (Get-Date).AddHours(-24)
Get-WinEvent -FilterHashtable @{
    LogName='System'; Level=1,2; StartTime=$since
} -MaxEvents 20 -EA SilentlyContinue |
  Sort-Object TimeCreated -Descending |
  ForEach-Object {
    $lv = if($_.Level -eq 1){'CRITICAL'}else{'ERROR'}
    "$($_.TimeCreated.ToString('MM-dd HH:mm'))  [$lv]  ID=$($_.Id)  $($_.ProviderName)  $($_.Message.Split([char]10)[0])"
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127:
                # Fallback: Get-EventLog
                _, out = run_cmd(
                    r'wevtutil qe System /c:20 /rd:true /f:text /q:"*[System[Level<=2]]"',
                    timeout=30)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                for line in lines:
                    icon = "🔴" if "CRITICAL" in line or "Level=1" in line else "🟠"
                    self.log(log_w, f"  {icon} {line}")
            else:
                self.log(log_w, "  ✅ Không có event Critical/Error trong 24h qua.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_kernel_power(self):
        """Kernel-Power Event ID 41 — shutdown bất thường."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "⚡ Kernel-Power (Event ID 41) — tắt máy bất thường …")
            ps = r"""
Get-WinEvent -FilterHashtable @{
    LogName='System'
    ProviderName='Microsoft-Windows-Kernel-Power'
    Id=41
} -MaxEvents 10 -EA SilentlyContinue |
  ForEach-Object {
    "$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'))  ID=41  Kernel-Power  $($_.Message.Split([char]10)[0])"
  }
"""
            rc, out = run_ps(ps, timeout=20)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                self.log(log_w, f"  ⚠ {len(lines)} lần tắt máy bất thường:")
                for line in lines:
                    self.log(log_w, f"  🔴 {line}")
                self.log(log_w, "  💡 ID 41 = mất điện đột ngột hoặc BSOD không ghi được log.")
            else:
                self.log(log_w, "  ✅ Không tìm thấy Kernel-Power ID 41 gần đây.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Hardware Health ──────────────────────────────────

    def _bsod_check_ram(self):
        """Khởi động Windows Memory Diagnostic (mdsched.exe) — lên lịch test RAM."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần quyền Administrator!"); return
        if messagebox.askyesno(
                "Kiểm tra RAM",
                "Lên lịch kiểm tra RAM khi khởi động lại?\n\n"
                "  • Windows Memory Diagnostic sẽ chạy ở lần boot tiếp theo\n"
                "  • Quá trình mất 5–15 phút\n"
                "  • Kết quả hiện sau khi Windows khởi động xong\n\n"
                "Máy sẽ KHÔNG restart ngay. Tiếp tục?"):
            rc, out = run_cmd("mdsched.exe", timeout=10)
            self.log(self.log_bsod, f"🔋 mdsched.exe khởi động (rc={rc})")
            self.log(self.log_bsod, "  💡 Chọn 'Restart now' để test ngay, hoặc 'Next restart'.")
            log_event("mdsched.exe launched for RAM check")

    def _bsod_smart_detail(self):
        """S.M.A.R.T chi tiết hơn — dùng CIM + wmic để lấy status và reallocated sectors."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "💿 S.M.A.R.T — Kiểm tra sức khỏe ổ cứng …")
            ps = r"""
Get-CimInstance -ClassName Win32_DiskDrive |
  Select-Object Index, Model, Size, MediaType, Status,
    @{N='SizeGB';E={[math]::Round($_.Size/1GB,1)}} |
  ForEach-Object {
    $warn = if($_.Status -ne 'OK'){'⚠ CẢNH BÁO!'}else{'✅ OK'}
    "DISK|{0}|{1}|{2}GB|{3}|{4}" -f $_.Index,$_.Model,$_.SizeGB,$_.Status,$warn
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127:
                _, out = run_cmd("wmic diskdrive get Status,Model,Size /format:csv", timeout=20)
            lines = [l for l in (out or "").splitlines() if l.startswith("DISK|")]
            if lines:
                for raw in lines:
                    parts = raw.split("|")
                    if len(parts) >= 6:
                        idx, model, size, status, warn = parts[1], parts[2], parts[3], parts[4], parts[5]
                        self.log(log_w, f"  {warn}  Disk {idx}: {model}  {size}GB  [{status}]")
                        if status != "OK":
                            self.log(log_w, "    ❌ CẢNH BÁO: Ổ cứng có vấn đề — BACKUP DỮ LIỆU NGAY!")
                            log_event(f"SMART WARNING: Disk {idx} {model} status={status}", "WARNING")
            else:
                # Fallback plain output
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
            # Also check WMIC reliability
            self.log(log_w, "")
            self.log(log_w, "  📊 Kiểm tra thêm bằng wmic …")
            _, wout = run_cmd("wmic diskdrive get status", timeout=15)
            for line in (wout or "").splitlines():
                if line.strip():
                    icon = "✅" if "OK" in line else "⚠" if "Status" in line else "❌"
                    self.log(log_w, f"  {icon} {line.strip()}")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_temperature(self):
        """Kiểm tra nhiệt độ CPU qua WMI MSAcpi_ThermalZoneTemperature."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🌡 Nhiệt độ CPU/GPU …")
            ps = r"""
# Method 1: MSAcpi_ThermalZoneTemperature (WMI thermal zones)
$zones = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -EA SilentlyContinue
if ($zones) {
    $zones | ForEach-Object {
        $c = [math]::Round(($_.CurrentTemperature - 2732) / 10, 1)
        $warn = if($c -gt 90){'⚠ QUÁ NÓNG!'}elseif($c -gt 75){'⚠ Cao'}else{'✅ OK'}
        "TEMP|$($_.InstanceName)|$c|$warn"
    }
} else {
    "NOACPI"
}
# Method 2: Win32_PerfFormattedData_Counters_ThermalZoneInformation
$tz = Get-CimInstance -ClassName Win32_PerfFormattedData_Counters_ThermalZoneInformation -EA SilentlyContinue
if ($tz) {
    $tz | ForEach-Object {
        $c = [math]::Round($_.Temperature - 273.15, 1)
        "PERF|$($_.Name)|$c"
    }
}
"""
            rc, out = run_ps(ps, timeout=20)
            found = False
            for line in (out or "").splitlines():
                if line.startswith("TEMP|"):
                    parts = line.split("|")
                    if len(parts) >= 4:
                        name, temp, warn = parts[1], parts[2], parts[3]
                        self.log(log_w, f"  {warn}  {name}: {temp}°C")
                        found = True
                        if float(temp) > 90:
                            log_event(f"Temperature WARNING: {name} = {temp}°C", "WARNING")
                elif line.startswith("PERF|"):
                    parts = line.split("|")
                    if len(parts) >= 3:
                        self.log(log_w, f"  🌡 {parts[1]}: {parts[2]}°C")
                        found = True
                elif line == "NOACPI":
                    self.log(log_w, "  ⚠ WMI ACPI thermal không khả dụng trên máy này.")
            if not found:
                self.log(log_w, "  ⚠ Không đọc được nhiệt độ qua WMI.")
                self.log(log_w, "  💡 Dùng phần mềm như HWiNFO64, Core Temp, hoặc HWMonitor")
                self.log(log_w, "     để đọc nhiệt độ chính xác hơn.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_mem_stress(self):
        """Thông tin về RAM: capacity, speed, slots — stress test hướng dẫn."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "📊 Thông tin RAM chi tiết …")
            ps = r"""
Get-CimInstance -ClassName Win32_PhysicalMemory |
  Select-Object BankLabel,Capacity,Speed,Manufacturer,PartNumber |
  ForEach-Object {
    $gb = [math]::Round($_.Capacity/1GB,1)
    "RAM|$($_.BankLabel)|${gb}GB|$($_.Speed)MHz|$($_.Manufacturer)|$($_.PartNumber)"
  }
"""
            rc, out = run_ps(ps, timeout=15)
            total = 0.0
            for line in (out or "").splitlines():
                if line.startswith("RAM|"):
                    p = line.split("|")
                    if len(p) >= 6:
                        self.log(log_w, f"  🔋 {p[1]}: {p[2]}  @{p[3]}  {p[4].strip()} {p[5].strip()}")
                        try: total += float(p[2].replace("GB",""))
                        except: pass
            if total > 0:
                self.log(log_w, f"  💾 Tổng RAM: {total:.1f} GB")
            self.log(log_w, "  💡 Để stress test RAM: dùng MemTest86 (boot từ USB)")
            self.log(log_w, "     hoặc nhấn [🔋 Kiểm tra RAM (mdsched)] để dùng tool có sẵn.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Driver Integrity ─────────────────────────────────

    def _bsod_third_party_drivers(self):
        """Liệt kê driver không phải Microsoft — nghi vấn gây BSOD."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📋 Driver bên thứ 3 (Non-Microsoft) …")
            ps = r"""
Get-CimInstance -ClassName Win32_SystemDriver |
  Where-Object { $_.State -eq 'Running' -and
                 $_.PathName -notmatch 'Windows\\System32\\drivers' -or
                 ($_.Caption -notmatch 'Microsoft' -and $_.Manufacturer -notmatch 'Microsoft') } |
  Select-Object Name, Caption, Manufacturer, PathName |
  ForEach-Object {
    "DRV|$($_.Name)|$($_.Caption)|$($_.Manufacturer)|$($_.PathName)"
  }
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127 or not any("DRV|" in l for l in (out or "").splitlines()):
                # Fallback: driverquery CSV
                rc, out = run_cmd(
                    'driverquery /v /fo csv 2>nul', timeout=30)
                lines = [l for l in (out or "").splitlines()
                         if l and "Microsoft" not in l and not l.startswith('"Module')]
                self.log(log_w, f"  📋 {len(lines)} driver non-Microsoft (driverquery fallback):")
                for line in lines[:25]:
                    self.log(log_w, f"  🔌 {line[:100]}")
                return

            drv_lines = [l for l in (out or "").splitlines() if l.startswith("DRV|")]
            if drv_lines:
                self.log(log_w, f"  ⚠ {len(drv_lines)} driver bên thứ 3 đang chạy:")
                self.log(log_w, "─" * 52)
                for raw in drv_lines[:30]:
                    p = raw.split("|")
                    if len(p) >= 5:
                        name, caption, mfg, path = p[1], p[2], p[3], p[4]
                        self.log(log_w, f"  🔌 {name:<20} [{mfg.strip() or '?'}]")
                        self.log(log_w, f"     {path.strip()}")
            else:
                self.log(log_w, "  ✅ Không tìm thấy driver bên thứ 3 đang chạy.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_unsigned_drivers(self):
        """Kiểm tra driver chưa ký số bằng sigcheck (nếu có) hoặc PowerShell."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "⚠ Driver chưa ký số (Unsigned Drivers) …")
            ps = r"""
$drv_dir = "$env:SystemRoot\System32\drivers"
Get-ChildItem $drv_dir -Filter *.sys -EA SilentlyContinue |
  ForEach-Object {
    $sig = Get-AuthenticodeSignature $_.FullName -EA SilentlyContinue
    if ($sig -and $sig.Status -ne 'Valid') {
        "UNSIGNED|$($_.Name)|$($sig.Status)|$($sig.SignerCertificate.Subject)"
    }
  }
"""
            rc, out = run_ps(ps, timeout=60)
            unsigned = [l for l in (out or "").splitlines() if l.startswith("UNSIGNED|")]
            if unsigned:
                self.log(log_w, f"  ⚠ {len(unsigned)} driver có chữ ký KHÔNG hợp lệ:")
                self.log(log_w, "─" * 52)
                for raw in unsigned[:20]:
                    p = raw.split("|")
                    if len(p) >= 3:
                        name, status = p[1], p[2]
                        icon = "❌" if status == "NotSigned" else "⚠"
                        self.log(log_w, f"  {icon} {name:<35} [{status}]")
                        log_event(f"Unsigned driver: {name} [{status}]", "WARNING")
                self.log(log_w, "  💡 Driver không ký thường là nguyên nhân BSOD.")
                self.log(log_w, "     Gỡ cài đặt và tải driver chính hãng.")
            else:
                self.log(log_w, "  ✅ Tất cả driver trong System32\\drivers đều có chữ ký hợp lệ.")
            self.log(log_w, "═" * 52)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── BSOD: Recovery & Protection ────────────────────────────

    def _bsod_create_restore(self):
        """Tạo System Restore Point nhanh trước khi sửa."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator để tạo Restore Point!"); return
        desc = f"TruocKhiSuaBSOD_{datetime.now().strftime('%Y%m%d_%H%M')}"
        if not messagebox.askyesno("Tạo Restore Point",
                f"Tạo điểm khôi phục:\n  {desc}\n\nQuá trình mất 1–3 phút. Tiếp tục?"):
            return
        log_w = self.log_bsod
        def task():
            self.log(log_w, f"💾 Tạo Restore Point: {desc} …")
            ps = f'Checkpoint-Computer -Description "{desc}" -RestorePointType MODIFY_SETTINGS'
            rc, out = run_ps(ps, timeout=180)
            if rc == 0:
                self.log(log_w, "  ✅ Tạo Restore Point thành công!")
                log_event(f"Restore Point created: {desc}")
            else:
                self.log(log_w, f"  ⚠ rc={rc} — có thể System Protection chưa được bật.")
                self.log(log_w, "  💡 Bật: System Properties → System Protection → Configure → Turn On")
                for line in (out or "").splitlines():
                    if line.strip(): self.log(log_w, f"  {line}")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_list_restore(self):
        """Liệt kê các Restore Point hiện có."""
        log_w = self.log_bsod
        def task():
            self.log(log_w, "🔄 Restore Points hiện có …")
            ps = r"""
Get-ComputerRestorePoint |
  Sort-Object CreationTime -Descending |
  Select-Object -First 10 |
  ForEach-Object {
    "$($_.CreationTime.ToString('yyyy-MM-dd HH:mm'))  [$($_.RestorePointType)]  $($_.Description)"
  }
"""
            rc, out = run_ps(ps, timeout=20)
            lines = [l for l in (out or "").splitlines() if l.strip()]
            if lines:
                for line in lines:
                    self.log(log_w, f"  ✅ {line}")
            else:
                self.log(log_w, "  ⚠ Không có Restore Point nào, hoặc System Protection bị tắt.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _bsod_disable_autorestart(self):
        """Tắt Auto-Restart khi BSOD — để đọc mã lỗi kịp."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, _ = run_ps(
            r'Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl" '
            r'-Name AutoReboot -Value 0 -Type DWord', timeout=10)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔕 Auto-Restart BSOD: ĐÃ TẮT ✅")
            self.log(log_w, "  💡 Khi BSOD, màn hình sẽ đứng để bạn chụp mã lỗi.")
            self.log(log_w, "  💡 Nhớ bật lại sau khi xử lý xong!")
            log_event("AutoReboot BSOD = 0 (disabled)")
        else:
            self.log(log_w, f"  ⚠ Lỗi rc={rc}")

    def _bsod_enable_autorestart(self):
        """Bật lại Auto-Restart sau khi đã đọc được mã lỗi."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, _ = run_ps(
            r'Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl" '
            r'-Name AutoReboot -Value 1 -Type DWord', timeout=10)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔔 Auto-Restart BSOD: ĐÃ BẬT ✅")
            log_event("AutoReboot BSOD = 1 (enabled)")
        else:
            self.log(log_w, f"  ⚠ Lỗi rc={rc}")

    # ── BSOD: Safe Mode ────────────────────────────────────────

    def _bsod_set_safeboot(self):
        """bcdedit /set safeboot minimal — boot Safe Mode lần tiếp theo."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        if not messagebox.askyesno("Safe Mode",
                "Đặt chế độ Safe Mode cho lần khởi động tiếp theo?\n\n"
                "  • Lần boot tiếp sẽ vào Windows Safe Mode\n"
                "  • Dùng để gỡ driver xung đột\n"
                "  • Nhớ [Tắt Safe Mode] sau khi xử lý xong!\n\n"
                "Tiếp tục?"):
            return
        rc, out = run_cmd("bcdedit /set {current} safeboot minimal", timeout=15)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔐 Safe Mode: ĐÃ ĐẶT ✅")
            self.log(log_w, "  Khởi động lại để vào Safe Mode.")
            self.log(log_w, "  ⚠ Nhớ nhấn [Tắt Safe Mode] sau khi gỡ driver xong!")
            log_event("bcdedit safeboot minimal set")
        else:
            self.log(log_w, f"  ❌ Lỗi rc={rc}: {out[:80]}")

    def _bsod_clear_safeboot(self):
        """bcdedit /deletevalue safeboot — trở về boot bình thường."""
        if not is_admin():
            messagebox.showwarning("Quyền", "Cần Administrator!"); return
        rc, out = run_cmd("bcdedit /deletevalue {current} safeboot", timeout=15)
        log_w = self.log_bsod
        if rc == 0:
            self.log(log_w, "🔓 Safe Mode: ĐÃ TẮT ✅ — Boot tiếp theo sẽ bình thường.")
            log_event("bcdedit safeboot deleted (normal boot)")
        else:
            self.log(log_w, f"  ⚠ rc={rc} — có thể Safe Mode chưa được đặt. {out[:60]}")

