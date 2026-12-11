from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, queue, subprocess, copy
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

# [PERF] Giới hạn dòng log — khớp với ui/widgets.py
_LOG_MAX_LINES = 5_000



class BackupMixin:
    """Mixin — methods được inject vào TechTool thông qua đa kế thừa."""

    # Số mục copy song song (mỗi robocopy đã /MT:8 nội bộ). Dùng chung cho Khôi phục.
    MAX_WORKERS = 3

    def _build_backup_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        px = self._px

        # ── Notebook: Data | Driver ──────────────────────────────
        nb = ttk.Notebook(f)
        nb.pack(fill=tk.BOTH, expand=True, padx=px(6), pady=px(4))

        # ════════════════════════════════════════════════════════
        # SUB-TAB 1 — 📦 Sao lưu Dữ liệu
        # ════════════════════════════════════════════════════════
        tab_data = tk.Frame(nb, bg=C["panel"])
        nb.add(tab_data, text="  📦 Dữ liệu  ")

        self._build_source_selector(tab_data)
        sec = self._section(tab_data, "📂 Chọn dữ liệu cần backup")
        grid = tk.Frame(sec, bg=C["panel"])
        grid.pack(fill=tk.X, padx=8, pady=6)
        font_default_off = {"Fonts"}
        for i, key in enumerate(ITEM_KEYS):
            var = tk.BooleanVar(value=(key not in font_default_off))
            self.check_vars[key] = var
            display = "🔤 Fonts (Windows)" if key == "Fonts" else key.replace("_", " ")
            tk.Checkbutton(grid, text=display, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn
                           ).grid(row=i // 2, column=i % 2,
                                  sticky=tk.W, padx=16, pady=2)

        sec2 = self._section(tab_data, "💾 Nơi lưu backup")
        r1 = self._row(sec2)
        self._label(r1, "Thư mục lưu:")
        self._entry(r1, self.backup_path_var)
        self._btn(r1, "📁 Duyệt", lambda: self._browse(self.backup_path_var))
        r2 = self._row(sec2, pady=(0, 6))
        self._label(r2, "Tên backup:")
        self._entry(r2, self.backup_name_var)
        self._label(r2, "(để trống = tự tạo)", dim=True)
        r3 = self._row(sec2, pady=(0, 8))
        self._btn(r3, "📊 Ước tính dung lượng", self._estimate_size)
        tk.Label(r3, textvariable=self.estimate_var,
                 bg=C["panel"], fg=C["accent"], font=self._fnb).pack(side=tk.LEFT, padx=8)
        self._progress(tab_data, self.prog_bak_var, self.prog_bak_lbl)
        self.log_bak = self._log_widget(tab_data, color=C["log_fg"], height=9)

        # ════════════════════════════════════════════════════════
        # SUB-TAB 2 — 🔌 Backup & Restore Driver
        # ════════════════════════════════════════════════════════
        tab_drv = tk.Frame(nb, bg=C["panel"])
        nb.add(tab_drv, text="  🔌 Driver  ")

        # -- Backup Driver ------------------------------------
        sec_bk = self._section(tab_drv, "💾 Backup Driver")
        tk.Label(sec_bk,
                 text="  💡 Export toàn bộ driver ra thư mục — dùng pnputil /export-driver",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd,
                 pady=4).pack(anchor=tk.W, padx=8)
        r_bk1 = self._row(sec_bk)
        self._label(r_bk1, "Lưu vào:")
        self._entry(r_bk1, self._drv_path_var)
        self._btn(r_bk1, "📁 Duyệt", lambda: self._browse(self._drv_path_var))
        r_bk2 = self._row(sec_bk, pady=(0, px(2)))
        self._btn(r_bk2, "💾 BACKUP DRIVER (pnputil)",   self._backup_drivers, accent=True)
        self._btn(r_bk2, "📋 Liệt kê Driver",            self._list_drivers)
        r_bk3 = self._row(sec_bk, pady=(0, px(6)))
        self._btn(r_bk3, "🗜 DISM Export Driver",         self._drv_export_dism)
        self._btn(r_bk3, "🔍 Driver Integrity Check",     self._drv_integrity_check)

        # -- Restore Driver ------------------------------------
        sec_rst = self._section(tab_drv, "🔄 Khôi phục Driver")
        tk.Label(sec_rst,
                 text="  💡 Cài lại driver từ thư mục backup — dism /add-driver /recurse",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd,
                 pady=4).pack(anchor=tk.W, padx=8)
        r_rst1 = self._row(sec_rst)
        self._label(r_rst1, "Nguồn driver:")
        self._entry(r_rst1, self._drv_rst_var)
        self._btn(r_rst1, "📁 Duyệt", lambda: self._browse(self._drv_rst_var))
        r_rst2 = self._row(sec_rst)
        self._label(r_rst2, "Kết quả:")
        tk.Label(r_rst2, textvariable=self._drv_rst_status_var,
                 bg=C["panel"], fg=C["accent"], font=self._fn,
                 anchor=tk.W).pack(side=tk.LEFT, padx=4)
        r_rst3 = self._row(sec_rst, pady=(0, px(6)))
        self._btn(r_rst3, "🔄 KHÔI PHỤC DRIVER", self._restore_drivers_standalone,
                  accent=True)
        self._btn(r_rst3, "🔍 Quét driver thiếu", self._drv_scan_missing)

        self._progress(tab_drv, self.prog_drv_var, self.prog_drv_lbl)
        self.log_drv = self._log_widget(tab_drv, color="#67e8f9", height=10)

        # ── Bottom bar (chung) ───────────────────────────────────
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(
            self.log_drv if nb.index(nb.select()) == 1 else self.log_bak))
        self._btn(bot, "🚀 BẮT ĐẦU BACKUP", self._run_backup,
                  accent=True, side=tk.RIGHT)
        self._btn(bot, "📸 VSS BACKUP (file bị khóa)",
                  self._run_vss_backup, side=tk.RIGHT)


    def _build_source_selector(self, f):
        px = self._px
        sec = self._section(f, "🖥 Nguồn dữ liệu (Source)")
        if self._is_winpe:
            r1 = self._row(sec)
            self._label(r1, "Ổ Windows:")
            self.drive_combo = ttk.Combobox(r1, textvariable=self.win_drive_var,
                                            width=10, state="readonly")
            self.drive_combo.pack(side=tk.LEFT, padx=6)
            self._btn(r1, "🔄 Quét", self._refresh_drives)
            tk.Label(r1, textvariable=self.src_status_var,
                     bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT, padx=6)
            r2 = self._row(sec)
            self._label(r2, "User:")
            self.user_combo = ttk.Combobox(r2, textvariable=self.user_var,
                                           width=26, state="readonly")
            self.user_combo.pack(side=tk.LEFT, padx=6)
            self._btn(r2, "✅ Dùng", self._on_user_change)
            self.drive_combo.bind("<<ComboboxSelected>>",
                                  lambda e: self._on_drive_change())
            self.user_combo.bind("<<ComboboxSelected>>",
                                 lambda e: self._on_user_change())
            r3 = self._row(sec, pady=(2, 8))
            self._label(r3, "Source: ", dim=True)
            tk.Label(r3, textvariable=self.source_home_var,
                     bg=C["panel"], fg=C["success"], font=self._fnb).pack(side=tk.LEFT)
        else:
            r1 = self._row(sec)
            self._label(r1, "Thư mục tùy chọn:")
            self._entry(r1, self.custom_src_var)
            self._btn(r1, "📁", self._browse_src)
            self._btn(r1, "✅ Dùng", self._apply_custom_src)
            r2 = self._row(sec, pady=(2, 8))
            self._label(r2, "Source: ", dim=True)
            tk.Label(r2, textvariable=self.source_home_var,
                     bg=C["panel"], fg=C["success"], font=self._fnb).pack(side=tk.LEFT)

    def _build_target_selector(self, f):
        px = self._px
        sec = self._section(f, "🎯 Đích khôi phục (Target)")
        if self._is_winpe:
            r1 = self._row(sec)
            self._label(r1, "Thư mục tùy chọn:")
            self._entry(r1, self.custom_tgt_var)
            self._btn(r1, "📁", self._browse_tgt)
            self._btn(r1, "✅ Dùng", self._apply_custom_tgt)
            r2 = self._row(sec, pady=(2, 8))
            self._label(r2, "Target: ", dim=True)
            tk.Label(r2, textvariable=self.target_home_var,
                     bg=C["panel"], fg=C["success"], font=self._fnb).pack(side=tk.LEFT)
        else:
            r1 = self._row(sec)
            self._label(r1, f"User đích ({sys_drive()}Users):")
            self.restore_user_combo = ttk.Combobox(r1, textvariable=self.restore_user_var,
                                                   width=26, state="readonly")
            self.restore_user_combo.pack(side=tk.LEFT, padx=6)
            self._btn(r1, "🔄 Quét", self._refresh_win_users)
            r2 = self._row(sec)
            self._label(r2, "Thủ công:")
            self._entry(r2, self.custom_tgt_var)
            self._btn(r2, "📁", self._browse_tgt)
            self._btn(r2, "✅ Dùng", self._apply_custom_tgt)
            r3 = self._row(sec, pady=(2, 8))
            self._label(r3, "Target: ", dim=True)
            tk.Label(r3, textvariable=self.target_home_var,
                     bg=C["panel"], fg=C["success"], font=self._fnb).pack(side=tk.LEFT)
            self.restore_user_combo.bind("<<ComboboxSelected>>",
                                         lambda e: self._on_restore_user_change())

    # ─────────────────── LOG / TICK ──────────────────────────────

    def log(self, widget: tk.Text, msg: str):
        self._log_q.put((widget, msg))

    def _ui_tick(self):
        """
        [PERF] Gộp tối đa 120 message/tick vào dict theo widget.
        [PERF] Giới hạn _LOG_MAX_LINES để tránh memory leak trên session dài.
        """
        batch: dict[tk.Text, list[str]] = {}
        try:
            for _ in range(120):
                w, m = self._log_q.get_nowait()
                batch.setdefault(w, []).append(m)
        except queue.Empty:
            pass
        if batch:
            ts = datetime.now().strftime("%H:%M:%S")
            for widget, msgs in batch.items():
                widget.configure(state="normal")
                for m in msgs:
                    widget.insert(tk.END, f"[{ts}] {m}\n")
                # [PERF] Cắt bỏ phần đầu nếu vượt giới hạn
                line_count = int(widget.index(tk.END).split(".")[0])
                if line_count > _LOG_MAX_LINES:
                    widget.delete("1.0", f"{line_count - _LOG_MAX_LINES}.0")
                widget.see(tk.END)
                widget.configure(state="disabled")
        self.root.after(self.LOG_TICK_MS, self._ui_tick)

    def _clear_log(self, w: tk.Text):
        # Thread-safe: nếu gọi từ worker thread → schedule lên main thread
        if threading.current_thread() is not threading.main_thread():
            self.root.after(0, self._clear_log, w)
            return
        w.configure(state="normal")
        w.delete("1.0", tk.END)
        w.configure(state="disabled")

    # ─────────────────── COPY STATS ──────────────────────────────

    def _reset_copy_stats(self):
        with self._copy_lock:
            self._copy_ok        = 0
            self._copy_fail      = 0
            self._copy_skipped   = 0
            self._copy_fail_list = []
            self._copy_ok_list   = []
            self._copy_skip_list = []

    def _safe_copy(self, src_raw, dst_raw):
        """
        Copy file đơn với retry 3× khi file bị lock.
        Thread-safe. Ghi kết quả vào ok_list / fail_list / skip_list.
        """
        src = Path(src_raw) if not isinstance(src_raw, Path) else src_raw
        dst = Path(dst_raw) if not isinstance(dst_raw, Path) else dst_raw

        if not src.exists():
            with self._copy_lock:
                self._copy_fail += 1
                if len(self._copy_fail_list) < 10000:
                    self._copy_fail_list.append(
                        (str(src), str(dst), "FileNotFound — file bị xóa trước khi copy"))
            return

        # Bỏ qua symlink trỏ ra ngoài (dangling)
        if src.is_symlink() and not src.resolve().exists():
            with self._copy_lock:
                self._copy_skipped += 1
                if len(self._copy_skip_list) < 10000:
                    self._copy_skip_list.append(
                        (str(src), "Symlink không hợp lệ (dangling)"))
            return

        last_err = None
        for attempt in range(3):
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                safe_copy2(src, dst)
                try:
                    sz = src.stat().st_size
                except OSError:
                    sz = 0
                with self._copy_lock:
                    self._copy_ok += 1
                    if len(self._copy_ok_list) < 50000:
                        self._copy_ok_list.append((str(src), str(dst), sz))
                return
            except (PermissionError, OSError) as e:
                last_err = e
                time.sleep(0.2 * (attempt + 1))

        # 3 lần vẫn thất bại
        err_msg = _classify_error(last_err)
        with self._copy_lock:
            self._copy_fail += 1
            if len(self._copy_fail_list) < 10000:
                self._copy_fail_list.append((str(src), str(dst), err_msg))

    def _write_fail_report(self, folder_raw, filename, header):
        """Wrapper tương thích ngược — gọi _write_backup_report."""
        return self._write_backup_report(folder_raw, filename, header)

    def _write_backup_report(self, folder_raw, filename: str, header: str) -> "Path | None":
        """
        Ghi báo cáo backup chi tiết ra file .txt với các mục:

          ── TỔNG QUAN ──────────────────────────────────────────
          • Thời điểm chạy, hostname, user
          • Tổng OK / FAIL / SKIP, tổng dung lượng đã copy

          ── FILE THÀNH CÔNG ────────────────────────────────────
          • Danh sách từng file đã copy OK: src → dst (size)

          ── FILE LỖI ───────────────────────────────────────────
          • Từng file lỗi: src → dst | NGUYÊN NHÂN cụ thể (tiếng Việt)
          • Nhóm lỗi theo loại (Access Denied / Disk Full / ...)

          ── FILE BỎ QUA ────────────────────────────────────────
          • Từng file / item bị skip và lý do

          ── THỐNG KÊ ───────────────────────────────────────────
          • Top 10 file lớn nhất đã copy
          • Phân bổ lỗi theo loại
        """
        try:
            folder = Path(folder_raw) if not isinstance(folder_raw, Path) else folder_raw
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / filename

            with self._copy_lock:
                ok       = self._copy_ok
                fail     = self._copy_fail
                sk       = self._copy_skipped
                fail_lst = list(self._copy_fail_list)
                ok_lst   = list(self._copy_ok_list)
                skip_lst = list(self._copy_skip_list)

            now_str   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            hostname  = os.environ.get("COMPUTERNAME", "?")
            username  = os.environ.get("USERNAME",     "?")
            total_sz  = sum(sz for _, _, sz in ok_lst)
            SEP       = "═" * 70
            SEP2      = "─" * 70

            lines: list[str] = []

            # ── Header ──────────────────────────────────────────────
            lines += [
                SEP,
                f"  BÁO CÁO SAO LƯU CHI TIẾT",
                f"  {header}",
                SEP,
                f"  Thời gian   : {now_str}",
                f"  Máy tính    : {hostname}",
                f"  Tài khoản   : {username}",
                f"  Thư mục lưu : {folder}",
                SEP2,
            ]

            # ── Tổng quan ────────────────────────────────────────────
            lines += [
                "",
                "┌─ TỔNG QUAN " + "─" * 58 + "┐",
                f"│  ✅ Thành công  : {ok:>7,} file       ({fmt_size(total_sz)} đã sao lưu)",
                f"│  ❌ Lỗi         : {fail:>7,} file",
                f"│  ⏭  Bỏ qua     : {sk:>7,} item",
                f"│  📊 Tổng xử lý : {ok + fail + sk:>7,} mục",
                "└" + "─" * 70 + "┘",
                "",
            ]

            # ── File lỗi ─────────────────────────────────────────────
            lines.append(f"{'─'*70}")
            lines.append(f"❌  FILE LỖI  ({len(fail_lst):,} mục)")
            lines.append(f"{'─'*70}")
            if not fail_lst:
                lines.append("  (Không có file nào lỗi — sao lưu hoàn hảo ✅)")
            else:
                # Nhóm theo loại lỗi
                groups: dict[str, list[tuple]] = {}
                for s, d, e in fail_lst:
                    # Lấy nhóm từ ký tự đầu tiên của thông báo lỗi
                    key = e.split("(")[0].strip()[:60]
                    groups.setdefault(key, []).append((s, d, e))

                for group_name, items in sorted(groups.items(),
                                                key=lambda x: -len(x[1])):
                    lines.append(f"\n  [{len(items):,} file] {group_name}")
                    lines.append("  " + "·" * 66)
                    for s, d, e in items[:200]:
                        s_short = _shorten_path(s, 60)
                        lines.append(f"  SRC  {s_short}")
                        lines.append(f"  DST  {_shorten_path(d, 60)}")
                        lines.append(f"  LỖI  {e}")
                        lines.append("")
                    if len(items) > 200:
                        lines.append(f"  … (còn {len(items) - 200:,} file nữa trong nhóm này)")

            lines.append("")

            # ── File bỏ qua ──────────────────────────────────────────
            lines.append(f"{'─'*70}")
            lines.append(f"⏭  FILE / ITEM BỎ QUA  ({len(skip_lst):,} mục)")
            lines.append(f"{'─'*70}")
            if not skip_lst:
                lines.append("  (Không có item nào bị bỏ qua)")
            else:
                for s, reason in skip_lst[:2000]:
                    lines.append(f"  {_shorten_path(s, 64)}")
                    lines.append(f"    → {reason}")
                if len(skip_lst) > 2000:
                    lines.append(f"  … (còn {len(skip_lst) - 2000:,} item nữa)")
            lines.append("")

            # ── File thành công ──────────────────────────────────────
            lines.append(f"{'─'*70}")
            lines.append(f"✅  FILE THÀNH CÔNG  ({len(ok_lst):,} file — {fmt_size(total_sz)})")
            lines.append(f"{'─'*70}")
            if not ok_lst:
                lines.append("  (Chưa có file nào được ghi nhận OK)")
            else:
                # Top 20 file lớn nhất
                sorted_ok = sorted(ok_lst, key=lambda x: x[2], reverse=True)
                lines.append(f"  ▸ Top 20 file LỚN NHẤT:")
                for s, d, sz in sorted_ok[:20]:
                    lines.append(f"    {fmt_size(sz):>12}  {_shorten_path(s, 56)}")
                lines.append("")

                # Toàn bộ danh sách (giới hạn 20000 dòng)
                MAX_OK_LINES = 20_000
                lines.append(f"  ▸ Danh sách đầy đủ (tối đa {MAX_OK_LINES:,} dòng):")
                for i, (s, d, sz) in enumerate(ok_lst):
                    if i >= MAX_OK_LINES:
                        lines.append(f"    … (còn {len(ok_lst) - MAX_OK_LINES:,} file nữa)")
                        break
                    lines.append(f"    {fmt_size(sz):>12}  {_shorten_path(s, 56)}")
            lines.append("")

            # ── Thống kê lỗi theo loại ───────────────────────────────
            if fail_lst:
                lines.append(f"{'─'*70}")
                lines.append("📊  PHÂN BỔ LỖI THEO LOẠI")
                lines.append(f"{'─'*70}")
                counter: dict[str, int] = {}
                for _, _, e in fail_lst:
                    key = e.split("(")[0].strip()[:60]
                    counter[key] = counter.get(key, 0) + 1
                for lbl, cnt in sorted(counter.items(), key=lambda x: -x[1]):
                    bar = "█" * min(cnt * 40 // max(counter.values(), 1), 40)
                    lines.append(f"  {cnt:>5,}  {bar:<40}  {lbl}")
                lines.append("")

            # ── Footer ───────────────────────────────────────────────
            lines += [
                SEP,
                f"  Kết thúc báo cáo — {now_str}",
                SEP,
            ]

            path.write_text("\n".join(lines), encoding="utf-8")
            return path

        except Exception as e:
            try:
                # Fallback: ghi báo cáo đơn giản nhất
                path = Path(folder_raw) / filename
                with open(path, "w", encoding="utf-8") as fp:
                    fp.write(f"{header}\nLỗi khi ghi báo cáo chi tiết: {e}\n")
                return path
            except Exception:
                return None

    # ─────────────────── PROCESS KILLER ──────────────────────────

    def _kill_procs(self, items: list[Item], keys: list[str], log_w: tk.Text):
        wanted = {p.lower() for it in items if it.key in keys for p in it.procs}
        if not wanted:
            return
        for name in wanted:
            run_cmd(f"taskkill /IM {name} /T", timeout=60)
            time.sleep(0.8)
            _, tl = run_cmd(f'tasklist /FI "IMAGENAME eq {name}"', timeout=30)
            if name.lower() in (tl or "").lower():
                run_cmd(f"taskkill /F /IM {name} /T", timeout=60)
                self.log(log_w, f"🛑 Force kill: {name}")
            else:
                self.log(log_w, f"⏹ Đã đóng: {name}")

    # ─────────────────── COPY HELPERS ────────────────────────────

    def _copy_item(self, it, backup_root_raw, log_w: tk.Text) -> bool:
        # Ép kiểu Path an toàn
        src = Path(it.src) if not isinstance(it.src, Path) else it.src
        backup_root = Path(backup_root_raw) if not isinstance(backup_root_raw, Path) else backup_root_raw
        
        if not src.exists():
            with self._copy_lock:
                self._copy_skipped += 1
                if len(self._copy_skip_list) < 10000:
                    self._copy_skip_list.append(
                        (str(src), f"Không tồn tại — item [{it.key}] bỏ qua"))
            self.log(log_w, f"⚠ Bỏ qua {it.key} (không tìm thấy)")
            return False

        dst = backup_root / it.key
        try:
            if src.is_dir():
                self.log(log_w, f"📦 Copy thư mục: {it.key} …")
                # Đảm bảo thư mục đích tồn tại
                dst.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dst, dirs_exist_ok=True,
                                copy_function=self._safe_copy,
                                ignore_dangling_symlinks=True)
            else:
                self.log(log_w, f"📄 Copy file: {it.key} …")
                dst.parent.mkdir(parents=True, exist_ok=True)
                # Gọi safe_copy với đối tượng Path
                self._safe_copy(src, dst)

            self.log(log_w, f"✅ Xong: {it.key}")
            return True
        except Exception as e:
            self.log(log_w, f"❌ Lỗi {it.key}: {e}")
            return False

    def _restore_item(self, it, backup_root_raw, log_w: tk.Text) -> bool:
        # Ép kiểu Path an toàn
        backup_root = Path(backup_root_raw) if not isinstance(backup_root_raw, Path) else backup_root_raw
        pack = backup_root / it.key
        target = Path(it.src) if not isinstance(it.src, Path) else it.src

        if not pack.exists():
            self.log(log_w, f"ℹ Không có backup: {it.key}")
            return False
            
        try:
            if it.kind == "file":
                cands = list(pack.glob("*"))
                if not cands:
                    self.log(log_w, f"⚠ Backup rỗng: {it.key}")
                    return False
                target.parent.mkdir(parents=True, exist_ok=True)
                self._safe_copy(cands[0], target)
            else:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copytree(pack, target, dirs_exist_ok=True,
                                copy_function=self._safe_copy,
                                ignore_dangling_symlinks=True)
            self.log(log_w, f"✅ Restore: {it.key}")
            return True
        except Exception as e:
            self.log(log_w, f"❌ Lỗi restore {it.key}: {e}")
            return False

    def _set_prog(self, var, lbl, done, total, text=None):
        # Giữ nguyên logic thanh Progress bar của bạn
        pct = int(done / total * 100) if total else 0
        self.root.after(0, lambda: var.set(pct))
        t = text if text is not None else (f"{done}/{total} ({pct}%)" if total else "")
        self.root.after(0, lambda: lbl.set(t))

    # ─────────────────── BACKUP (v2 — Robocopy Edition) ──────────

    def _estimate_size(self):
        sel   = [k for k, v in self.check_vars.items() if v.get()]
        items = [it for it in self.items_source if it.key in sel]
        if not items:
            self.estimate_var.set("Chưa chọn mục nào"); return
        self.estimate_var.set("⏳ Đang tính …")
        threading.Thread(target=self._estimate_size_worker,
                         args=(items,), daemon=True).start()

    def _estimate_size_worker(self, items):
        total = 0
        for it in items:
            if it.src.exists():
                try:
                    total += (get_dir_size(it.src)
                              if it.src.is_dir() else it.src.stat().st_size)
                except OSError:
                    pass
        self.root.after(0, lambda: self.estimate_var.set(f"📦 {fmt_size(total)}"))

    # ── VSS Backup (v5.17) ───────────────────────────────────────

    def _vss_backup(self, src_drive: str, backup_dest: Path,
                    log_w: tk.Text, items: list | None = None) -> bool:
        """
        [BAK v5.17] Backup qua Volume Shadow Copy Service (VSS).
        Giải quyết vấn đề file bị khóa (Chrome, Outlook .ost, NTUSER.DAT).
        VSS tạo snapshot nhất quán toàn volume — không cần đóng ứng dụng.

        Cơ chế:
          1. Tạo VSS shadow copy của src_drive (khoảng 100ms freeze I/O)
          2. Robocopy từng mục đã chọn từ shadow path → backup_dest/<key>
          3. Xóa shadow copy sau khi hoàn tất

        Yêu cầu: Admin + VSS service đang chạy (Volume Shadow Copy).
        Fallback: nếu VSS thất bại → trả về False → caller dùng Robocopy thường.
        """
        if not is_admin():
            self.log(log_w, "  ⚠ VSS cần Admin — bỏ qua, dùng Robocopy thông thường.")
            return False

        self.log(log_w, "📸 Tạo VSS Shadow Copy …")
        ps_create = f"""
# Tạo VSS snapshot của drive {src_drive}
$class  = [WMICLASS]'root\\cimv2:win32_shadowcopy'
$result = $class.Create('{src_drive}\\', 'ClientAccessible')
if ($result.ReturnValue -ne 0) {{
    Write-Output "VSS_ERROR=$($result.ReturnValue)"
    exit 1
}}
$shadowID   = $result.ShadowID
$shadowPath = (Get-WmiObject Win32_ShadowCopy | Where-Object ID -eq $shadowID).DeviceObject
Write-Output "SHADOW_ID=$shadowID"
Write-Output "SHADOW_PATH=$shadowPath"
"""
        rc_c, out_c = run_ps(ps_create, timeout=60)
        if rc_c != 0:
            self.log(log_w,
                f"  ❌ Tạo VSS thất bại rc={rc_c}: {(out_c or '')[:120]}")
            return False

        shadow_id   = ""
        shadow_path = ""
        for line in (out_c or "").splitlines():
            if line.startswith("SHADOW_ID="):
                shadow_id = line.split("=", 1)[1].strip()
            elif line.startswith("SHADOW_PATH="):
                shadow_path = line.split("=", 1)[1].strip()

        if not shadow_path:
            self.log(log_w, "  ❌ Không lấy được SHADOW_PATH — VSS thất bại.")
            return False

        self.log(log_w, f"  ✅ Shadow: {shadow_path}")
        self.log(log_w, "📦 Robocopy từ shadow path …")

        # Copy từng mục đã chọn từ shadow → backup_dest/<key> (cùng bố cục với
        # backup thường, để tab Khôi phục đọc được).
        # Robocopy không đọc được \\?\GLOBALROOT\... trực tiếp (rc=16) →
        # mount shadow qua symlink thư mục (cần dấu \ cuối ở target).
        link = Path(tempfile.gettempdir()) / f"KhanhTool_VSS_{shadow_id.strip('{}')[:8] or os.getpid()}"
        ok = True
        try:
            if link.exists() or link.is_symlink():
                os.rmdir(link)
            os.symlink(shadow_path.rstrip("\\") + "\\", link, target_is_directory=True)
            shadow_root = str(link)
            n_items = 0
            for it in (items or []):
                src = Path(it.src)
                if src.drive.upper() != src_drive.upper():
                    self.log(log_w, f"  ⏭ {it.key}: khác ổ {src_drive} — bỏ qua")
                    continue
                rel = str(src)[len(src.anchor):]
                shadow_src = Path(shadow_root + "\\" + rel)
                n_items += 1
                if it.kind == "file" or src.is_file():
                    dst_dir = backup_dest / it.key
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        shutil.copy2(shadow_src, dst_dir / src.name)
                        self.log(log_w, f"  ✅ {it.key}")
                    except OSError as e:
                        if src.exists():
                            ok = False
                            self.log(log_w, f"  ❌ {it.key}: {e}")
                    continue
                if not src.exists():
                    self.log(log_w, f"  ⏭ {it.key}: không tồn tại")
                    continue
                self.log(log_w, f"  📦 {it.key} …")
                if not self._robocopy_dir(shadow_src, backup_dest / it.key, log_w):
                    ok = False
            if n_items == 0:
                self.log(log_w, "  ⚠ Không có mục nào trên ổ này để backup.")
                ok = False
        except Exception as e:
            self.log(log_w, f"  ❌ Robocopy VSS exception: {e}")
            ok = False
        finally:
            try:
                if link.is_symlink():
                    os.rmdir(link)   # chỉ gỡ symlink, không đụng dữ liệu
            except OSError:
                pass
            # Luôn xóa shadow copy sau khi xong để không chiếm dung lượng
            if shadow_id:
                ps_del = (
                    f"Get-WmiObject Win32_ShadowCopy | "
                    f"Where-Object {{$_.ID -eq '{shadow_id}'}} | "
                    f"ForEach-Object {{$_.Delete()}}"
                )
                run_ps(ps_del, timeout=20)
                self.log(log_w, f"  🗑 Shadow copy {shadow_id[:8]}… đã xóa.")

        return ok

    def _verify_backup_sample(
            self, src_root: Path, dst_root: Path,
            log_w: tk.Text, sample_pct: float = 0.05) -> tuple[int, int]:
        """
        [BAK v5.17] CRC32 spot-check ngẫu nhiên ~5% file sau backup/restore.
        So sánh CRC32 của file nguồn và đích — phát hiện bad sector, corrupt.
        Trả về (ok_count, fail_count).
        """
        self.log(log_w, f"🔍 Verify spot-check {sample_pct*100:.0f}% file …")
        try:
            all_files = [f for f in src_root.rglob("*") if f.is_file()]
        except Exception as e:
            self.log(log_w, f"  ⚠ Không quét được src: {e}")
            return 0, 0

        n_sample = max(1, int(len(all_files) * sample_pct))
        sample   = random.sample(all_files, min(n_sample, len(all_files)))
        ok = fail = 0

        for src_f in sample:
            try:
                rel   = src_f.relative_to(src_root)
                dst_f = dst_root / rel
                if not dst_f.exists():
                    fail += 1
                    continue
                src_crc = zlib.crc32(src_f.read_bytes()) & 0xFFFFFFFF
                dst_crc = zlib.crc32(dst_f.read_bytes()) & 0xFFFFFFFF
                if src_crc == dst_crc:
                    ok += 1
                else:
                    fail += 1
                    self.log(log_w,
                        f"  ⚠ CRC mismatch: {rel} "
                        f"(src={src_crc:08x} dst={dst_crc:08x})")
            except OSError:
                fail += 1

        total = ok + fail
        rate  = (ok / total * 100) if total else 0
        icon  = "✅" if fail == 0 else ("⚠" if rate >= 90 else "❌")
        self.log(log_w,
            f"  {icon} Verify: {ok}/{total} OK ({rate:.1f}%) | FAIL={fail}")
        log_event(f"Backup verify: {ok}/{total} CRC OK, fail={fail}", "INFO")
        return ok, fail

    # ── WiFi export ──────────────────────────────────────────────

    def _export_wifi_profiles(self, backup_root: Path, log_w: tk.Text) -> bool:
        """
        Export toàn bộ WiFi profiles vào backup_root/WiFi_Profiles/.
        FIX v5.9: enumerate profile list trước, export từng cái riêng lẻ.
        Thread-safe — chỉ log, không touch UI. Trả về True nếu export >= 1 profile.
        """
        wifi_dir = backup_root / "WiFi_Profiles"
        try:
            wifi_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self.log(log_w, f"⚠ Không tạo được WiFi_Profiles/: {e}")
            return False

        # Bước 1: lấy danh sách tên profile (netsh thuần — không cần PS)
        rc0, raw = run_cmd("netsh wlan show profiles", timeout=15)
        profiles: list[str] = []
        for line in (raw or "").splitlines():
            for marker in ("All User Profile", "Cấu hình người dùng", "User Profile"):
                if marker in line and ":" in line:
                    name = line.split(":", 1)[1].strip()
                    if name:
                        profiles.append(name)
                    break

        if not profiles:
            self.log(log_w, "⚠ WiFi: Không tìm thấy profile nào (WLAN service tắt?)")
            return False

        # Bước 2: export từng profile
        ok = fail = 0
        admin = is_admin()
        key_flag = "key=clear" if admin else ""
        for name in profiles:
            try:
                rc, out = run_cmd(
                    f'netsh wlan export profile name="{name}" folder="{wifi_dir}" {key_flag}',
                    timeout=15)
                if rc == 0:
                    ok += 1
                else:
                    fail += 1
                    self.log(log_w, f"  WiFi ❌ {name}: rc={rc}")
            except Exception as e:
                fail += 1
                self.log(log_w, f"  WiFi ❌ {name}: {e}")

        xmls = list(wifi_dir.glob("*.xml"))
        self.log(log_w,
                 f"✅ WiFi Profiles: {len(xmls)} XML"
                 f"  ({ok} OK / {fail} FAIL)"
                 f"  {'[+key]' if admin else '[no key — cần Admin]'}")
        return len(xmls) > 0

    # ── Robocopy wrapper ─────────────────────────────────────────

    @staticmethod
    def _robocopy_available() -> bool:
        """Robocopy có sẵn từ Windows Vista+, kiểm tra phòng thủ."""
        return bool(
            shutil.which("robocopy") or
            Path(os.environ.get("SystemRoot", r"C:\Windows"),
                 "System32", "robocopy.exe").exists()
        )

    def _robocopy_dir(self, src: Path, dst: Path, log_w: tk.Text) -> bool:
        """
        Copy một thư mục bằng Robocopy với cờ:
          /E      — bao gồm subdirs rỗng
          /COPY:DAT /DCOPY:DAT — data, attributes, timestamps (không copy ACL:
                    /COPYALL cần quyền "Manage Auditing" và mang SID máy cũ)
          /XJ     — bỏ qua junction (tránh vòng lặp AppData)
          /R:3    — retry 3 lần khi file bị lock
          /W:5    — chờ 5 giây giữa mỗi retry
          /MT:8   — 8 luồng I/O song song
          /NFL /NDL /NP — output gọn, không spam tiến trình %

        Exit code Robocopy: 0–7 = thành công (bit-flags), ≥ 8 = lỗi thật.
        """
        dst.mkdir(parents=True, exist_ok=True)
        cmd = [
            "robocopy",
            str(src), str(dst),
            "/E", "/COPY:DAT", "/DCOPY:DAT", "/XJ",
            "/R:3", "/W:5",
            "/MT:8",
            "/NFL", "/NDL", "/NP",
            "/UNICODE",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
            )
            for raw_line in proc.stdout:          # type: ignore[union-attr]
                line = raw_line.rstrip()
                if not line:
                    continue
                low = line.lower()
                # Chỉ log các dòng quan trọng — tránh spam
                if any(tok in low for tok in
                       ("error", "lỗi", "denied", "new file",
                        "newer", "extra", "retry")):
                    self.log(log_w, f"  robo> {line}")

            proc.wait(timeout=7200)   # tối đa 2 giờ
            rc = proc.returncode
            success = rc is not None and rc < 8
            self.log(log_w, f"  {'✅' if success else '❌'} Robocopy rc={rc} ({src.name})")
            return success

        except FileNotFoundError:
            self.log(log_w, "❌ robocopy.exe không tìm thấy — fallback shutil")
            # Fallback an toàn
            try:
                shutil.copytree(src, dst, dirs_exist_ok=True,
                                copy_function=self._safe_copy,
                                ignore_dangling_symlinks=True)
                return True
            except Exception as fe:
                self.log(log_w, f"❌ Fallback shutil cũng lỗi: {fe}")
                return False
        except subprocess.TimeoutExpired:
            self.log(log_w, f"❌ Robocopy timeout: {src}")
            return False

    def _copy_item_robo(self, it: "Item", backup_root: Path,
                        log_w: tk.Text) -> bool:
        """
        Copy một Item vào backup_root.
        - Thư mục → Robocopy (/R:3 /W:5)
        - File đơn → _safe_copy (retry 3×)
        Thread-safe: cập nhật _copy_ok / _copy_fail qua _copy_lock.
        """
        src = Path(it.src) if not isinstance(it.src, Path) else it.src

        if not src.exists():
            with self._copy_lock:
                self._copy_skipped += 1
                if len(self._copy_skip_list) < 10000:
                    self._copy_skip_list.append(
                        (str(src), f"Không tồn tại — item [{it.key}] bỏ qua"))
            self.log(log_w, f"⚠ Bỏ qua {it.key} (không tồn tại)")
            return False

        dst = backup_root / it.key
        try:
            if src.is_dir():
                self.log(log_w, f"📦 Robocopy: {it.key} …")
                ok = self._robocopy_dir(src, dst, log_w)
            else:
                self.log(log_w, f"📄 Copy file: {it.key} …")
                dst.mkdir(parents=True, exist_ok=True)
                self._safe_copy(src, dst / src.name)
                ok = True

            with self._copy_lock:
                if ok:
                    self._copy_ok += 1
                else:
                    self._copy_fail += 1
                    if len(self._copy_fail_list) < 5000:
                        self._copy_fail_list.append(
                            (str(src), str(dst), "robocopy_rc>=8"))
            if ok:
                self.log(log_w, f"✅ Xong: {it.key}")
            return ok

        except Exception as e:
            with self._copy_lock:
                self._copy_fail += 1
                if len(self._copy_fail_list) < 5000:
                    self._copy_fail_list.append((str(src), str(dst), repr(e)))
            self.log(log_w, f"❌ Lỗi {it.key}: {e}")
            return False

    # ── SHA-256 manifest ─────────────────────────────────────────

    @staticmethod
    def _sha256_file(path: Path, chunk: int = 1 << 20) -> str:
        """Tính SHA-256 của file theo từng chunk 1 MB — không load hết vào RAM."""
        h = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                while True:
                    data = f.read(chunk)
                    if not data:
                        break
                    h.update(data)
            return h.hexdigest()
        except OSError:
            return "ERROR"

    def _build_manifest(self, backup_root: Path, log_w: tk.Text) -> "Path | None":
        """
        Duyệt toàn bộ backup_root, tính SHA-256 mỗi file, ghi manifest.json.
        Chạy trên worker thread — không block UI.
        Schema manifest.json:
          {
            "created_at": ISO-8601,
            "backup_root": str,
            "tool_version": str,
            "total_files": int,
            "total_size": int,
            "files": {
              "relative/path": {"size": int, "sha256": str}
            }
          }
        """
        self.log(log_w, "🔏 Tạo manifest.json (SHA-256) …")
        manifest: dict = {
            "created_at":   datetime.now().isoformat(timespec="seconds"),
            "backup_root":  str(backup_root),
            "tool_version": APP_VERSION,
            "files":        {},
        }
        try:
            all_files = [p for p in backup_root.rglob("*") if p.is_file()]
            total = len(all_files)
            self.log(log_w, f"  Hash {total} files …")

            for i, fp in enumerate(all_files, 1):
                # Bỏ qua chính manifest để tránh hash circular
                if fp.name == "manifest.json":
                    continue
                rel  = fp.relative_to(backup_root).as_posix()
                size = fp.stat().st_size
                sha  = self._sha256_file(fp)
                manifest["files"][rel] = {"size": size, "sha256": sha}
                if i % 500 == 0 or i == total:
                    self.log(log_w, f"  Hash: {i}/{total}")

            manifest["total_files"] = len(manifest["files"])
            manifest["total_size"]  = sum(
                v["size"] for v in manifest["files"].values())

            out = backup_root / "manifest.json"
            out.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8")
            self.log(log_w, f"✅ manifest.json ({manifest['total_files']} entries) → {out.name}")
            return out

        except Exception as e:
            self.log(log_w, f"❌ Lỗi tạo manifest: {e}")
            return None

    # ── Main backup entry point ───────────────────────────────────

    def _run_backup(self):
        """
        UI entry point (nút SAO LƯU).
        Validate input → spawn daemon thread → _start_backup().
        Không block UI thread.
        """
        if not self.items_source:
            messagebox.showwarning("Lỗi", "Chưa chọn Source UserHome!"); return
        dest = self.backup_path_var.get().strip()
        if not dest:
            messagebox.showwarning("Lỗi", "Chưa chọn nơi lưu!"); return
        sel = [k for k, v in self.check_vars.items() if v.get()]
        if not sel:
            messagebox.showwarning("Lỗi", "Chưa chọn mục nào!"); return
        if any("Profile" in k for k in sel):
            if not messagebox.askyesno(
                    "Cảnh báo",
                    "Backup profile trình duyệt chứa cookie/mật khẩu.\nTiếp tục?"):
                return

        name = (self._sanitize(self.backup_name_var.get().strip()) or
                f"Backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
        backup_root = Path(dest) / name
        err = self._bak_dest_conflict(
            backup_root, [it for it in self.items_source if it.key in sel])
        if err:
            messagebox.showwarning("Nơi lưu không hợp lệ", err); return

        threading.Thread(
            target=self._start_backup,
            args=(backup_root, sel),
            daemon=True,
        ).start()

    @staticmethod
    def _bak_dest_conflict(backup_root: Path, items: list) -> str:
        """Trả về thông báo lỗi nếu nơi lưu nằm trong 1 thư mục nguồn (copy đệ quy vào chính nó)."""
        try:
            dst = Path(os.path.abspath(backup_root))
        except Exception:
            return ""
        for it in items:
            src = Path(os.path.abspath(it.src))
            if dst == src or src in dst.parents:
                return (f"Nơi lưu backup nằm bên trong mục [{it.key}]:\n{src}\n\n"
                        "Backup sẽ tự copy vào chính nó. Hãy chọn ổ/thư mục khác "
                        "(nên dùng ổ D:, USB hoặc ổ ngoài).")
        return ""

    def _write_source_info(self, backup_root: Path, items: list) -> None:
        """Ghi _source.json (user/máy nguồn) để tab Khôi phục ánh xạ user chính xác."""
        user = ""
        for it in items:
            parts = Path(it.src).parts
            low = [p.lower() for p in parts]
            if "users" in low and low.index("users") + 1 < len(parts):
                user = parts[low.index("users") + 1]
                break
        try:
            (backup_root / "_source.json").write_text(json.dumps({
                "source_user": user,
                "computer": os.environ.get("COMPUTERNAME", ""),
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "items": [it.key for it in items],
                "tool_version": APP_VERSION,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _run_vss_backup(self):
        """
        [BAK v5.17] UI entry point cho VSS Backup.
        Tự động phát hiện drive chứa UserHome → tạo VSS snapshot → backup.
        Giải quyết trường hợp Chrome, Outlook, hay app khác đang mở.
        """
        dest = self.backup_path_var.get().strip()
        if not dest:
            messagebox.showwarning("Lỗi", "Chưa chọn nơi lưu backup!"); return
        if not is_admin():
            messagebox.showwarning(
                "Cần quyền Admin",
                "VSS Backup yêu cầu quyền Administrator.\n"
                "Hãy chạy lại tool bằng 'Run as Administrator'."); return

        # Lấy drive từ source home
        src_home = Path(self.source_home_var.get().strip()
                        if hasattr(self, "source_home_var")
                        else os.environ.get("USERPROFILE", "C:\\Users\\Default"))
        src_drive = src_home.drive or "C:"

        sel = [k for k, v in self.check_vars.items() if v.get()]
        items = [it for it in self.items_source if it.key in sel]
        if not items:
            messagebox.showwarning("Lỗi", "Chưa chọn mục nào!"); return

        name = (self._sanitize(self.backup_name_var.get().strip()) or
                f"VSS_Backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
        backup_root = Path(dest) / name
        err = self._bak_dest_conflict(backup_root, items)
        if err:
            messagebox.showwarning("Nơi lưu không hợp lệ", err); return

        if not messagebox.askyesno(
            "Xác nhận VSS Backup",
            f"Backup qua VSS Shadow Copy:\n"
            f"  Drive: {src_drive}\\\n"
            f"  Đích : {backup_root}\n\n"
            "VSS sẽ tạo snapshot volume — khoảng 100ms I/O freeze.\n"
            "File bị khóa (Chrome, Outlook...) vẫn được backup.\n\nTiếp tục?"):
            return

        log_w = self.log_bak
        self.log(log_w, "📸 Bắt đầu VSS Backup …")

        def task():
            backup_root.mkdir(parents=True, exist_ok=True)
            ok = self._vss_backup(src_drive, backup_root, log_w, items)
            if ok:
                self._write_source_info(backup_root, items)
                self._build_manifest(backup_root, log_w)
                self.log(log_w, "✅ VSS Backup hoàn tất!")
                log_event(f"VSS backup OK: {backup_root}", "INFO")
                session_record("backup", "VSS Backup hoàn tất",
                               "success", str(backup_root))
            else:
                self.log(log_w,
                    "⚠ VSS Backup thất bại — thử nút BẮT ĐẦU BACKUP thông thường.")
                log_event("VSS backup FAILED", "WARNING")

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _start_backup(self, backup_root: Path, sel: list) -> None:
        """
        Worker thread — thực hiện toàn bộ quy trình backup:

          Bước 1 | Export WiFi Profiles (PowerShell → XML)
          Bước 2 | Kill processes liên quan đến items được chọn
          Bước 3 | Copy data bằng Robocopy /R:3 /W:5, cập nhật ProgressBar
          Bước 4 | Tạo manifest.json chứa SHA-256 tất cả file
          Bước 5 | Ghi _backup_report.txt danh sách lỗi (nếu có)
          Bước 6 | Thông báo kết quả lên UI thread qua root.after

        Thread-safety:
          - _copy_lock bảo vệ mọi counter (ok/fail/skip) và fail_list
          - _done_lock cục bộ bảo vệ done_count trong closure
          - Mọi widget update đi qua root.after(0, lambda: ...)
        """
        log_w      = self.log_bak
        items_todo = [it for it in self.items_source if it.key in sel]
        total      = len(items_todo)

        # ── Khởi tạo trạng thái ─────────────────────────────────
        self._reset_copy_stats()
        self._set_prog(self.prog_bak_var, self.prog_bak_lbl, 0, max(total, 1))
        backup_root.mkdir(parents=True, exist_ok=True)
        self.log(log_w, f"📁 Backup → {backup_root}")
        self.log(log_w, f"   {total} mục: {', '.join(sel)}")

        # ── Bước 1: Export WiFi Profiles ────────────────────────
        self.log(log_w, "━" * 50)
        self.log(log_w, "📡 [1/4] Export WiFi Profiles …")
        self._export_wifi_profiles(backup_root, log_w)

        # ── Bước 2: Đóng processes ───────────────────────────────
        self.log(log_w, "━" * 50)
        self.log(log_w, "🛑 [2/4] Đóng processes …")
        self._kill_procs(self.items_source, sel, log_w)

        # ── Bước 3: Copy bằng Robocopy, progress realtime ────────
        self.log(log_w, "━" * 50)
        self.log(log_w, "🚀 [3/4] Copy data (Robocopy /R:3 /W:5) …")

        _done_lock = threading.Lock()
        done_count = [0]   # list để có thể mutate trong nested function

        def _on_done(_fut):
            """Callback sau mỗi Item hoàn thành — update progress an toàn."""
            with _done_lock:
                done_count[0] += 1
                snap = done_count[0]
            # Phải dùng root.after — không được gọi tk trực tiếp từ non-main thread
            self._set_prog(self.prog_bak_var, self.prog_bak_lbl, snap, total)

        # Số Items chạy song song: giới hạn vì Robocopy đã /MT:8 nội bộ
        _ITEM_WORKERS = max(1, min(self.MAX_WORKERS, total))

        with ThreadPoolExecutor(max_workers=_ITEM_WORKERS) as ex:
            futures = {
                ex.submit(self._copy_item_robo, it, backup_root, log_w): it
                for it in items_todo
            }
            for fut in as_completed(futures):
                _on_done(fut)
                try:
                    fut.result()
                except Exception as e:
                    it = futures[fut]
                    self.log(log_w, f"❌ Exception [{it.key}]: {e}")

        with self._copy_lock:
            ok   = self._copy_ok
            fail = self._copy_fail
            sk   = self._copy_skipped

        self.log(log_w, "━" * 50)
        self.log(log_w, f"🏁 Copy xong: ✅ OK={ok}  ❌ FAIL={fail}  ⏭ SKIP={sk}")

        self._write_source_info(backup_root, items_todo)

        # ── Bước 4: Manifest SHA-256 ─────────────────────────────
        self.log(log_w, "━" * 50)
        self.log(log_w, "🔏 [4/5] Tạo manifest.json …")
        self._build_manifest(backup_root, log_w)

        # ── Bước 5: CRC32 Spot-check Verify (v5.17) ─────────────
        self.log(log_w, "━" * 50)
        self.log(log_w, "🔍 [5/6] Verify CRC32 spot-check (5% sample) …")
        # Chỉ verify các item thư mục để tránh verify file đơn quá nhỏ
        src_dirs = [
            (it.src, it.key) for it in self.items_source
            if it.key in sel and Path(it.src).is_dir()
        ]
        v_ok = v_fail = 0
        for src_dir, key in src_dirs[:3]:   # tối đa 3 thư mục lớn để không chậm
            dst_dir = backup_root / key
            if dst_dir.exists():
                ok_c, fail_c = self._verify_backup_sample(
                    Path(src_dir), dst_dir, log_w, sample_pct=0.05)
                v_ok   += ok_c
                v_fail += fail_c

        # ── Bước 6: Ghi báo cáo chi tiết ────────────────────────
        self.log(log_w, "━" * 50)
        rpt_header = (
            f"Backup thực hiện lúc : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"  Các mục được chọn  : {', '.join(sel)}\n"
            f"  Thư mục lưu        : {backup_root}\n"
            f"  Verify CRC32       : {v_ok} OK / {v_fail} FAIL"
        )
        rpt = self._write_backup_report(
            backup_root, "_backup_report.txt", rpt_header)
        if rpt:
            self.log(log_w, f"📄 Báo cáo chi tiết → {rpt.name}")
            self.log(log_w, f"   ✅ OK={ok}  ❌ FAIL={fail}  ⏭ SKIP={sk}")

        # ── Reset thanh tiến trình ───────────────────────────────
        self._set_prog(self.prog_bak_var, self.prog_bak_lbl, 0, 1, "")

        try:
            size_str = fmt_size(get_dir_size(backup_root, use_cache=False))
        except Exception:
            size_str = "N/A"

        # [SESSION v5.17] Ghi sự kiện bàn giao
        session_record(
            "backup",
            f"Backup dữ liệu: {', '.join(sel)}",
            "success" if fail == 0 else "warning",
            f"OK={ok} FAIL={fail} SKIP={sk} | {size_str}"
        )

        self.root.after(0, lambda: messagebox.showinfo(
            "Sao lưu hoàn tất ✅",
            f"✅ Backup xong!\n\n"
            f"  OK={ok}  |  FAIL={fail}  |  SKIP={sk}\n"
            f"  Kích thước: {size_str}\n\n"
            f"📁 {backup_root}"))

    # ═══════════════════════════════════════════════════════════════
    # RESTORE MODULE  (v2 — Robocopy + Mapping + Fonts + Reg + ACL)
    # ═══════════════════════════════════════════════════════════════

    # ── Robocopy restore wrapper ─────────────────────────────────

    def _robocopy_restore(self, src: Path, dst: Path, log_w: tk.Text) -> bool:
        """
        Khôi phục một thư mục bằng Robocopy.

        Flags giải thích:
          /E        — bao gồm tất cả subdirectories, kể cả rỗng
          /COPY:DAT — data, attributes, timestamps; ACL kế thừa từ thư mục đích
                      (ACL/owner của máy cũ chứa SID lạ → user mới mất quyền)
          /XO       — bỏ qua file đích MỚI HƠN backup (không mất chỉnh sửa mới)
          /DCOPY:DAT— copy Data, Attributes, Timestamps của THƯ MỤC
                      (không chỉ file) → giữ ngày tháng folder gốc
          /MT:16    — 16 luồng I/O song song (tối ưu cho restore nhanh)
          /R:1      — chỉ retry 1 lần (restore thường ít bị lock hơn backup)
          /W:2      — chờ 2 giây giữa retry
          /IT       — bao gồm Tweaked files (file đã thay đổi attributes)
          /XJ       — loại trừ Junction Points, Symlinks trỏ thư mục
                      → tránh vòng lặp vô hạn trên Windows 10/11
                      (ví dụ: AppData/Local/Application Data là junction)
          /NFL /NDL /NP — không in danh sách file/dir/tiến trình % → log gọn

        Exit codes Robocopy: 0–7 = thành công, ≥ 8 = lỗi thật sự.
        """
        dst.mkdir(parents=True, exist_ok=True)
        cmd = [
            "robocopy",
            str(src), str(dst),
            "/E",
            "/COPY:DAT",    # không copy ACL — file kế thừa quyền thư mục đích
            "/DCOPY:DAT",   # giữ timestamp thư mục
            "/XO",          # không ghi đè file trên máy đích mới hơn bản backup
            "/MT:16",
            "/R:1", "/W:2",
            "/IT",
            "/XJ",          # [NEW] loại trừ junction points
            "/NFL", "/NDL", "/NP",
            "/UNICODE",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
            )
            for raw_line in proc.stdout:            # type: ignore[union-attr]
                line = raw_line.rstrip()
                if not line:
                    continue
                low = line.lower()
                if any(tok in low for tok in
                       ("error", "denied", "retry", "lỗi",
                        "new file", "newer", "extra", "mismatched",
                        "junction")):
                    self.log(log_w, f"  robo> {line}")

            proc.wait(timeout=7200)
            rc = proc.returncode
            ok = rc is not None and rc < 8
            self.log(log_w,
                     f"  {'✅' if ok else '❌'} Robocopy rc={rc} ({src.name})")
            return ok

        except FileNotFoundError:
            self.log(log_w, "⚠ robocopy.exe không tìm thấy → fallback shutil")
            try:
                shutil.copytree(src, dst, dirs_exist_ok=True,
                                copy_function=self._safe_copy,
                                ignore_dangling_symlinks=True)
                return True
            except Exception as fe:
                self.log(log_w, f"❌ Fallback shutil lỗi: {fe}")
                return False
        except subprocess.TimeoutExpired:
            self.log(log_w, f"❌ Robocopy timeout: {src}")
            return False
        except Exception as e:
            self.log(log_w, f"❌ Robocopy exception: {e}")
            return False

    # ── User mapping ─────────────────────────────────────────────

    def _rst_detect_backup_user(self, backup_root: Path) -> str | None:
        """
        Phát hiện tên user gốc từ backup.
        Thử theo thứ tự:
          1. Đọc field 'source_user' trong manifest.json (nếu có)
          2. Đọc tên thư mục nếu backup_root nằm trong C:\\Users\\<name>\\...
          3. Đọc key 'backup_user' từ _backup_report.txt
        Trả về None nếu không xác định được.
        """
        # Cách 0: _source.json (ghi từ v5.17.8)
        try:
            info = json.loads((backup_root / "_source.json").read_text(encoding="utf-8"))
            if info.get("source_user"):
                return str(info["source_user"])
        except (OSError, ValueError):
            pass

        # Cách 1: manifest.json
        manifest_path = backup_root / "manifest.json"
        if manifest_path.exists():
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                src_user = data.get("source_user")
                if src_user:
                    return str(src_user)
                # Suy luận từ backup_root path trong manifest
                root_str = data.get("backup_root", "")
                for part in Path(root_str).parts:
                    if part and part not in IGNORE_USERS and part.lower() != "users":
                        # Kiểm tra xem part có phải là tên user hợp lệ không
                        users_dir = sys_drive() / "Users"
                        if (users_dir / part).exists() or root_str:
                            # Xác nhận bằng cách kiểm tra parent path
                            if "Users" in Path(root_str).parts:
                                idx = Path(root_str).parts.index("Users")
                                if idx + 1 < len(Path(root_str).parts):
                                    return Path(root_str).parts[idx + 1]
            except Exception:
                pass

        # Cách 2: tên thư mục backup_root
        # Nếu backup_root = "D:\Backup\Staff_20260101", thử extract "Staff"
        name = backup_root.name
        # Strip date/timestamp suffix (e.g. "Admin_20260101_1200" → "Admin")
        clean = re.sub(r'[_\-]\d{6,}.*$', '', name).strip()
        if clean.lower() in ("backup", "vss_backup"):   # tên mặc định, không phải user
            return None
        if clean and clean not in IGNORE_USERS:
            return clean

        return None

    def _rst_map_user_dialog(self, backup_user: str,
                              current_user: str) -> bool:
        """
        Hiển thị dialog xác nhận mapping trên UI thread (blocking qua Event).
        Trả về True nếu user chấp nhận mapping.
        """
        result: list[bool] = [False]
        evt = threading.Event()

        def _ask():
            result[0] = messagebox.askyesno(
                "🔄 Tự động ánh xạ User",
                f"Phát hiện backup từ user:  『{backup_user}』\n"
                f"User hiện tại:             『{current_user}』\n\n"
                f"Tự động khôi phục vào:\n"
                f"  {sys_drive()}Users\\{current_user}\\...\n\n"
                f"Tiếp tục với ánh xạ này?",
            )
            evt.set()

        self.root.after(0, _ask)
        evt.wait(timeout=120)   # chờ tối đa 2 phút
        return result[0]

    def _rst_remap_items(self, items: list, backup_user: str,
                          target_user: str, log_w: tk.Text) -> list:
        """
        Tạo bản sao danh sách items với đường dẫn .src đã được remapped:
          C:\\Users\\{backup_user}\\... → C:\\Users\\{target_user}\\...
        Items không có backup_user trong path được giữ nguyên.
        """
        remapped = []
        for it in items:
            src_str = str(it.src)
            old_prefix = str(sys_drive() / "Users" / backup_user)
            new_prefix = str(sys_drive() / "Users" / target_user)
            if old_prefix.lower() in src_str.lower():
                i0 = src_str.lower().index(old_prefix.lower())
                new_src = Path(src_str[:i0] + new_prefix + src_str[i0 + len(old_prefix):])
                # Tạo Item mới với src đã remap
                new_it = Item(it.key, new_src, it.procs, it.kind)
                self.log(log_w,
                         f"  🔄 Remap {it.key}: …\\{backup_user}\\ → …\\{target_user}\\")
                remapped.append(new_it)
            else:
                remapped.append(it)
        return remapped

    # ── Fonts handler ─────────────────────────────────────────────

    def _rst_handle_fonts(self, backup_root: Path, log_w: tk.Text) -> int:
        """
        Cài font từ backup_root/Fonts/ vào Windows theo 3 lớp:

          Lớp 1 — Copy file vào C:\\Windows\\Fonts\\
          Lớp 2 — Đăng ký registry HKLM\\...\\Fonts (Windows nhận khi boot)
          Lớp 3 — PowerShell gọi GDI32::AddFontResource + SendMessage
                   WM_FONTCHANGE (0x1D) broadcast → font active NGAY LẬP TỨC
                   mà không cần đăng xuất hay khởi động lại.

        Lớp 3 hoạt động bằng cách load font vào GDI subsystem runtime,
        tương đương cài font thủ công qua File Explorer trên Windows 10/11.

        Trả về số font đã cài thành công (copy được).
        """
        fonts_src = backup_root / "Fonts"
        if not fonts_src.exists():
            self.log(log_w, "  ℹ Không có thư mục Fonts/ trong backup")
            return 0

        win_fonts = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts"
        self.log(log_w, f"🔤 Cài Fonts từ {fonts_src.name}/ …")

        # Windows Font subsystem extensions
        FONT_EXTS = {".ttf", ".otf", ".ttc", ".fon", ".fnt"}

        font_files = [
            f for f in fonts_src.iterdir()
            if f.is_file() and f.suffix.lower() in FONT_EXTS
        ]
        if not font_files:
            self.log(log_w, "  ℹ Không tìm thấy font .ttf/.otf/.ttc trong Fonts/")
            return 0

        # ── Lớp 1: Copy file vào Windows\Fonts ──────────────────
        installed_files: list[Path] = []   # chỉ những file copy được
        skipped = 0

        for ff in font_files:
            dst = win_fonts / ff.name
            try:
                if not dst.exists():
                    safe_copy2(ff, dst)
                    installed_files.append(dst)
                    self.log(log_w, f"  📄 Copy: {ff.name}")
                else:
                    skipped += 1
            except PermissionError:
                self.log(log_w, f"  ⚠ Cần Admin để copy: {ff.name}")
            except Exception as e:
                self.log(log_w, f"  ❌ Copy lỗi {ff.name}: {e}")

        self.log(log_w,
                 f"  📦 Copy xong: {len(installed_files)} mới  |  "
                 f"{skipped} đã có  |  {len(font_files)} tổng")

        if not installed_files:
            self.log(log_w, "  ℹ Không có font mới nào được copy")
            return 0

        # ── Lớp 2 + 3: PowerShell registry + GDI live activation ─
        ps = _get_ps()
        if not ps:
            self.log(log_w, "  ⚠ Không có PowerShell — bỏ qua registry & live activation")
            return len(installed_files)

        reg_key = (r"HKLM:\SOFTWARE\Microsoft\Windows NT"
                   r"\CurrentVersion\Fonts")

        # Xây dựng PS script:
        #   - Mỗi font: Set-ItemProperty (registry, cần Admin) nếu có quyền
        #   - [System.Runtime.InteropServices.Marshal]::PInvoke-style call
        #     qua Add-Type để gọi GDI32.AddFontResource
        #   - Sau đó SendMessage HWND_BROADCAST WM_FONTCHANGE (0x1D)
        #     để tất cả ứng dụng nhận font mới ngay lập tức

        # Danh sách path đã escape cho PS
        font_path_list = ", ".join(
            f'"{str(p)}"' for p in installed_files
        )

        ps_script = rf"""
# ── GDI P/Invoke declarations ──────────────────────────────────
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class FontHelper {{
    [DllImport("gdi32.dll", CharSet=CharSet.Auto)]
    public static extern int AddFontResource(string lpFileName);

    [DllImport("user32.dll", CharSet=CharSet.Auto)]
    public static extern IntPtr SendMessage(
        IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

    public const uint WM_FONTCHANGE  = 0x001D;
    public const int  HWND_BROADCAST = 0xFFFF;
}}
"@ -EA SilentlyContinue

# ── Cài từng font ──────────────────────────────────────────────
$fontPaths = @({font_path_list})
$regKey    = "{reg_key}"
$addedGDI  = 0
$addedReg  = 0
$errors    = 0

foreach ($fp in $fontPaths) {{
    $fname = [System.IO.Path]::GetFileName($fp)
    try {{
        # Lớp 3: GDI AddFontResource — active ngay
        $result = [FontHelper]::AddFontResource($fp)
        if ($result -gt 0) {{
            $addedGDI++
        }} else {{
            Write-Warning "AddFontResource returned 0 for $fname"
        }}
    }} catch {{
        $errors++
        Write-Warning "GDI error $fname : $_"
    }}

    # Lớp 2: Registry — persistent sau reboot
    try {{
        $displayName = [System.IO.Path]::GetFileNameWithoutExtension($fp)
        $ext = [System.IO.Path]::GetExtension($fp).ToLower()
        # Convention Windows: "Font Name (TrueType)" hay "(OpenType)"
        $typeTag = if ($ext -eq ".otf") {{ " (OpenType)" }} else {{ " (TrueType)" }}
        Set-ItemProperty -Path $regKey `
            -Name ($displayName + $typeTag) `
            -Value $fp `
            -ErrorAction SilentlyContinue
        $addedReg++
    }} catch {{
        # Không phải Admin — registry HKLM bị deny, bỏ qua
    }}
}}

# ── Broadcast WM_FONTCHANGE tới tất cả cửa sổ đang mở ─────────
try {{
    [void][FontHelper]::SendMessage(
        [IntPtr]{hex(0xFFFF)},
        [FontHelper]::WM_FONTCHANGE,
        [IntPtr]::Zero,
        [IntPtr]::Zero
    )
    Write-Host "BROADCAST_OK"
}} catch {{
    Write-Warning "SendMessage failed: $_"
}}

Write-Host "GDI_ADDED=$addedGDI"
Write-Host "REG_ADDED=$addedReg"
Write-Host "ERRORS=$errors"
""".strip()

        try:
            result = subprocess.run(
                [ps, "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass",
                 "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                creationflags=CREATE_NO_WINDOW,
            )
            output = (result.stdout or "") + (result.stderr or "")
            gdi_added = reg_added = 0
            broadcast_ok = False
            for line in output.splitlines():
                line = line.strip()
                if not line:
                    continue
                if line.startswith("GDI_ADDED="):
                    gdi_added = int(line.split("=", 1)[1])
                elif line.startswith("REG_ADDED="):
                    reg_added = int(line.split("=", 1)[1])
                elif line == "BROADCAST_OK":
                    broadcast_ok = True
                elif line.lower().startswith("warning"):
                    self.log(log_w, f"  ⚠ {line}")

            self.log(
                log_w,
                f"  ✅ GDI active={gdi_added}  "
                f"Registry={reg_added}  "
                f"Broadcast={'✅' if broadcast_ok else '⚠ skip'}"
            )
            if broadcast_ok:
                self.log(log_w,
                         "  🎉 Font có hiệu lực ngay — không cần reboot!")
            else:
                self.log(log_w,
                         "  ℹ Font sẽ có hiệu lực sau khi đăng xuất/vào lại")

        except subprocess.TimeoutExpired:
            self.log(log_w, "  ⚠ PS font activation timeout — registry đã ghi")
        except Exception as e:
            self.log(log_w, f"  ⚠ PS font activation lỗi: {e}")

        total = len(installed_files)
        self.log(log_w, f"🔤 Fonts hoàn tất: {total} font cài mới")
        return total

    # ── Registry import ───────────────────────────────────────────

    def _rst_import_reg_files(self, backup_root: Path,
                               log_w: tk.Text) -> tuple[int, int]:
        """
        Tìm tất cả file .reg trong backup_root (recursive) và thực hiện
        'reg import' cho từng file.

        Trả về (ok_count, fail_count).

        Lưu ý bảo mật: chỉ import .reg nằm trong backup_root — không
        cho phép path traversal. Hỏi xác nhận trước khi import.
        """
        # Chỉ file .reg ở gốc backup hoặc trong Registry/ — KHÔNG lấy .reg nằm
        # trong dữ liệu người dùng (Desktop/Documents/Downloads…): đó là file
        # cá nhân, import tự động có thể phá hệ thống.
        reg_files = sorted(backup_root.glob("*.reg")) + \
            sorted((backup_root / "Registry").rglob("*.reg"))
        if not reg_files:
            return 0, 0

        self.log(log_w, f"🗝 Phát hiện {len(reg_files)} file .reg …")

        # Xác nhận từ user (blocking qua Event)
        confirmed: list[bool] = [False]
        evt = threading.Event()

        def _confirm():
            names = "\n".join(f"  • {f.relative_to(backup_root)}"
                              for f in reg_files[:10])
            if len(reg_files) > 10:
                names += f"\n  … và {len(reg_files) - 10} file khác"
            confirmed[0] = messagebox.askyesno(
                "Import Registry (.reg)",
                f"Tìm thấy {len(reg_files)} file .reg trong backup:\n\n"
                f"{names}\n\n"
                "Thực hiện 'reg import' cho tất cả?\n"
                "⚠ Chỉ chọn Có nếu bạn tin tưởng nguồn backup này!",
            )
            evt.set()

        self.root.after(0, _confirm)
        evt.wait(timeout=120)

        if not confirmed[0]:
            self.log(log_w, "  ℹ Bỏ qua import .reg theo yêu cầu")
            return 0, 0

        ok = fail = 0
        for rf in reg_files:
            # Bảo vệ: đảm bảo file nằm trong backup_root
            try:
                rf.resolve().relative_to(backup_root.resolve())
            except ValueError:
                self.log(log_w, f"  ⛔ Path traversal bị chặn: {rf}")
                fail += 1
                continue

            self.log(log_w, f"  🗝 reg import: {rf.relative_to(backup_root)}")
            try:
                result = subprocess.run(
                    ["reg", "import", str(rf)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                    creationflags=CREATE_NO_WINDOW,
                )
                if result.returncode == 0:
                    ok += 1
                    self.log(log_w, f"    ✅ OK: {rf.name}")
                else:
                    fail += 1
                    err = (result.stderr or result.stdout or "").strip()
                    self.log(log_w, f"    ❌ FAIL rc={result.returncode}: {err[:120]}")
            except subprocess.TimeoutExpired:
                fail += 1
                self.log(log_w, f"    ⚠ Timeout: {rf.name}")
            except Exception as e:
                fail += 1
                self.log(log_w, f"    ❌ Exception: {e}")

        self.log(log_w, f"🗝 Registry import: ✅ {ok} OK  ❌ {fail} FAIL")
        return ok, fail

    # ── Permissions fixer ────────────────────────────────────────

    def _rst_fix_permissions(self, target_path: Path,
                              log_w: tk.Text) -> bool:
        """
        Đưa quyền của thư mục vừa khôi phục về kế thừa từ thư mục cha
        (profile của user đích), dùng icacls:

          icacls <path> /reset /T /C /Q

        Không cấp quyền cho tài khoản đang chạy tool (thường là tài khoản KTV).
        Flags:
          /reset    — thay ACL tường minh bằng ACL kế thừa
          /T        — áp dụng đệ quy toàn bộ cây
          /C        — tiếp tục dù gặp lỗi (không dừng giữa chừng)
          /Q        — quiet mode

        Không raise exception — chỉ log và trả về bool.
        """
        self.log(log_w, f"🔐 Reset quyền về kế thừa: {target_path.name} …")
        try:
            result = subprocess.run(
                [
                    "icacls", str(target_path),
                    "/reset", "/T", "/C", "/Q",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                creationflags=CREATE_NO_WINDOW,
            )
            rc = result.returncode
            out = (result.stdout or "").strip()

            # icacls in ra "Successfully processed N files; Failed processing M files"
            for line in out.splitlines()[-5:]:   # chỉ lấy dòng summary
                if line.strip():
                    self.log(log_w, f"  icacls> {line}")

            if rc == 0:
                self.log(log_w, "  ✅ Permissions OK")
                return True
            else:
                self.log(log_w, f"  ⚠ icacls rc={rc} (một số file có thể bị bỏ qua)")
                return False

        except FileNotFoundError:
            self.log(log_w, "  ⚠ icacls.exe không tìm thấy — bỏ qua")
            return False
        except subprocess.TimeoutExpired:
            self.log(log_w, "  ⚠ icacls timeout — bỏ qua")
            return False
        except Exception as e:
            self.log(log_w, f"  ❌ icacls exception: {e}")
            return False

    # ── Safety check — disk space ─────────────────────────────────

    @staticmethod
    def _rst_get_free_space(drive: str) -> int:
        """Trả về số byte còn trống trên ổ đĩa. 0 nếu lỗi."""
        try:
            total, used, free = shutil.disk_usage(drive)
            return free
        except Exception:
            return 0

    def _rst_safety_check(self, backup_root: Path,
                           log_w: tk.Text) -> bool:
        """
        Kiểm tra dung lượng ổ đĩa đích (C:) trước khi restore.

        Logic:
          1. Tính tổng dung lượng backup_root (bytes) — bỏ qua manifest/report
          2. Lấy free space của ổ C: (hoặc ổ chứa items_target)
          3. Yêu cầu: free >= backup_size × 1.05 (buffer 5%)
          4. Nếu không đủ: hiển thị cảnh báo blocking qua root.after+Event
             → người dùng chọn "Tiếp tục" hoặc "Huỷ"

        Trả về True nếu đủ dung lượng hoặc người dùng chọn bỏ qua cảnh báo.
        """
        self.log(log_w, "💾 Kiểm tra dung lượng ổ đĩa …")

        # Xác định ổ đích
        target_drive = str(sys_drive())
        if self.items_target:
            try:
                tgt = Path(self.items_target[0].src)
                target_drive = tgt.anchor or target_drive
            except Exception:
                pass

        # Tính kích thước backup
        try:
            backup_size = get_dir_size(backup_root)
        except Exception:
            self.log(log_w, "  ⚠ Không tính được kích thước backup — bỏ qua check")
            return True

        free_space   = self._rst_get_free_space(target_drive)
        required     = int(backup_size * 1.05)   # buffer 5%
        enough       = free_space >= required

        # Log thống kê
        self.log(log_w,
                 f"  📦 Backup   : {fmt_size(backup_size)}")
        self.log(log_w,
                 f"  💽 Cần      : {fmt_size(required)}  (backup + 5% buffer)")
        self.log(log_w,
                 f"  💾 Còn trống: {fmt_size(free_space)}  trên {target_drive}")

        if enough:
            self.log(log_w, "  ✅ Dung lượng đủ — OK")
            return True

        # Thiếu dung lượng → cảnh báo + hỏi tiếp tục
        shortage = required - free_space
        self.log(log_w,
                 f"  ⚠ THIẾU {fmt_size(shortage)} — cần dọn ổ đĩa!")

        proceed: list[bool] = [False]
        evt = threading.Event()

        def _warn():
            proceed[0] = messagebox.askyesno(
                "⚠ Cảnh báo: Không đủ dung lượng",
                f"Ổ {target_drive} không đủ dung lượng!\n\n"
                f"  📦 Dữ liệu backup : {fmt_size(backup_size)}\n"
                f"  💽 Cần tối thiểu  : {fmt_size(required)}\n"
                f"  💾 Còn trống      : {fmt_size(free_space)}\n"
                f"  ❗ Thiếu          : {fmt_size(shortage)}\n\n"
                "Gợi ý: Chạy Disk Cleanup hoặc xóa bớt file trên C:\\\n\n"
                "⚠ Vẫn muốn tiếp tục (có thể gây lỗi giữa chừng)?",
                icon="warning",
            )
            evt.set()

        self.root.after(0, _warn)
        evt.wait(timeout=120)

        if proceed[0]:
            self.log(log_w, "  ⚠ Người dùng chọn tiếp tục dù thiếu dung lượng")
        else:
            self.log(log_w, "  🛑 Huỷ restore — dọn ổ đĩa rồi thử lại")
        return proceed[0]

    def _rst_check_disk_ui(self):
        """Button handler — cập nhật label disk space trong UI (non-blocking)."""
        src_dir = self.restore_path_var.get().strip()
        if not src_dir or not Path(src_dir).exists():
            self._rst_disk_lbl_var.set("⚠ Chưa chọn thư mục backup")
            return

        self._rst_disk_lbl_var.set("⏳ Đang tính …")

        def _calc():
            backup_root = Path(src_dir)
            try:
                bk_size  = get_dir_size(backup_root)
                free     = self._rst_get_free_space(str(sys_drive()))
                required = int(bk_size * 1.05)
                ok       = free >= required
                icon     = "✅" if ok else "⚠"
                text     = (
                    f"{icon} Backup: {fmt_size(bk_size)}  |  "
                    f"Cần: {fmt_size(required)}  |  "
                    f"Còn trống: {fmt_size(free)}"
                )
            except Exception as e:
                text = f"❌ Lỗi tính dung lượng: {e}"
            self.root.after(0, lambda: self._rst_disk_lbl_var.set(text))

        threading.Thread(target=_calc, daemon=True).start()

    # ── Driver restore ─────────────────────────────────────────────

    def _rst_restore_drivers(self, backup_root: Path,
                              log_w: tk.Text) -> tuple[int, int]:
        """
        Cài lại driver từ thư mục backup bằng DISM.

        Tìm kiếm thư mục Driver/Drivers trong backup_root, sau đó chạy:
          dism /online /add-driver /driver:<dir> /recurse /forceunsigned

        Nếu DISM không có (WinPE nhẹ), fallback sang pnputil:
          pnputil /add-driver <dir>\\*.inf /subdirs /install

        Trả về (drivers_ok, drivers_fail).

        Lưu ý: Cần Admin. Nếu không phải Admin, log cảnh báo và bỏ qua.
        """
        if not is_admin():
            self.log(log_w, "  ⚠ Cài driver cần quyền Admin — bỏ qua")
            return 0, 0

        # Tìm thư mục chứa driver trong backup
        driver_candidates = [
            backup_root / "Drivers",
            backup_root / "Driver",
            backup_root / "drivers",
        ]
        drv_dir: Path | None = next(
            (p for p in driver_candidates if p.is_dir()), None)

        if drv_dir is None:
            # Kiểm tra xem có .inf nào trong backup không
            inf_files = list(backup_root.rglob("*.inf"))
            if not inf_files:
                self.log(log_w,
                         "  ℹ Không tìm thấy thư mục Drivers/ hoặc .inf trong backup")
                return 0, 0
            # Dùng thẳng backup_root nếu có .inf
            drv_dir = backup_root
            self.log(log_w,
                     f"  ℹ Dùng backup_root ({len(inf_files)} .inf files)")
        else:
            inf_count = len(list(drv_dir.rglob("*.inf")))
            self.log(log_w,
                     f"  📁 Thư mục driver: {drv_dir.name}/ ({inf_count} .inf)")

        if not list(drv_dir.rglob("*.inf")):
            self.log(log_w, "  ℹ Không có file .inf — bỏ qua cài driver")
            return 0, 0

        self.log(log_w, f"🖥 Cài driver từ {drv_dir.name}/ …")

        # ── Thử DISM trước ──────────────────────────────────────
        dism_ok = False
        dism_added = dism_fail = 0

        dism_cmd = [
            "dism",
            "/online",
            "/add-driver",
            f"/driver:{drv_dir}",
            "/recurse",
            "/forceunsigned",
        ]
        try:
            self.log(log_w, "  🔧 DISM /add-driver /recurse …")
            proc = subprocess.Popen(
                dism_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
            )
            for raw_line in proc.stdout:          # type: ignore[union-attr]
                line = raw_line.rstrip()
                if not line:
                    continue
                low = line.lower()
                if any(tok in low for tok in
                       ("installing", "installed", "error", "warning",
                        "failed", "success", "driver", "added")):
                    self.log(log_w, f"  dism> {line}")
                    if "successfully installed" in low:
                        dism_added += 1
                    elif "error" in low or "failed" in low:
                        dism_fail += 1

            proc.wait(timeout=600)
            rc = proc.returncode
            dism_ok = rc == 0
            self.log(log_w,
                     f"  {'✅' if dism_ok else '⚠'} DISM rc={rc}  "
                     f"Installed≈{dism_added}  Fail≈{dism_fail}")

        except FileNotFoundError:
            self.log(log_w, "  ⚠ dism.exe không tìm thấy → fallback pnputil")
        except subprocess.TimeoutExpired:
            self.log(log_w, "  ⚠ DISM timeout (600s)")

        # ── Fallback: pnputil (nhanh hơn, ít quyền hơn) ─────────
        if not dism_ok:
            self.log(log_w, "  🔧 pnputil /add-driver /subdirs /install …")
            pnp_cmd = [
                "pnputil",
                "/add-driver",
                str(drv_dir / "*.inf"),
                "/subdirs",
                "/install",
            ]
            try:
                result = subprocess.run(
                    pnp_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300,
                    creationflags=CREATE_NO_WINDOW,
                )
                out = (result.stdout or "") + (result.stderr or "")
                pnp_added = out.lower().count("successfully installed")
                pnp_fail  = out.lower().count("failed")
                for line in out.splitlines():
                    if line.strip() and any(
                            tok in line.lower() for tok in
                            ("installed", "failed", "total", "error")):
                        self.log(log_w, f"  pnp> {line}")
                self.log(log_w,
                         f"  {'✅' if result.returncode == 0 else '⚠'} "
                         f"pnputil rc={result.returncode}  "
                         f"OK≈{pnp_added}  Fail≈{pnp_fail}")
                dism_added += pnp_added
                dism_fail  += pnp_fail
            except FileNotFoundError:
                self.log(log_w, "  ❌ pnputil.exe cũng không tìm thấy")
            except subprocess.TimeoutExpired:
                self.log(log_w, "  ⚠ pnputil timeout (300s)")
            except Exception as e:
                self.log(log_w, f"  ❌ pnputil exception: {e}")

        self.log(log_w,
                 f"🖥 Driver restore xong: ≈{dism_added} OK  ≈{dism_fail} FAIL")
        return dism_added, dism_fail

    # ── Restore report ────────────────────────────────────────────

    def _rst_build_report(self, restore_root: Path, log_w: tk.Text,
                           items_done: list[tuple[str, bool, int, str]],
                           reg_ok: int, reg_fail: int,
                           fonts_installed: int,
                           drv_ok: int, drv_fail: int,
                           elapsed: float) -> Path | None:
        """
        Tạo _restore_report.txt với:
          - Thống kê tổng dung lượng đã khôi phục
          - Danh sách từng Item: trạng thái, kích thước, path đích
          - Danh sách file lỗi chi tiết
          - Thông tin registry, fonts, driver

        items_done: list of (key, success, size_bytes, dst_path)
        """
        now_str      = datetime.now().isoformat(timespec="seconds")
        username     = os.environ.get("USERNAME", "N/A")
        computername = os.environ.get("COMPUTERNAME", "N/A")

        ok_items    = [(k, s, d) for k, ok, s, d in items_done if ok]
        fail_items  = [(k, s, d) for k, ok, s, d in items_done if not ok]
        total_bytes = sum(s for _, ok, s, _ in items_done if ok)

        lines: list[str] = [
            "=" * 64,
            f"  KHANHNQ TOOL {APP_VERSION} — RESTORE REPORT",
            "=" * 64,
            f"  Thời gian   : {now_str}",
            f"  Máy tính    : {computername}",
            f"  User        : {username}",
            f"  Nguồn backup: {restore_root}",
            f"  Thời lượng  : {elapsed:.1f} giây",
            "",
            "── KẾT QUẢ ──────────────────────────────────────────────",
            f"  ✅ Thành công  : {len(ok_items)} mục  ({fmt_size(total_bytes)})",
            f"  ❌ Thất bại    : {len(fail_items)} mục",
            f"  🗝 Registry    : {reg_ok} OK / {reg_fail} FAIL",
            f"  🔤 Fonts       : {fonts_installed} font mới",
            f"  🖥 Driver      : ~{drv_ok} cài OK / ~{drv_fail} FAIL",
            "",
        ]

        if ok_items:
            lines.append("── MỤC ĐÃ KHÔI PHỤC ─────────────────────────────────────")
            for key, sz, dst in ok_items:
                lines.append(f"  ✅ {key:<20} {fmt_size(sz):<12} → {dst}")
            lines.append("")

        if fail_items:
            lines.append("── MỤC BỊ LỖI ───────────────────────────────────────────")
            for key, sz, dst in fail_items:
                lines.append(f"  ❌ {key:<20} → {dst}")
            lines.append("")

        with self._copy_lock:
            fail_list = list(self._copy_fail_list)

        if fail_list:
            lines.append("── FILE LỖI CHI TIẾT ────────────────────────────────────")
            for src_f, dst_f, err in fail_list[:200]:
                lines.append(f"  SRC : {src_f}")
                lines.append(f"  DST : {dst_f}")
                lines.append(f"  ERR : {err}")
                lines.append("  " + "-" * 58)
            if len(fail_list) > 200:
                lines.append(f"  … (còn {len(fail_list) - 200} lỗi khác)")
            lines.append("")

        lines += ["=" * 64, "  END OF REPORT", "=" * 64]

        try:
            out = restore_root / "_restore_report.txt"
            out.write_text("\n".join(lines), encoding="utf-8")
            self.log(log_w, f"📄 Report: {out.name}")
            return out
        except Exception as e:
            self.log(log_w, f"⚠ Không ghi được report: {e}")
            return None

    # ── Single item restore ───────────────────────────────────────

    def _rst_restore_one(self, it: "Item", backup_root: Path,
                          target_home: Path,
                          log_w: tk.Text) -> tuple[bool, int]:
        """
        Khôi phục một Item từ backup_root → target_home.
        Dùng Robocopy cho dir, _safe_copy cho file đơn.
        Trả về (success, bytes_restored).
        """
        pack = backup_root / it.key
        if not pack.exists():
            self.log(log_w, f"  ℹ Không có backup: {it.key}")
            with self._copy_lock:
                self._copy_skipped += 1
            return False, 0

        # Tính target path: sử dụng target_home đã được remap
        # it.src là path tuyệt đối trên máy đích
        target = Path(it.src) if not isinstance(it.src, Path) else it.src
        ok = False
        try:
            if it.kind == "file" or (not pack.is_dir()):
                # File đơn hoặc backup là file
                cands = list(pack.glob("*")) if pack.is_dir() else [pack]
                if not cands:
                    self.log(log_w, f"  ⚠ Backup rỗng: {it.key}")
                    with self._copy_lock:
                        self._copy_skipped += 1
                    return False, 0
                target.parent.mkdir(parents=True, exist_ok=True)
                self._safe_copy(cands[0], target)
                ok = True
            else:
                # Thư mục → Robocopy
                self.log(log_w, f"  📦 Robocopy restore: {it.key} …")
                target.mkdir(parents=True, exist_ok=True)
                ok = self._robocopy_restore(pack, target, log_w)

            with self._copy_lock:
                if ok:
                    self._copy_ok += 1
                else:
                    self._copy_fail += 1
                    if len(self._copy_fail_list) < 5000:
                        self._copy_fail_list.append(
                            (str(pack), str(target), "robocopy_rc>=8"))

            size = get_dir_size(target) if ok and target.exists() else 0
            if ok:
                self.log(log_w,
                         f"  ✅ {it.key}  ({fmt_size(size)})")
            return ok, size

        except Exception as e:
            with self._copy_lock:
                self._copy_fail += 1
                if len(self._copy_fail_list) < 5000:
                    self._copy_fail_list.append(
                        (str(pack), str(target), repr(e)))
            self.log(log_w, f"  ❌ Lỗi {it.key}: {e}")
            return False, 0

    # ── UI entry point ────────────────────────────────────────────

    def _run_restore(self):
        # Điểm khôi phục được tạo trong worker (_start_restore) để không treo UI.
        if not self.items_target:
            messagebox.showwarning("Lỗi", "Chưa chọn Target UserHome!"); return
        src_dir = self.restore_path_var.get().strip()
        if not src_dir or not Path(src_dir).exists():
            messagebox.showwarning(
                "Lỗi",
                "Chưa chọn hoặc thư mục backup không tồn tại!"); return
        if not messagebox.askyesno(
                "Xác nhận Khôi phục",
                f"Khôi phục dữ liệu từ:\n{src_dir}\n\n"
                "Dữ liệu hiện tại sẽ bị ghi đè.\nTiếp tục?"):
            return

        backup_root = Path(src_dir)
        threading.Thread(
            target=self._start_restore,
            args=(backup_root,),
            daemon=True,
        ).start()

    # ── Main restore worker ───────────────────────────────────────

