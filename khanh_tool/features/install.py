from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, subprocess, copy, urllib.request, ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable

from khanh_tool.core.constants import C, ITEM_KEYS, IGNORE_USERS, DNS_PRESETS, _RE_IPV4, CHECKLIST_ITEMS, APP_TITLE, APP_VERSION, PHONE, CREATE_NO_WINDOW
from khanh_tool.core.models import Item, build_items, SESSION, session_record, OptAction
from khanh_tool.features.software_catalog import SOFTWARE_CATALOG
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



class InstallMixin:
    """Mixin — methods được inject vào TechTool."""
    # ─────────────────── THƯ VIỆN PHẦN MỀM ───────────────────────
    # Nhóm lớn hiển thị dạng thẻ; mỗi nhóm gom vài category của catalog.
    _INST_GROUPS = [
        ("⭐", "Thiết yếu",  ("🌐 Trình duyệt", "⌨ Tiếng Việt",
                               "🗜 Nén / Giải nén", "📄 Văn phòng / PDF")),
        ("💬", "Liên lạc",   ("💬 Liên lạc", "🖥 Hỗ trợ từ xa")),
        ("🎬", "Giải trí",   ("🎬 Đa phương tiện",)),
        ("🧰", "Tiện ích",   ("📝 Soạn thảo / Code", "📂 Quản lý file",
                               "🔤 Fonts")),
        ("⚙", "Hệ thống",   ("🛠 Tiện ích hệ thống", "🔒 Bảo mật")),
    ]
    _WINGET_ALREADY = -1978335189   # APPINSTALLER_CLI_ERROR_PACKAGE_ALREADY_INSTALLED

    def _build_install_tab(self, tab, bot=None):
        """
        Tab 💿 Phần mềm — kiểu thư viện:
        ┌ Tiêu đề ───────────────── [🔍 tìm] [⟳ Làm mới] [⬆ Cập nhật] ┐
        ├ [⭐ Thiết yếu 13] [💬 Liên lạc 8] [🎬 …] …  (thẻ nhóm)      ┤
        ├ ☐ Tên · mô tả                 [winget] [Đã cài] [Cài lại]   ┤
        ├ Nhật ký                                                     ┤
        └ Đã chọn: N        [Bỏ chọn tất cả] [Mở web] [⬇ Cài đặt (N)] ┘
        """
        f, bot = self._scrollable(tab, bot)
        px = self._px
        root = tk.Frame(f, bg=C["panel"])
        root.pack(fill=tk.BOTH, expand=True, padx=px(10), pady=px(8))

        # ── Header ───────────────────────────────────────────────
        hdr = tk.Frame(root, bg=C["panel"])
        hdr.pack(fill=tk.X)
        tleft = tk.Frame(hdr, bg=C["panel"])
        tleft.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(tleft, text="Thư viện phần mềm", bg=C["panel"], fg=C["text"],
                 font=self._flbb).pack(anchor="w")
        self._winget_status_var = tk.StringVar(value="Đang kiểm tra winget…")
        tk.Label(tleft, textvariable=self._winget_status_var, bg=C["panel"],
                 fg=C["text_dim"], font=self._fd).pack(anchor="w")

        hright = tk.Frame(hdr, bg=C["panel"])
        hright.pack(side=tk.RIGHT)
        tk.Label(hright, text="🔍", bg=C["panel"], fg=C["text_dim"],
                 font=self._fn).pack(side=tk.LEFT)
        self._inst_search_var = tk.StringVar()
        tk.Entry(hright, textvariable=self._inst_search_var, width=22,
                 bg=C["card"], fg=C["text"], insertbackground=C["text"],
                 relief="flat", font=self._fn, highlightthickness=1,
                 highlightbackground=C["border"], highlightcolor=C["accent"]
                 ).pack(side=tk.LEFT, padx=(px(4), px(8)), ipady=3)
        self._inst_search_var.trace_add("write", lambda *_: self._inst_refresh_grid())
        self._btn(hright, "⟳ Làm mới", self._check_install_tools)
        self._btn(hright, "⬆ Cập nhật tất cả", self._winget_upgrade_all)
        self._btn(hright, "📋 App đã cài", self._inst_list_installed)

        # ── Thẻ nhóm ─────────────────────────────────────────────
        cards = tk.Frame(root, bg=C["panel"])
        cards.pack(fill=tk.X, pady=(px(10), px(6)))
        self._inst_group_cards: dict[str, dict] = {}
        self._inst_group_val = self._INST_GROUPS[0][1]
        for icon, name, cats in self._INST_GROUPS:
            n = sum(1 for sw in SOFTWARE_CATALOG if sw["category"] in cats)
            card = tk.Frame(cards, bg=C["card"], cursor="hand2",
                            highlightthickness=2, highlightbackground=C["card"])
            card.pack(side=tk.LEFT, padx=(0, px(8)), ipadx=px(14), ipady=px(4))
            labels = [
                tk.Label(card, text=icon, bg=C["card"], fg=C["text"], font=self._flb),
                tk.Label(card, text=name, bg=C["card"], fg=C["text"], font=self._fn),
                tk.Label(card, text=str(n), bg=C["card"], fg=C["text_dim"], font=self._fd),
            ]
            for w in labels:
                w.pack()
            for w in [card] + labels:
                w.bind("<Button-1>", lambda e, v=name: self._inst_set_filter(v))
            self._inst_group_cards[name] = {"card": card, "labels": labels}

        # ── Danh sách (canvas cuộn) ─────────────────────────────
        lst_outer = tk.Frame(root, bg=C["border"], padx=1, pady=1)
        lst_outer.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(lst_outer, bg=C["card"], highlightthickness=0, height=px(330))
        vsb = ttk.Scrollbar(lst_outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._inst_list_canvas = canvas
        self._inst_grid_frame = tk.Frame(canvas, bg=C["card"])
        win = canvas.create_window((0, 0), window=self._inst_grid_frame, anchor="nw")
        self._inst_grid_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))

        def _wheel(e):
            canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
            return "break"

        self._inst_app_widgets = {}
        for sw in SOFTWARE_CATALOG:
            var = self.sw_install_vars.setdefault(sw["key"], tk.BooleanVar(value=False))
            row = tk.Frame(self._inst_grid_frame, bg=C["card"])
            sep = tk.Frame(self._inst_grid_frame, bg=C["border"], height=1)

            cb = tk.Checkbutton(row, variable=var, bg=C["card"],
                                activebackground=C["card"], selectcolor=C["panel"],
                                cursor="hand2", command=self._inst_on_toggle)
            cb.pack(side=tk.LEFT, padx=(px(6), 0))
            name_lbl = tk.Label(row, text=f"{sw['icon']}  {sw['name']}", bg=C["card"],
                                fg=C["text"], font=self._fn, cursor="hand2")
            name_lbl.pack(side=tk.LEFT)
            desc_lbl = tk.Label(row, text=f"·  {sw['desc']}", bg=C["card"],
                                fg=C["text_dim"], font=self._fd)
            desc_lbl.pack(side=tk.LEFT, padx=(px(6), 0))

            act_btn = tk.Button(row, text="Cài" if sw.get("winget") else "Mở web",
                                bg=C["card2"], fg=C["text"], relief=tk.FLAT,
                                activebackground=C["accent"], activeforeground="#ffffff",
                                font=self._fd, cursor="hand2", width=8,
                                command=lambda s=sw: self._sw_install_one(s))
            act_btn.pack(side=tk.RIGHT, padx=px(6), pady=px(4))
            inst_lbl = tk.Label(row, text="", bg=C["card"], fg="#ffffff",
                                font=self._fd, padx=px(8))
            inst_lbl.pack(side=tk.RIGHT, padx=(0, px(6)))
            src = "winget" if sw.get("winget") else "web"
            tk.Label(row, text=src, bg=C["panel"],
                     fg="#93c5fd" if sw.get("winget") else C["text_dim"],
                     font=self._fd, padx=px(6)).pack(side=tk.RIGHT, padx=(0, px(6)))

            def _flip(e, v=var):
                v.set(not v.get())
                self._inst_on_toggle()
            name_lbl.bind("<Button-1>", _flip)
            for w in (row, cb, name_lbl, desc_lbl, act_btn, inst_lbl):
                w.bind("<MouseWheel>", _wheel)

            self._inst_app_widgets[sw["key"]] = {
                "frame": row, "sep": sep, "var": var, "name_lbl": name_lbl,
                "inst_lbl": inst_lbl, "btn": act_btn, "sw": sw, "installed": False,
            }
        canvas.bind("<MouseWheel>", _wheel)
        self._inst_grid_frame.bind("<MouseWheel>", _wheel)

        # ── Thanh dưới ──────────────────────────────────────────
        foot = tk.Frame(root, bg=C["card"])
        foot.pack(fill=tk.X, pady=(px(8), 0))
        self._inst_sel_count = tk.StringVar(value="Đã chọn: 0")
        tk.Label(foot, textvariable=self._inst_sel_count, bg=C["card"],
                 fg=C["accent"], font=self._fnb).pack(side=tk.LEFT, padx=px(10), pady=px(8))
        self._inst_install_btn = tk.Button(
            foot, text="⬇ Cài đặt (0)", bg=C["accent"], fg="#ffffff",
            activebackground=C["accent2"], activeforeground="#ffffff",
            relief=tk.FLAT, font=self._fnb, cursor="hand2", padx=px(16), pady=px(4),
            command=self._sw_install_selected)
        self._inst_install_btn.pack(side=tk.RIGHT, padx=px(8), pady=px(6))
        self._btn(foot, "🌐 Mở web", self._sw_open_web_selected, side=tk.RIGHT)
        self._btn(foot, "✖ Bỏ chọn tất cả",
                  lambda: self._inst_select_visible(False, all_rows=True), side=tk.RIGHT)
        self._btn(foot, "✔ Chọn cả nhóm", lambda: self._inst_select_visible(True),
                  side=tk.RIGHT)

        self.log_inst = self._log_widget(root, color="#e879f9", height=7)
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_inst))

        self._inst_set_filter(self._inst_group_val)
        self.root.after(800, lambda: self._check_install_tools(quiet=True))

    # ── Lọc / chọn ───────────────────────────────────────────────

    def _inst_on_toggle(self):
        sel = [w for w in self._inst_app_widgets.values() if w["var"].get()]
        n = len(sel)
        self._inst_sel_count.set(f"Đã chọn: {n}")
        if getattr(self, "_inst_install_btn", None) is not None:
            self._inst_install_btn.configure(text=f"⬇ Cài đặt ({n})")
        for w in self._inst_app_widgets.values():
            w["name_lbl"].configure(fg=C["accent"] if w["var"].get() else C["text"])

    def _inst_set_filter(self, val: str):
        self._inst_group_val = val
        for name, d in self._inst_group_cards.items():
            on = name == val
            bg = C["accentbg"] if on else C["card"]
            d["card"].configure(bg=bg, highlightbackground=C["accent"] if on else C["card"])
            for i, w in enumerate(d["labels"]):
                w.configure(bg=bg, fg=(C["accent"] if on and i < 2 else
                                       C["text_dim"] if i == 2 else C["text"]))
        self._inst_refresh_grid()

    def _inst_visible(self, sw: dict) -> bool:
        q = self._inst_search_var.get().strip().lower()
        if q:   # tìm kiếm thì tìm trên toàn bộ catalog
            return (q in sw["name"].lower() or q in sw.get("desc", "").lower()
                    or any(q in t for t in sw.get("tags", [])))
        cats = next((c for _, n, c in self._INST_GROUPS
                     if n == self._inst_group_val), ())
        return sw["category"] in cats

    def _inst_refresh_grid(self):
        for w in self._inst_app_widgets.values():
            w["frame"].pack_forget()
            w["sep"].pack_forget()
        for w in self._inst_app_widgets.values():
            if self._inst_visible(w["sw"]):
                w["frame"].pack(fill=tk.X)
                w["sep"].pack(fill=tk.X)
        if getattr(self, "_inst_list_canvas", None) is not None:
            self._inst_list_canvas.yview_moveto(0)

    def _inst_select_visible(self, state: bool, all_rows: bool = False):
        for w in self._inst_app_widgets.values():
            if all_rows or self._inst_visible(w["sw"]):
                w["var"].set(state)
        self._inst_on_toggle()

    # ── Kiểm tra winget + quét app đã cài (registry) ─────────────

    def _check_install_tools(self, quiet: bool = False):
        def task():
            wg_ok = runner.has_winget()
            ver = (runner.winget_version() or "").strip().lstrip("v") if wg_ok else ""
            txt = (f"Cài im lặng qua winget v{ver} · app không có winget sẽ mở trang tải"
                   if wg_ok else "⚠ Chưa có winget — cài App Installer từ Microsoft Store")
            self.root.after(0, lambda: self._winget_status_var.set(txt))
            n = self._inst_scan_installed()
            if not quiet:
                self.log(self.log_inst, f"🔍 winget: {'v' + ver if wg_ok else 'không tìm thấy'}"
                                        f" · {n} app trong thư viện đã cài")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    @staticmethod
    def _inst_registry_names() -> list[str]:
        """DisplayName của mọi app trong các khoá Uninstall (HKLM 64/32-bit + HKCU)."""
        import winreg
        names: list[str] = []
        sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        spots = [(winreg.HKEY_LOCAL_MACHINE, sub, winreg.KEY_WOW64_64KEY),
                 (winreg.HKEY_LOCAL_MACHINE, sub, winreg.KEY_WOW64_32KEY),
                 (winreg.HKEY_CURRENT_USER, sub, 0)]
        for hive, path, flag in spots:
            try:
                k = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | flag)
            except OSError:
                continue
            with k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                            names.append(str(winreg.QueryValueEx(s, "DisplayName")[0]).lower())
                    except OSError:
                        pass
        return names

    @staticmethod
    def _inst_match(sw: dict, names: list[str]) -> bool:
        pats = sw.get("match", [sw["name"]])
        return any(p.lower() in n for p in pats for n in names)

    def _inst_scan_installed(self, log: bool = False) -> int:
        try:
            names = self._inst_registry_names()
        except Exception:
            names = []
        count = 0
        for w in self._inst_app_widgets.values():
            sw = w["sw"]
            inst = bool(names) and self._inst_match(sw, names)
            w["installed"] = inst
            count += inst
            label = ("Cài lại" if inst else "Cài") if sw.get("winget") else "Mở web"
            self.root.after(0, lambda w=w, i=inst, t=label: (
                w["inst_lbl"].configure(text="Đã cài" if i else "",
                                        bg="#1f6f43" if i else C["card"]),
                w["btn"].configure(text=t)))
        if log:
            self.log(self.log_inst, f"  📦 {count} app trong thư viện đã cài")
        return count

    def _inst_list_installed(self):
        def task():
            names = sorted(set(self._inst_registry_names()))
            self.log(self.log_inst, "=" * 56)
            self.log(self.log_inst, f"📋 Ứng dụng đã cài trên máy ({len(names)}):")
            for n in names[:80]:
                self.log(self.log_inst, f"  {n}")
            if len(names) > 80:
                self.log(self.log_inst, f"  … (+{len(names) - 80} app nữa)")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Cài đặt ──────────────────────────────────────────────────

    def _sw_winget_install(self, sw: dict, force: bool = False) -> bool:
        """Cài 1 app qua winget (chạy trong luồng nền). Trả về True nếu OK."""
        self.log(self.log_inst, f"  ▶ {sw['icon']} {sw['name']} …")
        args = ["winget", "install", "--id", sw["winget"], "-e", "--silent",
                "--accept-package-agreements", "--accept-source-agreements"]
        if force:
            args.append("--force")
        r = runner.cmd(args, timeout=900)
        if r.returncode == 0:
            self.log(self.log_inst, f"    ✅ Đã cài {sw['name']}")
            return True
        if r.returncode == self._WINGET_ALREADY:
            self.log(self.log_inst, f"    ✅ {sw['name']} đã có sẵn")
            return True
        tail = [l.strip() for l in (r.output or "").splitlines() if l.strip()][-2:]
        for l in tail:
            self.log(self.log_inst, f"    {l}")
        self.log(self.log_inst, f"    ❌ Lỗi rc={r.returncode} — dùng nút Mở web để tải tay")
        return False

    def _sw_install_one(self, sw: dict):
        if not sw.get("winget"):
            webbrowser.open(sw["url"])
            self.log(self.log_inst, f"🌐 {sw['name']} → {sw['url']}")
            return
        w = self._inst_app_widgets.get(sw["key"], {})
        reinstall = w.get("installed", False)
        if reinstall and not messagebox.askyesno(
                "Cài lại", f"{sw['name']} đã cài trên máy.\nCài lại (đè bản hiện tại)?"):
            return

        def task():
            ok = self._sw_winget_install(sw, force=reinstall)
            session_record("install", f"Cài phần mềm: {sw['name']}",
                           "success" if ok else "warning", "")
            self._inst_scan_installed()
        self._run_install_task(task)

    def _sw_install_selected(self):
        selected = [w["sw"] for w in self._inst_app_widgets.values() if w["var"].get()]
        if not selected:
            messagebox.showwarning("Chưa chọn", "Chưa tick phần mềm nào!")
            return
        can_wg = [sw for sw in selected if sw.get("winget")]
        no_wg = [sw for sw in selected if not sw.get("winget")]
        if can_wg and not runner.has_winget():
            messagebox.showwarning("Thiếu winget",
                                   "Máy chưa có winget.\nCài App Installer từ Microsoft Store rồi thử lại.")
            return
        lines = [f"📦 Cài im lặng qua winget ({len(can_wg)}):"] if can_wg else []
        lines += [f"  • {sw['name']}" for sw in can_wg]
        if no_wg:
            lines.append(f"\n🌐 Mở trang tải ({len(no_wg)}):")
            lines += [f"  • {sw['name']}" for sw in no_wg]
        if not messagebox.askyesno("Cài đặt", "\n".join(lines) + "\n\nTiếp tục?"):
            return

        def task():
            self.log(self.log_inst, "=" * 56)
            for sw in no_wg:
                webbrowser.open(sw["url"])
                self.log(self.log_inst, f"🌐 Mở web: {sw['name']}")
                time.sleep(0.4)
            ok = fail = 0
            if can_wg:
                self.log(self.log_inst, f"📦 winget — {len(can_wg)} app")
                for sw in can_wg:
                    if self._sw_winget_install(sw):
                        ok += 1
                    else:
                        fail += 1
            self.log(self.log_inst, f"🏁 Xong: ✅ {ok}  ❌ {fail}  🌐 {len(no_wg)}")
            if can_wg:
                names = ", ".join(sw["name"] for sw in can_wg[:8])
                session_record("install", f"Cài phần mềm: {names}",
                               "success" if fail == 0 else "warning",
                               f"OK={ok} FAIL={fail}")
            self._inst_scan_installed()
            self.root.after(0, lambda: messagebox.showinfo(
                "Cài đặt xong", f"✅ OK: {ok}\n❌ Lỗi: {fail}\n🌐 Mở web: {len(no_wg)}"))
        self._run_install_task(task)

    # Tên cũ, giữ để không gãy chỗ gọi khác
    _sw_install_smart = _sw_install_selected
    _sw_install_winget = _sw_install_selected

    def _run_install_task(self, task):
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _sw_open_web_selected(self):
        selected = [w["sw"] for w in self._inst_app_widgets.values() if w["var"].get()]
        if not selected:
            messagebox.showwarning("Lỗi", "Chưa chọn phần mềm nào!")
            return
        for sw in selected:
            webbrowser.open(sw["url"])
            self.log(self.log_inst, f"🌐 {sw['icon']} {sw['name']} → {sw['url']}")
        self.log(self.log_inst, f"✅ Đã mở {len(selected)} trang")

    def _check_winget(self):
        self._check_install_tools()

    def _winget_upgrade_all(self):
        """
        Cập nhật toàn bộ ứng dụng đã cài qua winget upgrade --all.
        Chạy trong luồng phụ, log từng dòng output ra log_inst.
        """
        def task():
            self._clear_log(self.log_inst)
            self.log(self.log_inst, "═" * 56)
            self.log(self.log_inst, "⬆  WINGET UPGRADE ALL — Cập nhật toàn bộ ứng dụng")
            self.log(self.log_inst, "   Lệnh: winget upgrade --all --accept-source-agreements")
            self.log(self.log_inst, "   ⏳ Có thể mất 5-30 phút tuỳ số app và tốc độ mạng…")
            self.log(self.log_inst, "═" * 56)
            log_event("winget upgrade --all started")

            # Kiểm tra winget có sẵn không
            rc_chk, ver = run_cmd("winget --version", timeout=10)
            if rc_chk != 0:
                self.log(self.log_inst,
                         "❌ Không tìm thấy winget!\n"
                         "   → Cài App Installer từ Microsoft Store.")
                return

            self.log(self.log_inst, f"  winget {ver.strip()}")
            self.log(self.log_inst, "")

            # Chạy upgrade --all với output streaming qua subprocess
            import subprocess as _sp
            try:
                proc = _sp.Popen(
                    ["winget", "upgrade", "--all",
                     "--accept-source-agreements",
                     "--accept-package-agreements"],
                    stdout=_sp.PIPE, stderr=_sp.STDOUT,
                    creationflags=CREATE_NO_WINDOW,
                )
                ok = fail = skip = 0
                for raw_line in proc.stdout:
                    try:
                        line = raw_line.decode("utf-8", errors="replace").rstrip()
                    except Exception:
                        continue
                    if not line.strip():
                        continue
                    self.log(self.log_inst, f"  {line}")
                    lo = line.lower()
                    if "successfully installed" in lo or "successfully upgraded" in lo:
                        ok += 1
                    elif "failed" in lo:
                        fail += 1
                        log_event(f"winget upgrade FAIL: {line[:80]}", "WARNING")
                    elif "no applicable" in lo or "already installed" in lo:
                        skip += 1
                proc.wait(timeout=1800)
                rc = proc.returncode
            except _sp.TimeoutExpired:
                proc.kill()
                rc = 124
            except Exception as e:
                self.log(self.log_inst, f"❌ Lỗi: {e}")
                log_event(f"winget upgrade exception: {e}", "ERROR")
                return

            self.log(self.log_inst, "═" * 56)
            status = f"rc={rc} | ✅ Cập nhật: {ok}  ❌ Lỗi: {fail}  ⏭ Bỏ qua: {skip}"
            self.log(self.log_inst, f"🏁 Hoàn tất — {status}")
            log_event(f"winget upgrade --all done: {status}")
            self.root.after(0, lambda: messagebox.showinfo(
                "Winget Upgrade All",
                f"Hoàn tất!\n{status}\n\n"
                "💡 Một số app cần restart để áp dụng."))

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─────────────────── CHECKLIST ────────────────────────────────
