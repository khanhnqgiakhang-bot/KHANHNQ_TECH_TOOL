from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, copy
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



class RestoreMixin:
    """Mixin — methods được inject vào TechTool thông qua đa kế thừa."""

    def _build_restore_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        self._build_target_selector(f)

        # ── Chọn thư mục backup ──────────────────────────────────
        sec = self._section(f, "📦 Chọn thư mục backup")
        r = self._row(sec, pady=8)
        self._label(r, "Thư mục backup:")
        self._entry(r, self.restore_path_var)
        self._btn(r, "📁 Duyệt", lambda: self._browse(self.restore_path_var))

        # ── Disk space info (cập nhật khi browse) ────────────────
        r_disk = self._row(sec, pady=(0, 4))
        self._rst_disk_lbl_var = tk.StringVar(value="")
        tk.Label(r_disk, textvariable=self._rst_disk_lbl_var,
                 bg=C["panel"], fg=C["text_dim"], font=self._fd,
                 anchor=tk.W).pack(side=tk.LEFT, padx=self._px(4))
        self._btn(r_disk, "🔍 Kiểm tra dung lượng",
                  self._rst_check_disk_ui, side=tk.LEFT)

        # ── Tùy chọn restore ─────────────────────────────────────
        sec_opt = self._section(f, "⚙ Tùy chọn")
        r_opt = self._row(sec_opt, pady=6)
        tk.Checkbutton(
            r_opt,
            text="🖥 Khôi phục Driver (dism /add-driver)",
            variable=self._rst_restore_drivers_var,
            bg=C["panel"], fg=C["text"],
            selectcolor=C["card"],
            activebackground=C["panel"],
            font=self._fn,
        ).pack(side=tk.LEFT, padx=self._px(4))

        self._progress(f, self.prog_rst_var, self.prog_rst_lbl, color="green")
        self.log_rst = self._log_widget(f, color="#86efac", height=10)
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_rst))
        self._btn(bot, "🔄 BẮT ĐẦU KHÔI PHỤC", self._run_restore, accent=True, side=tk.RIGHT)


    def _run_restore(self):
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

    def _start_restore(self, backup_root: Path) -> None:
        """
        Worker thread — toàn bộ pipeline khôi phục:

          [0]   Safety check    — kiểm tra dung lượng ổ đích trước khi bắt đầu
          [1/7] User mapping    — phát hiện & remap nếu user khác nhau
          [2/7] Kill processes  — đóng Chrome/Edge/... trước khi ghi đè
          [3/7] Robocopy restore— /E /COPYALL /DCOPY:DAT /MT:16 /R:1 /W:2 /IT /XJ
          [4/7] Fonts           — copy → GDI AddFontResource → SendMessage FONTCHANGE
          [5/7] Registry import — reg import mọi .reg trong backup
          [6/7] Fix permissions — icacls /grant %USERNAME%:(OI)(CI)F /T
          [7/7] Driver restore  — dism /add-driver /recurse (nếu checkbox được chọn)

          Báo cáo: _restore_report.txt + messagebox tổng kết

        Thread-safety:
          - _copy_lock bảo vệ toàn bộ counter và fail_list
          - Dialog/messagebox gọi qua root.after + threading.Event
          - ProgressBar cập nhật qua _set_prog (root.after bên trong)
        """
        log_w   = self.log_rst
        t_start = time.time()

        self._reset_copy_stats()
        self.log(log_w, "═" * 52)
        self.log(log_w, "🔄 BẮT ĐẦU KHÔI PHỤC")
        self.log(log_w, f"   Nguồn: {backup_root}")
        self.log(log_w, "═" * 52)

        if is_admin():
            self.log(log_w, "🛡 Tạo điểm khôi phục hệ thống …")
            ok_rp = _create_restore_point("KhanhTool: Restore Data")
            self.log(log_w, "  ✅ Đã tạo" if ok_rp else
                     "  ⚠ Không tạo được (System Restore tắt hoặc giới hạn 1 điểm/24h)")

        # ── [0] Safety check — dung lượng ─────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "💾 [0] Kiểm tra dung lượng ổ đích …")
        if not self._rst_safety_check(backup_root, log_w):
            self.log(log_w, "🛑 Restore bị huỷ do thiếu dung lượng.")
            return

        # ── [1/7] User Mapping ─────────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "👤 [1/7] Kiểm tra User Mapping …")

        # User đích = profile đã chọn ở ô Target (không phải tài khoản đang chạy tool)
        try:
            current_user = Path(self.items_target[0].src).parent.name
        except Exception:
            current_user = os.environ.get("USERNAME", "")
        backup_user  = self._rst_detect_backup_user(backup_root)
        items_to_use = list(self.items_target)

        if backup_user and current_user and \
                backup_user.lower() != current_user.lower():
            self.log(log_w,
                     f"  ⚠ Mismatch: backup='{backup_user}' ↔ current='{current_user}'")
            accepted = self._rst_map_user_dialog(backup_user, current_user)
            if accepted:
                items_to_use = self._rst_remap_items(
                    items_to_use, backup_user, current_user, log_w)
                self.log(log_w, f"  ✅ Remap: {backup_user} → {current_user}")
            else:
                self.log(log_w, "  ℹ Giữ nguyên paths gốc")
        else:
            self.log(log_w, f"  ✅ User match: '{current_user}'")

        # Fonts không copy đè vào Windows\Fonts ở đây: bước [4/7] chỉ cài font
        # còn thiếu và đăng ký registry (copy trước thì font bị coi là "đã có").
        avail = [it for it in items_to_use
                 if it.key != "Fonts" and (backup_root / it.key).exists()]
        total = len(avail)
        if not avail:
            self.log(log_w, "⚠ Không tìm thấy dữ liệu backup hợp lệ!")
            self.root.after(0, lambda: messagebox.showwarning(
                "Không có dữ liệu",
                f"Không tìm thấy mục nào để khôi phục trong:\n{backup_root}"))
            return

        self.log(log_w, f"  📋 {total} mục sẵn sàng khôi phục")
        self._set_prog(self.prog_rst_var, self.prog_rst_lbl, 0, max(total, 1))

        # ── [2/7] Kill Processes ───────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "🛑 [2/7] Đóng processes …")
        self._kill_procs(items_to_use, [it.key for it in avail], log_w)

        # ── [3/7] Robocopy Restore ─────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w,
                 "🚀 [3/7] Khôi phục dữ liệu "
                 "(Robocopy /DCOPY:DAT /MT:16 /XJ) …")

        _done_lock = threading.Lock()
        done_count = [0]
        items_done: list[tuple[str, bool, int, str]] = []
        items_lock = threading.Lock()

        def _restore_and_track(it: "Item") -> tuple[str, bool, int, str]:
            ok, sz = self._rst_restore_one(it, backup_root, Path(it.src), log_w)
            return (it.key, ok, sz, str(it.src))

        def _on_done(_fut):
            with _done_lock:
                done_count[0] += 1
                snap = done_count[0]
            self._set_prog(self.prog_rst_var, self.prog_rst_lbl, snap, total)

        _ITEM_WORKERS = max(1, min(self.MAX_WORKERS, total))

        with ThreadPoolExecutor(max_workers=_ITEM_WORKERS) as ex:
            futures = {ex.submit(_restore_and_track, it): it for it in avail}
            for fut in as_completed(futures):
                _on_done(fut)
                try:
                    row = fut.result()
                    with items_lock:
                        items_done.append(row)
                except Exception as e:
                    it = futures[fut]
                    self.log(log_w, f"❌ Exception [{it.key}]: {e}")
                    with items_lock:
                        items_done.append((it.key, False, 0, str(it.src)))

        with self._copy_lock:
            ok_cnt   = self._copy_ok
            fail_cnt = self._copy_fail
            skip_cnt = self._copy_skipped

        total_restored = sum(s for _, ok, s, _ in items_done if ok)
        self.log(log_w, "━" * 52)
        self.log(log_w,
                 f"🏁 Copy xong: ✅ {ok_cnt}  ❌ {fail_cnt}  ⏭ {skip_cnt}"
                 f"  —  {fmt_size(total_restored)}")

        # ── [4/7] Fonts ────────────────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "🔤 [4/7] Cài Fonts (GDI live activation) …")
        fonts_installed = self._rst_handle_fonts(backup_root, log_w)

        # ── [5/7] Registry Import ──────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "🗝 [5/7] Import Registry (.reg) …")
        reg_ok, reg_fail = self._rst_import_reg_files(backup_root, log_w)

        # ── [6/7] Fix Permissions ──────────────────────────────
        self.log(log_w, "━" * 52)
        self.log(log_w, "🔐 [6/7] Fix Permissions (icacls) …")
        restored_dirs = [Path(dst) for _k, ok_i, _s, dst in items_done
                         if ok_i and Path(dst).is_dir()]
        for d in restored_dirs:
            self._rst_fix_permissions(d, log_w)
        if not restored_dirs:
            self.log(log_w, "  ℹ Bỏ qua icacls")

        # ── [7/7] Driver Restore (nếu checkbox được chọn) ──────
        drv_ok = drv_fail = 0
        do_drv = getattr(self, "_rst_restore_drivers_var",
                         tk.BooleanVar(value=False)).get()
        self.log(log_w, "━" * 52)
        if do_drv:
            self.log(log_w, "🖥 [7/7] Khôi phục Driver (DISM) …")
            drv_ok, drv_fail = self._rst_restore_drivers(backup_root, log_w)
        else:
            self.log(log_w,
                     "🖥 [7/7] Driver: bỏ qua (checkbox không được chọn)")

        # ── Báo cáo ────────────────────────────────────────────
        elapsed = time.time() - t_start
        self._rst_build_report(
            backup_root, log_w,
            items_done, reg_ok, reg_fail,
            fonts_installed, drv_ok, drv_fail,
            elapsed)

        # ── Reset ProgressBar ──────────────────────────────────
        self._set_prog(self.prog_rst_var, self.prog_rst_lbl, 0, 1, "")

        # ── Thông báo UI ───────────────────────────────────────
        self.log(log_w, "═" * 52)
        self.log(log_w,
                 f"✅ HOÀN TẤT  {fmt_size(total_restored)}  ({elapsed:.1f}s)")

        ok_f   = ok_cnt
        fail_f = fail_cnt

        self.root.after(0, lambda: messagebox.showinfo(
            "Khôi phục hoàn tất ✅",
            f"✅ Khôi phục xong!\n\n"
            f"  Thành công : {ok_f} mục  ({fmt_size(total_restored)})\n"
            f"  Thất bại   : {fail_f} mục\n"
            f"  Fonts cài  : {fonts_installed}\n"
            f"  Registry   : {reg_ok} OK / {reg_fail} FAIL\n"
            f"  Driver     : ~{drv_ok} OK / ~{drv_fail} FAIL\n"
            f"  Thời gian  : {elapsed:.1f} giây\n\n"
            f"📄 Xem _restore_report.txt để biết chi tiết."))

    # ─────────────────── OPTIMIZE ────────────────────────────────

