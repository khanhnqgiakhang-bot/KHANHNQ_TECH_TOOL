from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, winreg, subprocess, urllib.request, ctypes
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



class ConfigMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_config_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        px = self._px

        from khanh_tool.ui.widgets_lib.list_detail import ListDetail
        self._cfg_feasibility_lbl = tk.StringVar(value="Chưa quét — nhấn [Quét khả thi] để kiểm tra")
        ld = ListDetail(self, f, "Cấu hình",
                        "Thiết lập Windows sau khi cài, bảo mật, giao diện và tài khoản",
                        log_color="#fbbf24",
                        header_extra=lambda h: self._btn(h, "🔍 Quét khả thi",
                                                         self._cfg_run_feasibility,
                                                         accent=True, side=tk.RIGHT))
        tk.Label(ld.header.winfo_children()[0], textvariable=self._cfg_feasibility_lbl,
                 bg=C["panel"], fg=C["warning"], font=self._fd,
                 wraplength=px(640), justify=tk.LEFT).pack(anchor="w")
        # Một log chung — handler cũ vẫn dùng log_cfg / log_cfg_right
        self.log_cfg = self.log_cfg_right = ld.log
        for _t in ('⚡ Sau cài Win', '🛡 Bảo mật & Riêng tư', '🚀 Hiệu năng & Giao diện', '👤 Tài khoản'):
            ld.tab(_t)

        # ── Nhóm 1: Bảo mật & Tường lửa ─────────────────────────
        grp_sec = ld.item('Bảo mật', 'Tường lửa, UAC, SmartScreen', 'Chọn Bật/Tắt cho từng mục rồi Áp dụng. Đọc trạng thái để xem cấu hình hiện tại. UAC cần khởi động lại.', tab='🛡 Bảo mật & Riêng tư')
        SEC_OPTS = [
            ("Tường lửa (mọi profile):",            self._fw_firewall_var),
            ("UAC (cần restart):",                   self._fw_uac_var),
            ("SmartScreen:",                         self._fw_smartscr_var),
            ("Toast Notifications:",                 self._fw_toast_var),
            ("Security Center Alerts:",              self._fw_secalert_var),
        ]
        for lbl, var in SEC_OPTS:
            rr = self._row(grp_sec, pady=px(2))
            tk.Label(rr, text=lbl, bg=C["panel"], fg=C["text"],
                     font=self._fn, width=30, anchor=tk.W).pack(side=tk.LEFT)
            for val in ("Bật", "Tắt"):
                col_rb = C["success"] if val == "Bật" else C["danger"]
                tk.Radiobutton(rr, text=val, variable=var, value=val,
                               bg=C["panel"], fg=col_rb,
                               selectcolor=C["card"],
                               activebackground=C["panel"],
                               font=self._fn).pack(side=tk.LEFT, padx=px(4))
        r_sec_btn = self._row(grp_sec, pady=(px(4), px(6)))
        b_sec_apply = self._btn(r_sec_btn, "⚡ Áp dụng bảo mật",
                                self._cfg_apply_security, accent=True)
        b_sec_read  = self._btn(r_sec_btn, "📋 Đọc trạng thái",
                                self._cfg_read_security)

        # ── Nhóm 2: Privacy ──────────────────────────────────────
        grp_priv = ld.item('Riêng tư', 'Quyền riêng tư', 'Tắt thu thập dữ liệu, quảng cáo và gợi ý của Windows.', tab='🛡 Bảo mật & Riêng tư')
        PRIV_CHECKS = [
            ("📡 Tắt Telemetry / Diagnostic data", self._cfg_telemetry_var),
            ("🆔 Tắt Advertising ID (ADID)",        self._cfg_adid_var),
            ("📜 Tắt Activity History",              self._cfg_acthistory_var),
            ("💡 Tắt Tips & Suggestions",           self._cfg_tips_var),
            ("📩 Tắt Feedback requests",             self._cfg_feedback_var),
            ("🔌 Dừng dịch vụ DiagTrack",           self._cfg_diagtrack_var),
            ("🔍 Tắt Bing trong Start Search",      self._cfg_localsearch_var),
            ("🤖 Tắt Cortana",                      self._cfg_cortana_var),
        ]
        self._cfg_priv_checks = PRIV_CHECKS
        priv_grid = tk.Frame(grp_priv, bg=C["panel"])
        priv_grid.pack(fill=tk.X, padx=px(6), pady=px(4))
        for i, (lbl, var) in enumerate(PRIV_CHECKS):
            tk.Checkbutton(priv_grid, text=lbl, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn, anchor=tk.W
                           ).grid(row=i // 2, column=i % 2,
                                  sticky=tk.W, padx=px(8), pady=px(2))
        r_priv_btn = self._row(grp_priv, pady=(px(2), px(6)))
        self._btn(r_priv_btn, "✅ Chọn tất", lambda: [v.set(True) for _, v in PRIV_CHECKS])
        self._btn(r_priv_btn, "❌ Bỏ chọn", lambda: [v.set(False) for _, v in PRIV_CHECKS])
        b_priv_apply = self._btn(r_priv_btn, "🔒 Áp dụng Privacy",
                                 self._cfg_apply_privacy, accent=True, side=tk.RIGHT)

        # ── Nhóm 3: Windows Update ───────────────────────────────
        grp_wu = ld.item('Cập nhật', 'Windows Update', 'Chế độ cập nhật, chia sẻ update P2P và tự cài driver qua Windows Update.', tab='🛡 Bảo mật & Riêng tư')
        r_wu1 = self._row(grp_wu, pady=px(4))
        tk.Label(r_wu1, text="Chế độ Update:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        ttk.Combobox(r_wu1, textvariable=self._cfg_wu_auto_var,
                     values=["Tự động", "Chỉ thông báo", "Tắt hoàn toàn"],
                     state="readonly", width=18).pack(side=tk.LEFT, padx=px(6))
        WU_CHECKS = [
            ("📡 Tắt chia sẻ Update qua P2P (LAN+Internet)", self._cfg_wu_p2p_var),
            ("🚗 Tắt tự động cài Driver qua WU",              self._cfg_wu_driver_var),
        ]
        wu_grid = tk.Frame(grp_wu, bg=C["panel"])
        wu_grid.pack(fill=tk.X, padx=px(6), pady=(0, px(2)))
        for i, (lbl, var) in enumerate(WU_CHECKS):
            tk.Checkbutton(wu_grid, text=lbl, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn, anchor=tk.W
                           ).grid(row=i, column=0, sticky=tk.W, padx=px(8), pady=px(1))
        r_wu_btn = self._row(grp_wu, pady=(px(2), px(6)))
        b_wu_apply = self._btn(r_wu_btn, "🔄 Áp dụng WU",
                               self._cfg_apply_wu, accent=True, side=tk.RIGHT)
        b_wu_read  = self._btn(r_wu_btn, "📋 Trạng thái WU",
                               self._cfg_read_wu)

        # ── Nhóm 4: Đổi tên / Workgroup ─────────────────────────
        grp_id = ld.item('Máy', 'Danh tính máy', 'Tên máy, workgroup và thông tin chủ sở hữu.', tab='👤 Tài khoản')
        r4a = self._row(grp_id, pady=px(4))
        tk.Label(r4a, text="User hiện tại:", bg=C["panel"],
                 fg=C["text_dim"], font=self._fn).pack(side=tk.LEFT)
        tk.Entry(r4a, textvariable=self._cfg_cur_user_var,
                 bg="#2a2f4a", fg="#ffffff",
                 insertbackground="#ffffff", width=14, font=self._fn,
                 relief="flat", highlightthickness=1,
                 highlightbackground=C["border"],
                 highlightcolor=C["accent"]).pack(side=tk.LEFT, padx=px(4))
        tk.Label(r4a, text="Tên mới:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(8), 0))
        self._entry(r4a, self._cfg_new_user_var, width=14)
        self._btn(r4a, "👤 Đổi User", self._cfg_rename_user, accent=True)
        r4b = self._row(grp_id, pady=(0, px(4)))
        tk.Label(r4b, text="Tên PC mới:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        self._entry(r4b, self._cfg_new_pc_var, width=14)
        self._btn(r4b, "💻 Đổi PC", self._cfg_rename_pc, accent=True)
        tk.Label(r4b, text="Workgroup:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(8), 0))
        self._entry(r4b, self._cfg_wg_var, width=10)
        self._btn(r4b, "🏢 Đặt WG", self._cfg_set_workgroup)
        # -- Khoa mat khau mo tool ------------------------------------------------
        grp_app_pw = ld.item('Tool', 'Khoá mật khẩu mở tool', 'Đặt mật khẩu để mở KHANHNQ Tool trên máy này.', tab='👤 Tài khoản')
        r_apw = self._row(grp_app_pw, pady=px(4))
        tk.Label(r_apw, text="Mật khẩu:", bg=C["panel"], fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        self._app_pw_var = tk.StringVar()
        self._app_pw_entry = tk.Entry(r_apw, textvariable=self._app_pw_var, show="•", bg="#2a2f4a", fg="#ffffff",
                                      insertbackground="#ffffff", font=self._fn, relief="flat", width=16,
                                      highlightthickness=1, highlightbackground=C["border"], highlightcolor=C["accent"])
        self._app_pw_entry.pack(side=tk.LEFT, padx=px(4))
        self._app_pw_show = tk.BooleanVar(value=False)
        tk.Checkbutton(r_apw, text="Hiện", variable=self._app_pw_show,
                       command=lambda: self._app_pw_entry.config(show="" if self._app_pw_show.get() else "•"),
                       bg=C["panel"], fg=C["text"], selectcolor=C["accent"], activebackground=C["panel"],
                       cursor="hand2", font=self._fn).pack(side=tk.LEFT)
        self._app_pw_status = tk.StringVar(value="")
        tk.Label(r_apw, textvariable=self._app_pw_status, bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT, padx=px(6))
        r_apw2 = self._row(grp_app_pw, pady=(0, px(6)))
        self._btn(r_apw2, "✅ Đặt khóa", self._cfg_set_app_password, accent=True, side=tk.RIGHT)
        self._btn(r_apw2, "🗑 Xóa khóa", self._cfg_remove_app_password, danger=True, side=tk.RIGHT)
        tk.Label(r_apw2, text="Khóa khi mở tool (lưu hash trong config).", bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT)



        # ── Nhóm 5: Mật khẩu ─────────────────────────────────────
        grp_pw = ld.item('Tài khoản Windows', 'Mật khẩu Local User', 'Đặt hoặc xoá mật khẩu tài khoản Windows cục bộ.', tab='👤 Tài khoản')
        r5a = self._row(grp_pw, pady=px(4))
        tk.Label(r5a, text="User:", bg=C["panel"], fg=C["text"],
                 font=self._fn).pack(side=tk.LEFT)
        self._entry(r5a, self._cfg_pw_user_var, width=14)
        tk.Label(r5a, text="Mật khẩu mới:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(8), 0))
        pw_e = tk.Entry(r5a, textvariable=self._cfg_pw_new_var, show="●",
                        bg="#2a2f4a", fg="#ffffff",
                        insertbackground="#ffffff", font=self._fn,
                        relief="flat", width=16,
                        highlightthickness=1,
                        highlightbackground=C["border"],
                        highlightcolor=C["accent"])
        pw_e.pack(side=tk.LEFT, padx=px(4))
        self._pw_entry = pw_e
        r5b = self._row(grp_pw, pady=(0, px(6)))
        tk.Checkbutton(r5b, text="Hiện mật khẩu",
                       variable=self._cfg_pw_show_var,
                       command=lambda: self._pw_entry.config(
                           show="" if self._cfg_pw_show_var.get() else "●"),
                       bg=C["panel"], fg=C["text"],
                       selectcolor=C["accent"],
                       activebackground=C["panel"],
                       cursor="hand2", font=self._fn).pack(side=tk.LEFT)
        tk.Label(r5b, textvariable=self._cfg_pw_status,
                 bg=C["panel"], fg=C["text_dim"],
                 font=self._fd).pack(side=tk.LEFT, padx=px(6))
        self._btn(r5b, "✅ Đặt mật khẩu", self._cfg_set_password,
                  accent=True, side=tk.RIGHT)
        self._btn(r5b, "🗑 Xóa mật khẩu", self._cfg_remove_password,
                  danger=True, side=tk.RIGHT)


        # ── Nhóm 6: Thiết lập nhanh sau cài Windows ──────────────
        grp_quick = ld.item('Sau khi cài Windows', 'Thiết lập nhanh', 'Các chỉnh sửa hay làm ngay sau khi cài Win: múi giờ VN, định dạng ngày, Explorer, bàn phím…', tab='⚡ Sau cài Win')
        QUICK_CHECKS = [
            ("🕐 GMT+7 + định dạng dd/MM/yyyy",      self._cfg_tz_var),
            ("🕒 Đồng hồ 24h",                        self._cfg_24h_var),
            ("📁 Explorer mở This PC mặc định",       self._cfg_explorer_var),
            ("🔢 Dấu thập phân  ,  (Việt Nam)",       self._cfg_comma_var),
            ("📋 Classic context menu (Win 11)",       self._cfg_ctxmenu_var),
            ("🖼 Bật Windows Photo Viewer",            self._cfg_photoview_var),
            ("☀ Tắt tự động điều chỉnh độ sáng",     self._cfg_nobrightness_var),
            ("⌨ Xóa bàn phím khác (giữ US)",         self._cfg_kbd_var),
        ]
        self._cfg_quick_checks = QUICK_CHECKS
        q_grid = tk.Frame(grp_quick, bg=C["panel"])
        q_grid.pack(fill=tk.X, padx=px(6), pady=px(4))
        for i, (lbl, var) in enumerate(QUICK_CHECKS):
            tk.Checkbutton(q_grid, text=lbl, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn, anchor=tk.W
                           ).grid(row=i // 2, column=i % 2,
                                  sticky=tk.W, padx=px(8), pady=px(2))
        r_q_btn = self._row(grp_quick, pady=(px(2), px(6)))
        self._btn(r_q_btn, "✅ Chọn tất", lambda: [v.set(True) for _, v in QUICK_CHECKS])
        self._btn(r_q_btn, "❌ Bỏ chọn", lambda: [v.set(False) for _, v in QUICK_CHECKS])
        b_quick_apply = self._btn(r_q_btn, "🚀 Áp dụng thiết lập nhanh",
                                  self._cfg_apply_quick, accent=True, side=tk.RIGHT)

        # ── Nhóm 7: Hiệu năng hệ thống ───────────────────────────
        grp_perf = ld.item('Hiệu năng', 'Hiệu năng hệ thống', 'Mục màu đỏ giảm bảo mật — chỉ bật khi hiểu rõ. Tối ưu sâu hơn ở tab Tối ưu.', tab='🚀 Hiệu năng & Giao diện')
        PERF_CHECKS = [
            ("🚀 Best Performance visuals (tắt hiệu ứng)", self._cfg_visual_var),
            ("🗂 Tắt NTFS Last Access Timestamp",           self._cfg_ntu_var),
            ("💤 Tắt Hibernate (giải phóng hiberfil.sys)", self._cfg_hibernate_var),
            ("🎮 Tắt Xbox Services (Gaming.exe...)",        self._cfg_svc_xbox_var),
            ("📠 Tắt dịch vụ Fax",                          self._cfg_svc_fax_var),
            ("🧠 Bật Prefetch / Superfetch",                self._cfg_prefetch_var),
            ("📄 Page File: tự động quản lý",               self._cfg_page_file_var),
            ("🔒 Tắt Meltdown/Spectre fix (⚠ bảo mật--)", self._cfg_melt_var),
        ]
        self._cfg_perf_checks = PERF_CHECKS
        pf_grid = tk.Frame(grp_perf, bg=C["panel"])
        pf_grid.pack(fill=tk.X, padx=px(6), pady=px(4))
        for i, (lbl, var) in enumerate(PERF_CHECKS):
            cb = tk.Checkbutton(pf_grid, text=lbl, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn, anchor=tk.W)
            cb.grid(row=i // 2, column=i % 2,
                    sticky=tk.W, padx=px(8), pady=px(2))
            # Cảnh báo màu đỏ cho tuỳ chọn nguy hiểm
            if "⚠" in lbl:
                cb.configure(fg="#f87171")
        r_pf_btn = self._row(grp_perf, pady=(px(2), px(6)))
        self._btn(r_pf_btn, "✅ Chọn tất an toàn",
                  lambda: [v.set(True) for lbl, v in PERF_CHECKS if "⚠" not in lbl])
        b_perf_apply = self._btn(r_pf_btn, "⚡ Áp dụng Hiệu năng",
                                 self._cfg_apply_perf, accent=True, side=tk.RIGHT)

        # ── Nhóm 8: Thời gian Ngủ / Màn hình ────────────────────
        grp_pwr = ld.item('Sau khi cài Windows', 'Ngủ & tắt màn hình', 'Thời gian tính bằng phút, 0 = không bao giờ. AC = cắm sạc, Pin = chạy pin.', tab='⚡ Sau cài Win')
        rsl = self._row(grp_pwr, pady=px(4))
        for lbl, var in [
            ("Ngủ AC:", self._slp_ac_var),
            ("Ngủ Pin:", self._slp_bat_var),
            ("Màn AC:", self._scr_ac_var),
            ("Màn Pin:", self._scr_bat_var),
        ]:
            tk.Label(rsl, text=lbl, bg=C["panel"],
                     fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(4), 0))
            tk.Entry(rsl, textvariable=var,
                     bg="#2a2f4a", fg="#ffffff",
                     insertbackground="#ffffff", width=4,
                     font=self._fn, relief="flat",
                     highlightthickness=1,
                     highlightbackground=C["border"],
                     highlightcolor=C["accent"]).pack(side=tk.LEFT, padx=(px(2), px(6)))
        rsl2 = self._row(grp_pwr, pady=(0, px(6)))
        tk.Checkbutton(rsl2, text="Áp dụng cả AC + Pin",
                       variable=self._slp_both_var,
                       bg=C["panel"], fg=C["text"],
                       selectcolor=C["accent"],
                       activebackground=C["panel"],
                       activeforeground="#ffffff",
                       cursor="hand2",
                       font=self._fn).pack(side=tk.LEFT)
        b_pwr_apply = self._btn(rsl2, "✅ Áp dụng nguồn",
                                self._cfg_apply_power,
                                accent=True, side=tk.RIGHT)

        # ── Nhóm 9: Giao diện & Hiển thị ─────────────────────────
        grp_disp = ld.item('Giao diện', 'Giao diện & hiển thị', 'Tỉ lệ DPI, theme sáng/tối và các tuỳ chọn taskbar, hiệu ứng.', tab='🚀 Hiệu năng & Giao diện')
        r_d1 = self._row(grp_disp, pady=px(4))
        tk.Label(r_d1, text="DPI Scale:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        ttk.Combobox(r_d1, textvariable=self._cfg_dpi_var,
                     values=["100", "125", "150", "175", "200"],
                     state="readonly", width=6).pack(side=tk.LEFT, padx=px(4))
        tk.Label(r_d1, text="%   Theme:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(8), 0))
        ttk.Combobox(r_d1, textvariable=self._cfg_dark_var,
                     values=["Sáng", "Tối"],
                     state="readonly", width=6).pack(side=tk.LEFT, padx=px(4))
        r_d2 = self._row(grp_disp, pady=(0, px(2)))
        DISP_CHECKS = [
            ("📌 Icon Taskbar nhỏ",          self._cfg_taskbar_var),
            ("🔲 Tắt Snap Assist",            self._cfg_snap_var),
            ("✨ Tắt Animations",             self._cfg_anim_var),
        ]
        for lbl, var in DISP_CHECKS:
            tk.Checkbutton(r_d2, text=lbl, variable=var,
                           bg=C["panel"], fg=C["text"],
                           selectcolor=C["accent"],
                           activebackground=C["panel"],
                           activeforeground="#ffffff",
                           cursor="hand2", font=self._fn).pack(side=tk.LEFT, padx=px(6))
        r_d3 = self._row(grp_disp, pady=(0, px(6)))
        b_disp_apply = self._btn(r_d3, "🖥 Áp dụng Giao diện",
                                 self._cfg_apply_display, accent=True, side=tk.RIGHT)
        b_disp_read  = self._btn(r_d3, "📋 Đọc DPI hiện tại",
                                 self._cfg_read_display)

        # ── Nhóm 10: Regional / Ngôn ngữ ─────────────────────────
        grp_reg = ld.item('Sau khi cài Windows', 'Vùng & ngôn ngữ', 'Định dạng số, ngày giờ và ngôn ngữ hiển thị.', tab='⚡ Sau cài Win')
        r_r1 = self._row(grp_reg, pady=px(4))
        tk.Label(r_r1, text="Locale:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        ttk.Combobox(r_r1, textvariable=self._cfg_region_var,
                     values=["vi-VN", "en-US", "en-GB", "ja-JP", "ko-KR", "zh-CN"],
                     state="readonly", width=8).pack(side=tk.LEFT, padx=px(4))
        tk.Label(r_r1, text="Ngày:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT, padx=(px(8), 0))
        ttk.Combobox(r_r1, textvariable=self._cfg_date_fmt_var,
                     values=["dd/MM/yyyy", "MM/dd/yyyy", "yyyy-MM-dd"],
                     state="readonly", width=12).pack(side=tk.LEFT, padx=px(4))
        r_r2 = self._row(grp_reg, pady=(0, px(4)))
        tk.Label(r_r2, text="List separator:", bg=C["panel"],
                 fg=C["text"], font=self._fn).pack(side=tk.LEFT)
        ttk.Combobox(r_r2, textvariable=self._cfg_list_sep_var,
                     values=[",", ";"],
                     state="readonly", width=4).pack(side=tk.LEFT, padx=px(4))
        tk.Label(r_r2, text="  (,) dùng cho Excel VLOOKUP; (;) dùng khi decimal là (,)",
                 bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT)
        r_r3 = self._row(grp_reg, pady=(0, px(6)))
        b_reg_apply = self._btn(r_r3, "🌏 Áp dụng Regional",
                                self._cfg_apply_regional, accent=True, side=tk.RIGHT)
        b_reg_read  = self._btn(r_r3, "📋 Đọc Regional",
                                self._cfg_read_regional)

        ld.finish()

        # ── Bottom bar ────────────────────────────────────────────
        self._btn(bot, "🗑 Xóa Log",
                  lambda: self._clear_log(self.log_cfg))
        self._btn(bot, "🚀 ÁP DỤNG TẤT CẢ",
                  self._cfg_apply_all, accent=True, side=tk.RIGHT)

    def _cfg_apply_security(self):
        def task():
            self.log(self.log_cfg, "🛡 Áp dụng bảo mật …")
            cmds = []
            uac    = self._fw_uac_var.get()     == "Bật"
            fw     = self._fw_firewall_var.get() == "Bật"
            ss     = self._fw_smartscr_var.get() == "Bật"
            toast  = self._fw_toast_var.get()    == "Bật"

            # UAC
            uac_val = "1" if uac else "0"
            cmds.append(f'reg add "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System" /v EnableLUA /t REG_DWORD /d {uac_val} /f')
            # Firewall
            fw_val = "on" if fw else "off"
            cmds.append(f"netsh advfirewall set allprofiles state {fw_val}")
            # SmartScreen
            ss_val = "1" if ss else "0"
            cmds.append(f'reg add "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer" /v SmartScreenEnabled /t REG_SZ /d {"On" if ss else "Off"} /f')
            # Toast notifications
            toast_val = "0" if toast else "1"
            cmds.append(f'reg add "HKCU\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\PushNotifications" /v ToastEnabled /t REG_DWORD /d {toast_val} /f')

            for cmd in cmds:
                code, out = run_cmd(cmd, timeout=30)
                self.log(self.log_cfg, f"  {'✅' if code == 0 else '❌'} {cmd[:60]}…")
            self.log(self.log_cfg, "✅ Bảo mật đã áp dụng. Một số mục cần restart.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_read_security(self):
        def task():
            self.log(self.log_cfg, "📋 Đọc trạng thái bảo mật …")
            ps = r"""
$uac    = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System').EnableLUA
$fw     = (netsh advfirewall show allprofiles state | Select-String 'State') -join "`n"
$ss     = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer').SmartScreenEnabled
$toast  = (Get-ItemProperty 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\PushNotifications' -EA SilentlyContinue).ToastEnabled
"UAC: $(if($uac -eq 1){'ON'}else{'OFF'})"
"Firewall: $fw"
"SmartScreen: $ss"
"Toast: $(if($toast -eq 0){'ON'}else{'OFF (hoặc chưa set)'})"
"""
            cmd_fb = (r'reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" /v EnableLUA & '
                      r'netsh advfirewall show allprofiles state')
            code, out = run_ps_or_cmd(ps, cmd_fb, timeout=30)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_cfg, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_apply_quick(self):
        def task():
            self.log(self.log_cfg, "⚡ Áp dụng thiết lập nhanh …")
            if self._cfg_tz_var.get():
                run_cmd('tzutil /s "SE Asia Standard Time"', timeout=15)
                run_cmd(r'reg add "HKCU\Control Panel\International" /v sShortDate /t REG_SZ /d "dd/MM/yyyy" /f', timeout=10)
                self.log(self.log_cfg, "  ✅ GMT+7 + dd/MM/yyyy")
            if self._cfg_24h_var.get():
                run_cmd(r'reg add "HKCU\Control Panel\International" /v sTimeFormat /t REG_SZ /d "HH:mm:ss" /f', timeout=10)
                self.log(self.log_cfg, "  ✅ 24h clock")
            if self._cfg_explorer_var.get():
                run_cmd(r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v LaunchTo /t REG_DWORD /d 1 /f', timeout=10)
                self.log(self.log_cfg, "  ✅ Explorer → This PC")
            if self._cfg_comma_var.get():
                run_cmd(r'reg add "HKCU\Control Panel\International" /v sDecimal /t REG_SZ /d "," /f', timeout=10)
                self.log(self.log_cfg, "  ✅ Decimal separator → ,")
            if self._cfg_ctxmenu_var.get():
                run_cmd(r'reg add "HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32" /f /ve', timeout=10)
                self.log(self.log_cfg, "  ✅ Classic context menu (Win11)")
            if self._cfg_photoview_var.get():
                ps = r"""
$ext='.jpg','.jpeg','.png','.bmp','.gif','.tiff','.tif'
foreach($e in $ext){
    reg add "HKCU\Software\Classes\$e" /ve /d "PhotoViewer.FileAssoc.Tiff" /f | Out-Null
}
"""
                run_ps(ps, timeout=30)
                self.log(self.log_cfg, "  ✅ Windows Photo Viewer bật")
            if self._cfg_nobrightness_var.get():
                run_cmd(r'reg add "HKCU\Control Panel\Desktop" /v DpiScalingVer /t REG_DWORD /d 4096 /f', timeout=10)
                self.log(self.log_cfg, "  ✅ Tắt auto brightness")
            if self._cfg_kbd_var.get():
                run_ps(r'Get-WinUserLanguageList | Where-Object {$_.LanguageTag -ne "en-US"} | ForEach-Object {$l = Get-WinUserLanguageList; $l.Remove($_); Set-WinUserLanguageList $l -Force}', timeout=30)
                self.log(self.log_cfg, "  ✅ Xóa bàn phím không phải US")
            self.log(self.log_cfg, "✅ Thiết lập nhanh xong!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_apply_power(self):
        """
        [MAINT] Validate int() trước khi tính toán — tránh ValueError crash thread.
        """
        def _parse_min(var: tk.StringVar, default: int) -> int:
            try:
                return max(0, int(var.get().strip() or default)) * 60
            except ValueError:
                return default * 60

        def task():
            slp_ac  = _parse_min(self._slp_ac_var,  0)
            slp_bat = _parse_min(self._slp_bat_var, 15)
            scr_ac  = _parse_min(self._scr_ac_var,  10)
            scr_bat = _parse_min(self._scr_bat_var,   5)
            both    = self._slp_both_var.get()

            cmds = [
                f"powercfg /change standby-timeout-ac {slp_ac // 60}",
                f"powercfg /change monitor-timeout-ac {scr_ac // 60}",
            ]
            if both:
                cmds += [
                    f"powercfg /change standby-timeout-dc {slp_bat // 60}",
                    f"powercfg /change monitor-timeout-dc {scr_bat // 60}",
                ]
            for cmd in cmds:
                code, _ = run_cmd(cmd, timeout=15)
                self.log(self.log_cfg, f"  {cmd.split()[2]} → {'✅' if code == 0 else '❌'}")
            self.log(self.log_cfg, "✅ Cài đặt nguồn xong!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_rename_user(self):
        """
        [SEC] Dùng run_ps với args list thay vì nối string trực tiếp.
        Phòng ngừa injection nếu tên user chứa ký tự đặc biệt.
        """
        old = self._cfg_cur_user_var.get().strip()
        new = self._cfg_new_user_var.get().strip()
        if not old or not new:
            messagebox.showwarning("Lỗi", "Điền đầy đủ tên cũ và tên mới!"); return
        # Tên user Windows: tối đa 20 ký tự, không chứa ký tự cấm / ký tự điều khiển
        bad = re.compile(r'["\\/\[\]:;|=,+*?<>@\x00-\x1f]')
        for label, val in (("cũ", old), ("mới", new)):
            if bad.search(val) or len(val) > 20 or val.strip(". ") == "":
                messagebox.showwarning("Lỗi", f"Tên user {label} chứa ký tự không hợp lệ!"); return
        if not messagebox.askyesno("Xác nhận",
                f"Đổi tên user:\n'{old}' → '{new}'\nTiếp tục?"): return

        def _q(s: str) -> str:
            # Chuỗi literal PowerShell nháy đơn: không mở rộng $, `, $(...)
            return "'" + s.replace("'", "''") + "'"

        def task():
            self.log(self.log_cfg, f"👤 Đổi tên user: {old} → {new}")
            # PS: Rename-LocalUser là cách an toàn nhất
            code, out = run_ps(f"Rename-LocalUser -Name {_q(old)} -NewName {_q(new)} -ErrorAction Stop", timeout=30)
            if code != 0:
                # Fallback: ADSI (Windows không có module LocalAccounts) - đổi tên đăng nhập thật
                code, out = run_ps(
                    f"$ErrorActionPreference='Stop'; $u=[adsi]('WinNT://./' + {_q(old)} + ',user'); "
                    f"$u.Rename({_q(new)}); $u.SetInfo()",
                    timeout=30)
            self.log(self.log_cfg, out or f"rc={code}")
            if code == 0:
                self.log(self.log_cfg, "✅ Đổi tên user xong! Đăng xuất để thấy tên mới.")
                self.root.after(0, lambda: self._cfg_cur_user_var.set(new))
            else:
                self.log(self.log_cfg, "❌ Lỗi. Cần Admin hoặc tên không tồn tại.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_rename_pc(self):
        new = self._cfg_new_pc_var.get().strip()
        if not new:
            messagebox.showwarning("Lỗi", "Nhập tên PC mới!"); return
        if not messagebox.askyesno("Xác nhận",
                f"Đổi tên PC → '{new}'\nCần khởi động lại máy.\nTiếp tục?"): return
        def task():
            self.log(self.log_cfg, f"💻 Đổi tên PC → {new} …")
            code, out = run_ps_or_cmd(
                f'Rename-Computer -NewName "{new}" -Force',
                f'netdom renamecomputer %COMPUTERNAME% /newname:"{new}" /force',
                timeout=30)
            self.log(self.log_cfg, out or f"rc={code}")
            if code == 0:
                self.log(self.log_cfg, "✅ Đổi tên PC xong! Khởi động lại để áp dụng.")
                self.root.after(0, lambda: messagebox.showinfo(
                    "Xong", f"✅ Đổi tên PC → '{new}'\nKhởi động lại máy để có hiệu lực!"))
            else:
                self.log(self.log_cfg, "❌ Lỗi. Cần Admin.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_set_workgroup(self):
        wg = self._cfg_wg_var.get().strip().upper()
        if not wg:
            messagebox.showwarning("Lỗi", "Nhập tên Workgroup!"); return
        def task():
            self.log(self.log_cfg, f"🏢 Đặt Workgroup → {wg} …")
            code, out = run_ps_or_cmd(
                f'Add-Computer -WorkgroupName "{wg}" -Force',
                f'netdom join %COMPUTERNAME% /workgroup:"{wg}"',
                timeout=30)
            self.log(self.log_cfg, out or f"rc={code}")
            self.log(self.log_cfg, "✅ Xong!" if code == 0 else "❌ Lỗi. Cần Admin.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()


    def _cfg_set_app_password(self):
        pw = (self._app_pw_var.get() or "")
        if not pw:
            messagebox.showwarning("Mật khẩu", "Nhập mật khẩu cần đặt."); return
        if len(pw) < 4:
            messagebox.showwarning("Mật khẩu", "Mật khẩu nên có ít nhất 4 ký tự."); return
        import hashlib
        from khanh_tool.core.config import config
        config.set("app_password_hash", hashlib.sha256(pw.encode("utf-8")).hexdigest())
        ok = config.save()
        if hasattr(self, "_app_pw_status"):
            self._app_pw_status.set("✅ Đã đặt khóa" if ok else "❌ Lỗi lưu")
        self._app_pw_var.set("")
        if hasattr(self, "log_cfg"):
            self.log(self.log_cfg, "Đã đặt mật khẩu mở tool." if ok else "Lỗi lưu mật khẩu mở tool.")

    def _cfg_remove_app_password(self):
        if not messagebox.askyesno("Xóa khóa", "Xóa mật khẩu mở tool?"): return
        from khanh_tool.core.config import config
        config.set("app_password_hash", "")
        ok = config.save()
        if hasattr(self, "_app_pw_status"):
            self._app_pw_status.set("✅ Đã xóa khóa" if ok else "❌ Lỗi lưu")
        self._app_pw_var.set("")
        if hasattr(self, "log_cfg"):
            self.log(self.log_cfg, "Đã xóa mật khẩu mở tool." if ok else "Lỗi xóa mật khẩu mở tool.")

    def _cfg_set_password(self):
        """
        [SEC] Dùng subprocess list args để tránh shell injection từ password.
        net.exe truyền password qua args list — không bao giờ nối thẳng vào string.
        """
        user = self._cfg_pw_user_var.get().strip()
        pw   = self._cfg_pw_new_var.get()
        if not user:
            messagebox.showwarning("Lỗi", "Nhập tên user!"); return
        if not messagebox.askyesno("Xác nhận",
            f"Đặt mật khẩu mới cho user '{user}'?\n"
            f"{'(Mật khẩu trống = không có mật khẩu)' if not pw else ''}"):
            return

        def task():
            self.log(self.log_cfg, f"🔐 Đặt mật khẩu cho '{user}' …")
            try:
                # [SEC] Truyền args list: không có shell injection
                result = subprocess.run(
                    ["net", "user", user, pw],
                    capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                    timeout=30,
                    creationflags=CREATE_NO_WINDOW,
                )
                out = (result.stdout + result.stderr).strip()
                code = result.returncode
            except Exception as e:
                out, code = str(e), 1

            self.log(self.log_cfg, out or f"rc={code}")
            if code == 0:
                self.log(self.log_cfg, "✅ Đặt mật khẩu xong!")
                self.root.after(0, lambda: self._cfg_pw_status.set("✅ Đã đặt!"))
            else:
                self.log(self.log_cfg, "❌ Lỗi. Cần Admin hoặc user không tồn tại.")
                self.root.after(0, lambda: self._cfg_pw_status.set("❌ Lỗi!"))
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_remove_password(self):
        user = self._cfg_pw_user_var.get().strip()
        if not user:
            messagebox.showwarning("Lỗi", "Nhập tên user!"); return
        if not messagebox.askyesno("Xác nhận", f"Xóa mật khẩu của '{user}'?"): return
        self._cfg_pw_new_var.set("")
        self._cfg_set_password()

    def _cfg_apply_all(self):
        if not messagebox.askyesno("Áp dụng TẤT CẢ",
            "Sẽ áp dụng:\n"
            "• Bảo mật / Tường lửa\n"
            "• Privacy\n"
            "• Thiết lập nhanh đã chọn\n"
            "• Hiệu năng đã chọn\n"
            "• Windows Update\n"
            "• Thời gian ngủ / màn hình\n"
            "• Giao diện & Regional\n\n"
            "Tiếp tục?"): return
        delay = 0
        for fn in [self._cfg_apply_security,
                   self._cfg_apply_privacy,
                   self._cfg_apply_quick,
                   self._cfg_apply_perf,
                   self._cfg_apply_wu,
                   self._cfg_apply_power,
                   self._cfg_apply_display,
                   self._cfg_apply_regional]:
            self.root.after(delay, fn)
            delay += 600

    # ─── Feasibility Scanner ─────────────────────────────────────

    def _cfg_log(self, msg: str, right: bool = False):
        """Log đến đúng widget theo cột."""
        w = getattr(self, "log_cfg_right" if right else "log_cfg", None)
        if w:
            self.log(w, msg)

    def _cfg_run_feasibility(self):
        """
        Pre-flight check toàn bộ tính năng config:
        - Kiểm tra quyền Admin
        - Kiểm tra Windows version / build
        - Kiểm tra PowerShell có sẵn
        - Kiểm tra từng lệnh có tồn tại (registry key, executable, service)
        Cập nhật label feasibility bar + log chi tiết.
        """
        def task():
            results: list[str] = []
            warn_count = 0
            fail_count = 0

            def chk(label: str, ok: bool, reason: str = "", warn: bool = False):
                nonlocal warn_count, fail_count
                if ok:
                    results.append(f"  ✅ {label}")
                elif warn:
                    results.append(f"  ⚠ {label} — {reason}")
                    warn_count += 1
                else:
                    results.append(f"  ❌ {label} — {reason}")
                    fail_count += 1

            self._cfg_log("─" * 52)
            self._cfg_log("🔍 Bắt đầu kiểm tra tính khả thi …")

            # ── 1. Môi trường cơ bản ───────────────────────────
            admin = is_admin()
            chk("Quyền Administrator", admin,
                "THIẾU — nhiều lệnh sẽ thất bại. Chạy lại tool với Admin!",
                warn=not admin)

            ps_path = _get_ps()
            chk("PowerShell có sẵn", bool(ps_path),
                "Không tìm thấy powershell.exe — sẽ dùng cmd fallback")

            # ── 2. Windows version ─────────────────────────────
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                    r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
                    build = int(winreg.QueryValueEx(k, "CurrentBuildNumber")[0])
                    prod  = winreg.QueryValueEx(k, "ProductName")[0]
                win11 = build >= 22000
                chk(f"Windows version: {prod} (build {build})", True)
            except Exception as e:
                build, win11 = 0, False
                chk("Đọc Windows version", False, str(e))

            # ── 3. Classic context menu (chỉ Win11) ────────────
            if self._cfg_ctxmenu_var.get():
                chk("Classic context menu → chỉ hoạt động trên Win11",
                    win11,
                    f"Build {build} < 22000 — lệnh này KHÔNG có tác dụng",
                    warn=not win11)

            # ── 4. DiagTrack service ───────────────────────────
            rc_diag, _ = run_cmd('sc query DiagTrack', timeout=5)
            chk("Dịch vụ DiagTrack có tồn tại", rc_diag == 0,
                "Service không tồn tại — tuỳ chọn DiagTrack sẽ bỏ qua",
                warn=True)

            # ── 5. Cortana ─────────────────────────────────────
            cortana_path = Path(os.environ.get("SystemRoot", r"C:\Windows"),
                                "SystemApps",
                                "Microsoft.549981C3F5F10_8wekyb3d8bbwe")
            chk("Cortana app có tồn tại", cortana_path.exists(),
                "Cortana không cài / đã gỡ — tuỳ chọn sẽ bỏ qua",
                warn=True)

            # ── 6. Prefetch registry key ───────────────────────
            try:
                import winreg
                winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters")
                chk("Registry Prefetch key", True)
            except Exception:
                chk("Registry Prefetch key", False,
                    "Key không tồn tại — Prefetch option bỏ qua",
                    warn=True)

            # ── 7. Xbox services ───────────────────────────────
            rc_xbox, _ = run_cmd('sc query XblGameSave', timeout=5)
            chk("Xbox services (XblGameSave)", rc_xbox == 0,
                "Service không tồn tại — tuỳ chọn Xbox sẽ bỏ qua",
                warn=True)

            # ── 8. Fax service ─────────────────────────────────
            rc_fax, _ = run_cmd('sc query Fax', timeout=5)
            chk("Dịch vụ Fax", rc_fax == 0,
                "Fax service không cài — tuỳ chọn sẽ bỏ qua",
                warn=True)

            # ── 9. Hibernate ───────────────────────────────────
            hiberfil = Path(os.environ.get("SystemDrive", "C:") + "\\hiberfil.sys")
            chk("Hibernate file (hiberfil.sys) tồn tại", hiberfil.exists(),
                "Hibernate đã tắt rồi — tuỳ chọn bỏ qua",
                warn=True)

            # ── 10. tzutil (timezone) ──────────────────────────
            chk("tzutil.exe có sẵn",
                bool(shutil.which("tzutil") or
                     Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tzutil.exe").exists()),
                "tzutil không tìm thấy")

            # ── 11. powercfg (power settings) ─────────────────
            chk("powercfg.exe có sẵn",
                bool(shutil.which("powercfg") or
                     Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "powercfg.exe").exists()),
                "powercfg không tìm thấy — Sleep/Monitor settings sẽ thất bại")

            # ── 12. WU P2P (delivery optimization) ────────────
            try:
                import winreg
                winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config")
                chk("Delivery Optimization (WU P2P) registry key", True)
            except Exception:
                chk("Delivery Optimization registry key", False,
                    "Key không tồn tại — WU P2P option bỏ qua",
                    warn=True)

            # ── 13. DPI scaling ────────────────────────────────
            chk("DPI Scale registry (HKCU\\Control Panel\\Desktop)", admin,
                "Cần Admin để áp dụng DPI system-wide",
                warn=not admin)

            # ── 14. Meltdown/Spectre fix ───────────────────────
            if self._cfg_melt_var.get():
                chk("⚠ Tắt Meltdown/Spectre fix",
                    False,
                    "CẢNH BÁO BẢO MẬT: Giảm hiệu năng nhưng bảo vệ CPU exploit. "
                    "Chỉ tắt trên máy không kết nối mạng!",
                    warn=True)

            # ── Summary ────────────────────────────────────────
            self._cfg_log("─" * 52)
            for r in results:
                self._cfg_log(r)
            self._cfg_log("─" * 52)
            summary = (f"Kết quả: ✅ {len(results) - warn_count - fail_count} OK  "
                       f"⚠ {warn_count} cảnh báo  ❌ {fail_count} lỗi")
            self._cfg_log(f"🔍 {summary}")

            status_color = "#4ade80" if fail_count == 0 and warn_count == 0 \
                else "#fbbf24" if fail_count == 0 \
                else "#f87171"
            self.root.after(0, lambda: self._cfg_feasibility_lbl.set(summary))

            # Cache để handlers tham khảo
            self._cfg_feasibility["admin"]     = (admin, "")
            self._cfg_feasibility["ps"]        = (bool(ps_path), "")
            self._cfg_feasibility["win11"]     = (win11, f"build={build}")
            self._cfg_feasibility["build"]     = (True, str(build))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─── Privacy Handler ─────────────────────────────────────────

    def _cfg_apply_privacy(self):
        """
        Áp dụng tuỳ chọn Privacy đã chọn.
        Tính khả thi từng bước:
        - Telemetry: reg HKLM cần Admin
        - Advertising ID: HKCU — không cần Admin
        - Activity History: HKLM — cần Admin
        - DiagTrack: sc.exe — cần Admin
        - Cortana: kiểm tra app tồn tại trước
        """
        def task():
            self._cfg_log("🔒 Áp dụng Privacy …")
            admin = is_admin()

            if self._cfg_telemetry_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Telemetry — bỏ qua (cần Admin)")
                else:
                    cmds = [
                        r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /v AllowTelemetry /t REG_DWORD /d 0 /f',
                        r'reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\DataCollection" /v AllowTelemetry /t REG_DWORD /d 0 /f',
                    ]
                    ok = all(run_cmd(c, timeout=15)[0] == 0 for c in cmds)
                    self._cfg_log(f"  {'✅' if ok else '❌'} Telemetry → Tắt")

            if self._cfg_adid_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AdvertisingInfo" /v Enabled /t REG_DWORD /d 0 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Advertising ID → Tắt")

            if self._cfg_acthistory_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Activity History — bỏ qua (cần Admin)")
                else:
                    rc, _ = run_cmd(
                        r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v EnableActivityFeed /t REG_DWORD /d 0 /f',
                        timeout=10)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Activity History → Tắt")

            if self._cfg_tips_var.get():
                cmds = [
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /v SubscribedContent-338389Enabled /t REG_DWORD /d 0 /f',
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /v SubscribedContent-353694Enabled /t REG_DWORD /d 0 /f',
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /v SoftLandingEnabled /t REG_DWORD /d 0 /f',
                ]
                ok = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds)
                self._cfg_log(f"  {'✅' if ok else '❌'} Tips & Suggestions → Tắt")

            if self._cfg_feedback_var.get():
                cmds = [
                    r'reg add "HKCU\SOFTWARE\Microsoft\Siuf\Rules" /v NumberOfSIUFInPeriod /t REG_DWORD /d 0 /f',
                    r'reg add "HKCU\SOFTWARE\Microsoft\Siuf\Rules" /v PeriodInNanoSeconds /t REG_DWORD /d 0 /f',
                ]
                ok = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds)
                self._cfg_log(f"  {'✅' if ok else '❌'} Feedback requests → Tắt")

            if self._cfg_diagtrack_var.get():
                if not admin:
                    self._cfg_log("  ⚠ DiagTrack service — bỏ qua (cần Admin)")
                else:
                    rc_stop, _ = run_cmd("sc stop DiagTrack", timeout=15)
                    rc_dis,  _ = run_cmd("sc config DiagTrack start= disabled", timeout=10)
                    if rc_stop != 0 and rc_dis != 0:
                        self._cfg_log("  ⚠ DiagTrack — service không tồn tại, bỏ qua")
                    else:
                        self._cfg_log(f"  {'✅' if rc_dis == 0 else '❌'} DiagTrack → Dừng + Disabled")

            if self._cfg_localsearch_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v BingSearchEnabled /t REG_DWORD /d 0 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Bing Start Search → Tắt")

            if self._cfg_cortana_var.get():
                cortana_path = Path(os.environ.get("SystemRoot", r"C:\Windows"),
                                    "SystemApps",
                                    "Microsoft.549981C3F5F10_8wekyb3d8bbwe")
                if not cortana_path.exists():
                    self._cfg_log("  ⚠ Cortana — app không tồn tại, bỏ qua")
                elif not admin:
                    self._cfg_log("  ⚠ Cortana — bỏ qua (cần Admin)")
                else:
                    cmds = [
                        r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search" /v AllowCortana /t REG_DWORD /d 0 /f',
                        r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v CortanaEnabled /t REG_DWORD /d 0 /f',
                    ]
                    ok = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds)
                    self._cfg_log(f"  {'✅' if ok else '❌'} Cortana → Tắt")

            self._cfg_log("✅ Privacy xong! Một số thay đổi có hiệu lực sau đăng xuất/restart.")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─── Performance Handler ──────────────────────────────────────

    def _cfg_apply_perf(self):
        """
        Áp dụng tuỳ chọn Hiệu năng.
        Kiểm tra service tồn tại trước khi disable, kiểm tra hiberfil trước khi xử lý.
        """
        # Hỏi xác nhận Meltdown/Spectre TRÊN LUỒNG CHÍNH trước khi chạy nền
        # (Tkinter không an toàn khi gọi messagebox từ thread khác).
        melt_ok = False
        if self._cfg_melt_var.get() and is_admin():
            melt_ok = messagebox.askyesno(
                "⚠ CẢNH BÁO BẢO MẬT",
                "Tắt Meltdown/Spectre mitigation sẽ:\n"
                "• Tăng hiệu năng CPU ~5-15%\n"
                "• GIẢM BẢO MẬT trên CPU Intel thế hệ cũ\n\n"
                "Chỉ thực hiện nếu máy KHÔNG kết nối mạng công cộng!\n\n"
                "Bạn có chắc chắn?"
            )

        def task():
            self._cfg_log("⚡ Áp dụng Hiệu năng …", right=True)
            admin = is_admin()

            if self._cfg_visual_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects" /v VisualFXSetting /t REG_DWORD /d 2 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Visual Effects → Best Performance", right=True)

            if self._cfg_ntu_var.get():
                if not admin:
                    self._cfg_log("  ⚠ NTFS Last Access — bỏ qua (cần Admin)", right=True)
                else:
                    rc, _ = run_cmd("fsutil behavior set disablelastaccess 1", timeout=10)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} NTFS Last Access → Tắt", right=True)

            if self._cfg_hibernate_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Hibernate — bỏ qua (cần Admin)", right=True)
                else:
                    rc, _ = run_cmd("powercfg /h off", timeout=15)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Hibernate → Tắt (xóa hiberfil.sys)", right=True)

            if self._cfg_svc_xbox_var.get():
                xbox_svcs = ["XblGameSave", "XblAuthManager", "XboxNetApiSvc", "XboxGipSvc"]
                if not admin:
                    self._cfg_log("  ⚠ Xbox Services — bỏ qua (cần Admin)", right=True)
                else:
                    ok_cnt = 0
                    for svc in xbox_svcs:
                        rc_q, _ = run_cmd(f"sc query {svc}", timeout=5)
                        if rc_q != 0:
                            continue   # service không tồn tại — bỏ qua không báo lỗi
                        rc_s, _ = run_cmd(f"sc stop {svc}", timeout=10)
                        rc_d, _ = run_cmd(f"sc config {svc} start= disabled", timeout=10)
                        if rc_d == 0:
                            ok_cnt += 1
                    self._cfg_log(f"  ✅ Xbox Services → Disabled ({ok_cnt}/{len(xbox_svcs)} dịch vụ)", right=True)

            if self._cfg_svc_fax_var.get():
                rc_q, _ = run_cmd("sc query Fax", timeout=5)
                if rc_q != 0:
                    self._cfg_log("  ⚠ Fax service — không tồn tại, bỏ qua", right=True)
                elif not admin:
                    self._cfg_log("  ⚠ Fax service — bỏ qua (cần Admin)", right=True)
                else:
                    run_cmd("sc stop Fax", timeout=10)
                    rc, _ = run_cmd("sc config Fax start= disabled", timeout=10)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Fax service → Disabled", right=True)

            if self._cfg_prefetch_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Prefetch — bỏ qua (cần Admin)", right=True)
                else:
                    # EnablePrefetcher: 0=off, 1=app, 2=boot, 3=both
                    rc, _ = run_cmd(
                        r'reg add "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters" /v EnablePrefetcher /t REG_DWORD /d 3 /f',
                        timeout=10)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Prefetch/Superfetch → Bật (3)", right=True)

            if self._cfg_page_file_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Page File — bỏ qua (cần Admin)", right=True)
                else:
                    ps = (r'$cs = Get-CimInstance -ClassName Win32_ComputerSystem; '
                          r'Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $True }; '
                          r'Write-Output "PageFile set to auto-managed"')
                    rc, out = run_ps(ps, timeout=20)
                    self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Page File → Auto managed", right=True)

            if self._cfg_melt_var.get():
                if not admin:
                    self._cfg_log("  ⚠ Meltdown/Spectre fix — bỏ qua (cần Admin)", right=True)
                elif not melt_ok:
                    self._cfg_log("  ⏭ Meltdown/Spectre — người dùng huỷ, bỏ qua", right=True)
                else:
                    cmds = [
                        r'reg add "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management" /v FeatureSettingsOverride /t REG_DWORD /d 3 /f',
                        r'reg add "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management" /v FeatureSettingsOverrideMask /t REG_DWORD /d 3 /f',
                    ]
                    ok = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds)
                    self._cfg_log(f"  {'✅' if ok else '❌'} Meltdown/Spectre fix → Tắt (cần restart)", right=True)

            self._cfg_log("✅ Hiệu năng xong! Khởi động lại để áp dụng đầy đủ.", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─── Windows Update Handler ───────────────────────────────────

    def _cfg_apply_wu(self):
        def task():
            self._cfg_log("🔄 Áp dụng Windows Update …", right=True)
            admin = is_admin()
            if not admin:
                self._cfg_log("  ❌ Cần quyền Admin để thay đổi WU policy!", right=True)
                return

            mode = self._cfg_wu_auto_var.get()
            # AUOptions: 2=Notify, 3=AutoDL, 4=AutoInstall, 5=ScheduledInstall
            # NoAutoUpdate: 1=Tắt hoàn toàn
            wu_reg = r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
            if mode == "Tắt hoàn toàn":
                cmds = [
                    f'reg add "{wu_reg}" /v NoAutoUpdate /t REG_DWORD /d 1 /f',
                    f'reg add "{wu_reg}" /v AUOptions /t REG_DWORD /d 1 /f',
                ]
                lbl = "Tắt hoàn toàn (⚠ không nhận bản vá bảo mật)"
            elif mode == "Chỉ thông báo":
                cmds = [
                    f'reg add "{wu_reg}" /v NoAutoUpdate /t REG_DWORD /d 0 /f',
                    f'reg add "{wu_reg}" /v AUOptions /t REG_DWORD /d 2 /f',
                ]
                lbl = "Chỉ thông báo (Notify before download)"
            else:  # Tự động
                cmds = [
                    f'reg delete "{wu_reg}" /v NoAutoUpdate /f',
                    f'reg delete "{wu_reg}" /v AUOptions /f',
                ]
                lbl = "Tự động (mặc định Windows)"
            ok = True
            for c in cmds:
                rc, _ = run_cmd(c, timeout=10)
                if rc not in (0, 1):   # rc=1 khi delete key không tồn tại — OK
                    ok = False
            self._cfg_log(f"  {'✅' if ok else '❌'} WU mode → {lbl}", right=True)

            if self._cfg_wu_p2p_var.get():
                # DODownloadMode: 0=off, 1=LAN only, 2=LAN+Internet, 3=Internet
                rc, _ = run_cmd(
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization" /v DODownloadMode /t REG_DWORD /d 0 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Delivery Optimization (P2P) → Tắt", right=True)

            if self._cfg_wu_driver_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Device Metadata" /v PreventDeviceMetadataFromNetwork /t REG_DWORD /d 1 /f',
                    timeout=10)
                rc2, _ = run_cmd(
                    r'reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching" /v SearchOrderConfig /t REG_DWORD /d 0 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 and rc2 == 0 else '❌'} Tự động cài Driver → Tắt", right=True)

            self._cfg_log("✅ Windows Update xong!", right=True)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_read_wu(self):
        def task():
            self._cfg_log("📋 Trạng thái Windows Update …", right=True)
            ps = r"""
$au = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' -EA SilentlyContinue
$do = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization' -EA SilentlyContinue
$mode = switch($au.AUOptions){
  1{"Tắt hoàn toàn"}; 2{"Notify only"}; 3{"Auto Download"}; 4{"Auto Install"};
  default{"Mặc định (không set policy)"}
}
"WU Policy   : $mode"
"NoAutoUpdate: $(if($au.NoAutoUpdate -eq 1){'Tắt'}else{'Bật'})"
"P2P (DO)    : $(if($do.DODownloadMode -eq 0){'Tắt'}else{'Bật — mode '+$do.DODownloadMode})"
"""
            rc, out = run_ps(ps, timeout=20)
            if rc == 127:
                rc, out = run_cmd(
                    r'reg query "HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"',
                    timeout=15)
            for line in (out or "").splitlines():
                if line.strip():
                    self._cfg_log(f"  {line}", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─── Display Handler ─────────────────────────────────────────

    def _cfg_apply_display(self):
        def task():
            self._cfg_log("🖥 Áp dụng Giao diện …", right=True)
            admin = is_admin()

            # DPI Scale
            try:
                dpi_pct = int(self._cfg_dpi_var.get())
            except ValueError:
                dpi_pct = 100
            # Windows DPI: 96=100%, 120=125%, 144=150%, 168=175%, 192=200%
            dpi_map = {100: 96, 125: 120, 150: 144, 175: 168, 200: 192}
            dpi_val = dpi_map.get(dpi_pct, 96)
            rc, _ = run_cmd(
                f'reg add "HKCU\\Control Panel\\Desktop" /v LogPixels /t REG_DWORD /d {dpi_val} /f',
                timeout=10)
            self._cfg_log(f"  {'✅' if rc == 0 else '❌'} DPI Scale → {dpi_pct}% ({dpi_val}px) — cần đăng xuất", right=True)

            # Theme: Sáng / Tối
            theme_val = "0" if self._cfg_dark_var.get() == "Tối" else "1"
            cmds_theme = [
                f'reg add "HKCU\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize" /v AppsUseLightTheme /t REG_DWORD /d {theme_val} /f',
                f'reg add "HKCU\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize" /v SystemUsesLightTheme /t REG_DWORD /d {theme_val} /f',
            ]
            ok_t = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds_theme)
            lbl_t = "Sáng" if theme_val == "1" else "Tối"
            self._cfg_log(f"  {'✅' if ok_t else '❌'} Theme → {lbl_t}", right=True)

            # Taskbar small icons
            if self._cfg_taskbar_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v TaskbarSmallIcons /t REG_DWORD /d 1 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Taskbar → Icon nhỏ", right=True)

            # Snap Assist off
            if self._cfg_snap_var.get():
                rc, _ = run_cmd(
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v SnapAssist /t REG_DWORD /d 0 /f',
                    timeout=10)
                self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Snap Assist → Tắt", right=True)

            # Animations off
            if self._cfg_anim_var.get():
                cmds_anim = [
                    r'reg add "HKCU\Control Panel\Desktop\WindowMetrics" /v MinAnimate /t REG_SZ /d 0 /f',
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v ListviewAlphaSelect /t REG_DWORD /d 0 /f',
                    r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v TaskbarAnimations /t REG_DWORD /d 0 /f',
                ]
                ok_a = all(run_cmd(c, timeout=10)[0] == 0 for c in cmds_anim)
                self._cfg_log(f"  {'✅' if ok_a else '❌'} Animations → Tắt", right=True)

            self._cfg_log("✅ Giao diện xong! Đăng xuất/restart để thấy thay đổi DPI.", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_read_display(self):
        def task():
            self._cfg_log("📋 Đọc DPI & Theme hiện tại …", right=True)
            ps = r"""
$dpi   = (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -EA SilentlyContinue).LogPixels
$theme = (Get-ItemProperty 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize' -EA SilentlyContinue).AppsUseLightTheme
$snap  = (Get-ItemProperty 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -EA SilentlyContinue).SnapAssist
$dpi_pct = switch([int]$dpi){96{'100%'};120{'125%'};144{'150%'};168{'175%'};192{'200%'};default{"$dpi px (tùy chỉnh)"}}
"DPI         : $dpi_pct"
"Theme       : $(if($theme -eq 1){'Sáng'}else{'Tối'})"
"Snap Assist : $(if($snap -eq 0){'Tắt'}else{'Bật'})"
"""
            rc, out = run_ps(ps, timeout=20)
            for line in (out or "").splitlines():
                if line.strip():
                    self._cfg_log(f"  {line}", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─── Regional Handler ─────────────────────────────────────────

    def _cfg_apply_regional(self):
        def task():
            self._cfg_log("🌏 Áp dụng Regional …", right=True)
            locale  = self._cfg_region_var.get().strip()
            date_f  = self._cfg_date_fmt_var.get().strip()
            list_s  = self._cfg_list_sep_var.get().strip()

            # ── Định dạng ngày ──────────────────────────────────
            rc, _ = run_cmd(
                f'reg add "HKCU\\Control Panel\\International" /v sShortDate /t REG_SZ /d "{date_f}" /f',
                timeout=10)
            self._cfg_log(f"  {'✅' if rc == 0 else '❌'} Short date → {date_f}", right=True)

            # ── List separator (quan trọng cho Excel formula) ───
            rc2, _ = run_cmd(
                f'reg add "HKCU\\Control Panel\\International" /v sList /t REG_SZ /d "{list_s}" /f',
                timeout=10)
            self._cfg_log(f"  {'✅' if rc2 == 0 else '❌'} List separator → '{list_s}' (Excel formula dùng dấu này)", right=True)

            # ── Locale (Set-WinSystemLocale cần Admin + restart) ─
            if locale:
                ps = f'Set-WinUserLanguageList -LanguageList "{locale}" -Force'
                rc3, out3 = run_ps(ps, timeout=20)
                if rc3 == 127:
                    self._cfg_log(f"  ⚠ Set Locale — PS không có, bỏ qua", right=True)
                elif rc3 != 0:
                    self._cfg_log(f"  ❌ Set Locale → {locale}: {(out3 or '')[:80]}", right=True)
                else:
                    self._cfg_log(f"  ✅ Locale → {locale}", right=True)

            self._cfg_log("✅ Regional xong! Đăng xuất để áp dụng đầy đủ.", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _cfg_read_regional(self):
        def task():
            self._cfg_log("📋 Đọc Regional hiện tại …", right=True)
            ps = r"""
$i = Get-ItemProperty 'HKCU:\Control Panel\International'
"Short Date  : $($i.sShortDate)"
"Long Date   : $($i.sLongDate)"
"Time Format : $($i.sTimeFormat)"
"Decimal Sep : $($i.sDecimal)"
"List Sep    : $($i.sList)"
"Currency    : $($i.sCurrency)"
"Locale      : $($i.LocaleName)"
"""
            rc, out = run_ps(ps, timeout=15)
            if rc == 127:
                rc, out = run_cmd(
                    r'reg query "HKCU\Control Panel\International"', timeout=15)
            for line in (out or "").splitlines():
                if line.strip():
                    self._cfg_log(f"  {line}", right=True)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─────────────────── NETWORK ─────────────────────────────────

