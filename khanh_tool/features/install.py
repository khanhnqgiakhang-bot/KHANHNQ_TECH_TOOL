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
    def _build_install_tab(self, tab, bot=None):
        """
        Tab 💿 CÀI PHẦN MỀM v5.15
        ┌─ Status bar: winget ver | Ninite | Mạng ──────────────── [🔍 Quét] ─┐
        ├─ Tìm kiếm:  [___filter___]  [Tất cả][Ninite][winget][VN]  [✓ Tất cả]─┤
        ├─ Grid app cards (3 cột) ─────────────────────────────────────────────┤
        ├─ Ninite URL preview ─────────────────────────────────────────────────┤
        ├─ Log ────────────────────────────────────────────────────────────────┤
        └─ [🗑 Log] [📋 Đã cài]  [🌐 Web] [✅ winget] [🚀 Cài Smart] ─────────┘
        """
        f, bot = self._scrollable(tab, bot)
        px = self._px

        # ── Status bar ───────────────────────────────────────────
        stat_bar = tk.Frame(f, bg=C["card"], pady=px(5))
        stat_bar.pack(fill=tk.X, padx=px(6), pady=(px(4), 0))

        self._winget_status_var = tk.StringVar(value="winget: ❓")
        self._ninite_net_var    = tk.StringVar(value="Ninite: ❓")
        self._inst_sel_count    = tk.StringVar(value="0 app đã chọn")

        tk.Label(stat_bar, textvariable=self._winget_status_var,
                 bg=C["card"], fg="#86efac", font=self._fn).pack(side=tk.LEFT, padx=px(8))
        tk.Label(stat_bar, text="│", bg=C["card"], fg=C["border"],
                 font=self._fn).pack(side=tk.LEFT)
        tk.Label(stat_bar, textvariable=self._ninite_net_var,
                 bg=C["card"], fg="#fbbf24", font=self._fn).pack(side=tk.LEFT, padx=px(8))
        tk.Label(stat_bar, text="│", bg=C["card"], fg=C["border"],
                 font=self._fn).pack(side=tk.LEFT)
        tk.Label(stat_bar, textvariable=self._inst_sel_count,
                 bg=C["card"], fg=C["accent"], font=self._fnb).pack(side=tk.LEFT, padx=px(8))
        self._btn(stat_bar, "🔍 Quét tools",         self._check_install_tools, accent=True)
        self._btn(stat_bar, "📋 App đã cài",         self._inst_list_installed)
        self._btn(stat_bar, "⬆ Cập nhật tất cả",    self._winget_upgrade_all)

        # ── Toolbar: search + filter chips + select all ──────────
        tb = tk.Frame(f, bg=C["panel"], pady=px(4))
        tb.pack(fill=tk.X, padx=px(6), pady=(px(4), 0))

        # Search box
        tk.Label(tb, text="🔍", bg=C["panel"], fg=C["text_dim"],
                 font=self._fn).pack(side=tk.LEFT, padx=(px(4), 0))
        self._inst_search_var = tk.StringVar()
        search_entry = tk.Entry(tb, textvariable=self._inst_search_var,
                                bg="#1e2440", fg="#ffffff",
                                insertbackground="#ffffff",
                                width=22, font=self._fn, relief="flat",
                                highlightthickness=1,
                                highlightbackground=C["border"],
                                highlightcolor=C["accent"])
        search_entry.pack(side=tk.LEFT, padx=px(4), ipady=3)
        self._inst_search_var.trace_add("write",
                                        lambda *_: self._inst_refresh_grid())

        # Filter chips
        self._inst_filter_var = tk.StringVar(value="all")
        FILTERS = [
            ("all",    "Tất cả"),
            ("ninite", "⭐ Ninite"),
            ("winget", "📦 winget"),
            ("vn",     "🇻🇳 VN"),
            ("free",   "💚 Free"),
        ]
        chip_frame = tk.Frame(tb, bg=C["panel"])
        chip_frame.pack(side=tk.LEFT, padx=px(6))
        self._inst_chip_btns: dict[str, tk.Button] = {}
        for fval, flbl in FILTERS:
            btn = tk.Button(chip_frame, text=flbl,
                            bg=C["accent"] if fval == "all" else C["card"],
                            fg="#ffffff",
                            activebackground=C["accent"],
                            activeforeground="#ffffff",
                            font=self._fd, relief=tk.FLAT,
                            cursor="hand2", padx=6, pady=2,
                            command=lambda v=fval: self._inst_set_filter(v))
            btn.pack(side=tk.LEFT, padx=px(2))
            self._inst_chip_btns[fval] = btn

        # Select / deselect all visible
        tk.Frame(tb, bg=C["panel"], width=px(10)).pack(side=tk.LEFT)
        tk.Button(tb, text="✅ Chọn tất cả",
                  bg=C["card"], fg=C["text"],
                  activebackground="#14532d",
                  activeforeground="#ffffff",
                  font=self._fd, relief=tk.FLAT, cursor="hand2",
                  padx=6, pady=2,
                  command=lambda: self._inst_select_visible(True)
                  ).pack(side=tk.LEFT, padx=px(2))
        tk.Button(tb, text="✖ Bỏ tất cả",
                  bg=C["card"], fg=C["text_dim"],
                  activebackground="#7f1d1d",
                  activeforeground="#ffffff",
                  font=self._fd, relief=tk.FLAT, cursor="hand2",
                  padx=6, pady=2,
                  command=lambda: self._inst_select_visible(False)
                  ).pack(side=tk.LEFT, padx=px(2))

        # ── App grid (scrollable inner frame) ────────────────────
        grid_outer = tk.Frame(f, bg=C["bg"])
        grid_outer.pack(fill=tk.BOTH, expand=True, padx=px(6), pady=(px(4), 0))

        # Canvas + scrollbar for inner grid
        grid_canvas = tk.Canvas(grid_outer, bg=C["bg"],
                                highlightthickness=0, height=px(360))
        grid_vsb = ttk.Scrollbar(grid_outer, orient="vertical",
                                 command=grid_canvas.yview)
        grid_canvas.configure(yscrollcommand=grid_vsb.set)
        grid_vsb.pack(side=tk.RIGHT, fill=tk.Y)
        grid_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._inst_grid_frame = tk.Frame(grid_canvas, bg=C["bg"])
        self._inst_grid_win   = grid_canvas.create_window(
            (0, 0), window=self._inst_grid_frame, anchor="nw")

        def _on_frame_configure(e):
            grid_canvas.configure(scrollregion=grid_canvas.bbox("all"))
        def _on_canvas_configure(e):
            grid_canvas.itemconfig(self._inst_grid_win, width=e.width)

        self._inst_grid_frame.bind("<Configure>", _on_frame_configure)
        grid_canvas.bind("<Configure>", _on_canvas_configure)
        grid_canvas.bind("<MouseWheel>",
                         lambda e: grid_canvas.yview_scroll(
                             -1 if e.delta > 0 else 1, "units"))

        # ── Build all checkbox + status widgets ──────────────────
        self._inst_app_widgets: dict[str, dict] = {}  # key → {frame, var, inst_lbl}
        self._inst_filter_val  = "all"

        cats: dict[str, list[dict]] = {}
        for sw in SOFTWARE_CATALOG:
            cats.setdefault(sw["category"], []).append(sw)

        COLS = 3
        for cat, apps in cats.items():
            # Category header
            cat_hdr = tk.Frame(self._inst_grid_frame, bg=C["bg"])
            cat_hdr.pack(fill=tk.X, pady=(px(6), px(2)))
            tk.Label(cat_hdr, text=cat,
                     bg=C["bg"], fg=C["accent"], font=self._fnb,
                     anchor=tk.W).pack(side=tk.LEFT, padx=px(8))
            tk.Frame(cat_hdr, bg=C["border"], height=1).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=px(4))

            # App cards grid
            cat_grid = tk.Frame(self._inst_grid_frame, bg=C["bg"])
            cat_grid.pack(fill=tk.X, padx=px(4), pady=px(2))
            for j in range(COLS):
                cat_grid.columnconfigure(j, weight=1)

            for i, sw in enumerate(apps):
                var = tk.BooleanVar(value=False)
                self.sw_install_vars[sw["key"]] = var

                card = tk.Frame(cat_grid, bg=C["card"],
                                highlightthickness=1,
                                highlightbackground=C["border"])
                card.grid(row=i // COLS, column=i % COLS,
                          padx=px(3), pady=px(3), sticky="nsew")
                cat_grid.rowconfigure(i // COLS, weight=1)

                # Top row: checkbox name + badges
                top = tk.Frame(card, bg=C["card"])
                top.pack(fill=tk.X, padx=px(6), pady=(px(5), 0))

                cb = tk.Checkbutton(
                    top,
                    text=f"{sw['icon']} {sw['name']}",
                    variable=var,
                    bg=C["card"], fg=C["text"],
                    selectcolor=C["accent"],
                    activebackground=C["card"],
                    activeforeground="#ffffff",
                    cursor="hand2", font=self._fnb,
                    anchor=tk.W,
                    command=self._inst_on_toggle)
                cb.pack(side=tk.LEFT, fill=tk.X, expand=True)

                # Badges: ⭐ ninite | 📦 winget
                badge_frame = tk.Frame(top, bg=C["card"])
                badge_frame.pack(side=tk.RIGHT)
                if sw.get("ninite"):
                    tk.Label(badge_frame, text="⭐",
                             bg="#1e3a1e", fg="#86efac",
                             font=self._fd, padx=3).pack(side=tk.LEFT)
                if sw.get("winget"):
                    tk.Label(badge_frame, text="📦",
                             bg="#1a2a3a", fg="#93c5fd",
                             font=self._fd, padx=3).pack(side=tk.LEFT)

                # Desc
                tk.Label(card, text=sw["desc"],
                         bg=C["card"], fg=C["text_dim"],
                         font=self._fd, anchor=tk.W,
                         wraplength=200).pack(
                             fill=tk.X, padx=px(6))

                # Status label (updated after scan)
                inst_lbl = tk.Label(card, text="",
                                    bg=C["card"], fg="#6b7280",
                                    font=self._fd, anchor=tk.W)
                inst_lbl.pack(fill=tk.X, padx=px(6), pady=(0, px(4)))

                self._inst_app_widgets[sw["key"]] = {
                    "frame":    card,
                    "var":      var,
                    "inst_lbl": inst_lbl,
                    "sw":       sw,
                }

        # ── Ninite URL bar ────────────────────────────────────────
        self._ninite_url_var = tk.StringVar(
            value="(chọn app có ⭐ để xem URL)")
        url_bar = tk.Frame(f, bg=C["card"], pady=px(4))
        url_bar.pack(fill=tk.X, padx=px(6), pady=(px(4), 0))
        tk.Label(url_bar, text="⭐ Ninite:",
                 bg=C["card"], fg="#fbbf24", font=self._fn).pack(
                     side=tk.LEFT, padx=px(6))
        tk.Label(url_bar, textvariable=self._ninite_url_var,
                 bg=C["card"], fg=C["accent"], font=self._fd,
                 wraplength=620, justify=tk.LEFT).pack(
                     side=tk.LEFT, padx=px(4))
        tk.Button(url_bar, text="📋 Copy URL",
                  command=self._inst_copy_ninite_url,
                  bg=C["card2"], fg=C["text_dim"],
                  activebackground=C["accent"],
                  activeforeground="#ffffff",
                  font=self._fd, relief=tk.FLAT,
                  cursor="hand2", padx=5, pady=2
                  ).pack(side=tk.RIGHT, padx=px(6))

        # ── Log ───────────────────────────────────────────────────
        self.log_inst = self._log_widget(f, color="#e879f9", height=8)

        # ── Bottom bar ────────────────────────────────────────────
        self._btn(bot, "🗑 Xóa Log", lambda: self._clear_log(self.log_inst))

        # RIGHT side actions
        self._btn(bot, "🚀 Cài Smart",
                  self._sw_install_smart,
                  accent=True, side=tk.RIGHT)
        self._btn(bot, "✅ winget",
                  self._sw_install_winget, side=tk.RIGHT)
        self._btn(bot, "⭐ Ninite",
                  self._sw_install_ninite, side=tk.RIGHT)
        self._btn(bot, "🌐 Mở web",
                  self._sw_open_web_selected, side=tk.RIGHT)


    def _inst_on_toggle(self):
        """Cập nhật count + Ninite URL mỗi khi tick/untick app."""
        n = sum(1 for v in self.sw_install_vars.values() if v.get())
        self._inst_sel_count.set(f"{n} app đã chọn" if n else "0 app đã chọn")
        self._update_ninite_preview()

    def _update_ninite_preview(self):
        slugs = [sw["ninite"] for sw in SOFTWARE_CATALOG
                 if sw.get("ninite")
                 and self.sw_install_vars.get(sw["key"], tk.BooleanVar()).get()]
        if slugs:
            self._ninite_url_var.set(
                "ninite.com/" + "-".join(slugs) + "/ninite.exe")
        else:
            self._ninite_url_var.set("(chọn app có ⭐ để xem URL)")

    def _inst_copy_ninite_url(self):
        url = self._ninite_url_var.get()
        if url.startswith("ninite.com"):
            self.root.clipboard_clear()
            self.root.clipboard_append("https://" + url)
            self.log(self.log_inst, f"📋 Đã copy: https://{url}")
        else:
            self.log(self.log_inst, "⚠ Chưa chọn app nào có Ninite")

    # ── Filter / Search ──────────────────────────────────────────

    def _inst_set_filter(self, val: str):
        self._inst_filter_val = val
        # Update chip button styles
        for fval, btn in self._inst_chip_btns.items():
            btn.configure(bg=C["accent"] if fval == val else C["card"])
        self._inst_refresh_grid()

    def _inst_refresh_grid(self):
        """Ẩn/hiện card app theo filter + search text."""
        fval   = getattr(self, "_inst_filter_val", "all")
        query  = self._inst_search_var.get().strip().lower()

        # Map filter → điều kiện
        def _matches(sw: dict) -> bool:
            # Text search
            if query and query not in sw["name"].lower() \
                    and query not in sw.get("desc", "").lower() \
                    and not any(query in t for t in sw.get("tags", [])):
                return False
            # Chip filter
            if fval == "ninite" and not sw.get("ninite"):
                return False
            if fval == "winget" and not sw.get("winget"):
                return False
            if fval == "vn" and "vn" not in sw.get("tags", []):
                return False
            if fval == "free" and sw.get("paid", False):
                return False
            return True

        for key, wdata in self._inst_app_widgets.items():
            sw = wdata["sw"]
            if _matches(sw):
                wdata["frame"].grid()
            else:
                wdata["frame"].grid_remove()

    def _inst_select_visible(self, state: bool):
        """Tick/untick tất cả app đang hiển thị."""
        fval  = getattr(self, "_inst_filter_val", "all")
        query = self._inst_search_var.get().strip().lower()
        for key, wdata in self._inst_app_widgets.items():
            sw = wdata["sw"]
            frame = wdata["frame"]
            if frame.winfo_ismapped():
                wdata["var"].set(state)
        self._inst_on_toggle()

    # ── Kiểm tra tools ───────────────────────────────────────────

    def _check_install_tools(self):
        def task():
            # winget
            wg_code, wg_out = (0, runner.winget_version()) if runner.has_winget() else (1, "")
            wg_ok  = wg_code == 0
            wg_ver = (wg_out or "").strip().lstrip("v") if wg_ok else None

            # Ninite connectivity
            ninite_ok = False
            try:
                r = urllib.request.urlopen("https://ninite.com/", timeout=8)
                ninite_ok = r.status == 200
            except Exception:
                pass

            # Update status bar
            wg_txt    = f"winget ✅ v{wg_ver}" if wg_ok else "winget ❌ chưa có"
            ninite_txt = "Ninite ✅" if ninite_ok else "Ninite ❌ (mất mạng?)"
            self.root.after(0, lambda: [
                self._winget_status_var.set(wg_txt),
                self._ninite_net_var.set(ninite_txt),
            ])

            self.log(self.log_inst, "=" * 56)
            self.log(self.log_inst, "🔍 Kiểm tra công cụ cài đặt:")
            self.log(self.log_inst, f"  {'✅' if wg_ok else '❌'} winget: {wg_ver or 'không tìm thấy'}")
            if not wg_ok:
                self.log(self.log_inst,
                         "  → Cài App Installer từ Microsoft Store hoặc:\n"
                         "    winget upgrade --all --accept-source-agreements")
            self.log(self.log_inst,
                     f"  {'✅' if ninite_ok else '❌'} Ninite: {'OK' if ninite_ok else 'không kết nối'}")

            # Quét app đã cài — hiện trên từng card
            self.log(self.log_inst, "─" * 56)
            self.log(self.log_inst, "🔍 Quét app đã cài …")
            self._inst_scan_installed(log=True)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _inst_scan_installed(self, log: bool = False):
        """Dùng winget list để quét app đã cài, cập nhật label trên mỗi card."""
        wg_code, wg_out = run_cmd(
            "winget list --accept-source-agreements", timeout=30)
        installed_raw = (wg_out or "").lower()

        count_inst = 0
        for key, wdata in self._inst_app_widgets.items():
            sw     = wdata["sw"]
            lbl    = wdata["inst_lbl"]
            wg_id  = (sw.get("winget") or "").lower()
            name_l = sw["name"].lower()

            if wg_id and wg_id in installed_raw:
                status = "✅ Đã cài"
                color  = "#4ade80"
                count_inst += 1
            elif name_l in installed_raw:
                status = "✅ Đã cài"
                color  = "#4ade80"
                count_inst += 1
            else:
                status = ""
                color  = "#6b7280"

            self.root.after(0, lambda l=lbl, s=status, c=color: [
                l.configure(text=s, fg=c)
            ])

        if log:
            self.log(self.log_inst,
                     f"  📦 Tìm thấy {count_inst} app đã cài trong catalog")

    def _inst_list_installed(self):
        """Liệt kê TẤT CẢ app đã cài qua winget."""
        def task():
            self.log(self.log_inst, "=" * 56)
            self.log(self.log_inst, "📋 Danh sách app đã cài (winget list):")
            rc, out = run_cmd(
                "winget list --accept-source-agreements", timeout=30)
            if rc == 0 and out:
                lines = [l for l in out.splitlines()
                         if l.strip() and "---" not in l and
                            l.strip().lower() not in ("name", "")]
                for line in lines[:60]:
                    self.log(self.log_inst, f"  {line.rstrip()}")
                if len(lines) > 60:
                    self.log(self.log_inst,
                             f"  … (+{len(lines)-60} app nữa)")
                self.log(self.log_inst,
                         f"  Tổng: {len(lines)} app")
            else:
                self.log(self.log_inst,
                         "  ❌ Không lấy được danh sách — kiểm tra winget")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Install: Smart (Ninite trước, winget/web fallback) ───────

    def _sw_install_smart(self):
        """
        🚀 Cài Smart:
          1. App có Ninite → gộp 1 lần tải Ninite
          2. App không có Ninite nhưng có winget → winget install
          3. App không có cả hai → mở web
        """
        selected = [sw for sw in SOFTWARE_CATALOG
                    if self.sw_install_vars.get(sw["key"], tk.BooleanVar()).get()]
        if not selected:
            messagebox.showwarning("Chưa chọn", "Chưa tick app nào!"); return

        ninite_apps = [sw for sw in selected if sw.get("ninite")]
        winget_apps = [sw for sw in selected
                       if not sw.get("ninite") and sw.get("winget")]
        web_apps    = [sw for sw in selected
                       if not sw.get("ninite") and not sw.get("winget")]

        # Build confirm message
        lines = [f"🚀 Cài {len(selected)} app — phân luồng tự động:\n"]
        if ninite_apps:
            lines.append(f"⭐ Ninite ({len(ninite_apps)} app):")
            for sw in ninite_apps:
                lines.append(f"  • {sw['icon']} {sw['name']}")
        if winget_apps:
            lines.append(f"\n📦 winget ({len(winget_apps)} app):")
            for sw in winget_apps:
                lines.append(f"  • {sw['icon']} {sw['name']}")
        if web_apps:
            lines.append(f"\n🌐 Mở web ({len(web_apps)} app):")
            for sw in web_apps:
                lines.append(f"  • {sw['icon']} {sw['name']}")
        lines.append("\nTiếp tục?")

        if not messagebox.askyesno("🚀 Cài Smart", "\n".join(lines)):
            return

        def task():
            self._clear_log(self.log_inst)
            total_ok = total_fail = 0

            # ── Bước 1: Ninite ────────────────────────────────────
            if ninite_apps:
                slugs = [sw["ninite"] for sw in ninite_apps]
                url   = "https://ninite.com/" + "-".join(slugs) + "/ninite.exe"
                self.log(self.log_inst,
                         f"⭐ [{1}/{3 if winget_apps or web_apps else 1}] "
                         f"Ninite — {len(ninite_apps)} app")
                self.log(self.log_inst, f"  URL: {url}")
                self.log(self.log_inst, "  ⏳ Đang tải …")

                tmp = Path(tempfile.gettempdir())
                exe = tmp / f"ninite_{'_'.join(slugs[:4])}.exe"
                try:
                    req  = urllib.request.Request(
                        url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        exe.write_bytes(resp.read())
                    self.log(self.log_inst,
                             f"  ✅ Tải xong ({exe.stat().st_size // 1024} KB) — đang chạy …")
                    proc = subprocess.Popen(
                        str(exe), shell=False,
                        creationflags=subprocess.CREATE_NEW_CONSOLE)
                    self.log(self.log_inst,
                             f"  PID={proc.pid} | Chờ Ninite hoàn tất …")
                    proc.wait(timeout=1800)
                    if proc.returncode == 0:
                        total_ok += len(ninite_apps)
                        self.log(self.log_inst,
                                 f"  ✅ Ninite xong! ({len(ninite_apps)} app)")
                    else:
                        self.log(self.log_inst,
                                 f"  ⚠ Ninite rc={proc.returncode}")
                except subprocess.TimeoutExpired:
                    self.log(self.log_inst,
                             "  ⚠ Timeout 30 phút — kiểm tra cửa sổ Ninite")
                except Exception as e:
                    self.log(self.log_inst, f"  ❌ Ninite lỗi: {e}")
                    self.log(self.log_inst, "  → Mở trang Ninite trên web …")
                    webbrowser.open(f"https://ninite.com/{'-'.join(slugs)}/")
                    total_fail += len(ninite_apps)

            # ── Bước 2: winget ────────────────────────────────────
            if winget_apps:
                self.log(self.log_inst, "─" * 56)
                self.log(self.log_inst,
                         f"📦 winget — {len(winget_apps)} app")
                ok = fail = 0
                for sw in winget_apps:
                    self.log(self.log_inst,
                             f"  ▶ {sw['icon']} {sw['name']} …")
                    cmd = (f'winget install --id {sw["winget"]} '
                           f'--accept-package-agreements '
                           f'--accept-source-agreements -e --silent')
                    code, out = run_cmd(cmd, timeout=300)
                    # rc=0 cài OK | rc=-1978335189 already installed
                    ALREADY = -1978335189
                    if code == 0:
                        ok += 1; total_ok += 1
                        self.log(self.log_inst,
                                 f"    ✅ {sw['name']}")
                    elif code == ALREADY:
                        ok += 1; total_ok += 1
                        self.log(self.log_inst,
                                 f"    ✅ {sw['name']} (đã có sẵn)")
                    else:
                        fail += 1; total_fail += 1
                        self.log(self.log_inst,
                                 f"    ❌ {sw['name']} rc={code} → mở web")
                        webbrowser.open(sw["url"])
                    time.sleep(0.3)
                self.log(self.log_inst,
                         f"  winget: OK={ok} FAIL={fail}")

            # ── Bước 3: Web fallback ─────────────────────────────
            if web_apps:
                self.log(self.log_inst, "─" * 56)
                self.log(self.log_inst,
                         f"🌐 Mở web — {len(web_apps)} app")
                for sw in web_apps:
                    webbrowser.open(sw["url"])
                    self.log(self.log_inst,
                             f"  🌐 {sw['icon']} {sw['name']}")
                    time.sleep(0.4)

            # ── Kết quả ──────────────────────────────────────────
            self.log(self.log_inst, "=" * 56)
            self.log(self.log_inst,
                     f"🏁 Hoàn tất!  ✅ {total_ok}  ❌ {total_fail}")
            # [SESSION v5.17]
            if total_ok:
                names = ", ".join(
                    sw["name"] for sw in
                    [s for s in SOFTWARE_CATALOG
                     if self.sw_install_vars.get(s["key"], tk.BooleanVar()).get()][:8]
                )
                session_record("install", f"Cài phần mềm: {names}",
                               "success" if total_fail == 0 else "warning",
                               f"OK={total_ok} FAIL={total_fail}")
            self.root.after(0, lambda: messagebox.showinfo(
                "Cài Smart xong!",
                f"✅ OK: {total_ok} app\n"
                f"{'❌ Lỗi: ' + str(total_fail) + ' app (đã mở web)' if total_fail else ''}\n"
                f"{'🌐 Web: ' + str(len(web_apps)) + ' app đã mở browser' if web_apps else ''}"))

            # Refresh installed status labels
            self._inst_scan_installed()

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Install: Ninite only ──────────────────────────────────────

    def _sw_install_ninite(self):
        selected  = [sw for sw in SOFTWARE_CATALOG
                     if self.sw_install_vars.get(sw["key"], tk.BooleanVar()).get()]
        if not selected:
            messagebox.showwarning("Chưa chọn", "Chưa tick app nào!"); return

        ninite_apps = [sw for sw in selected if sw.get("ninite")]
        no_ninite   = [sw for sw in selected if not sw.get("ninite")]

        if not ninite_apps:
            messagebox.showwarning(
                "Không có app Ninite",
                "Các app đã chọn không có trên Ninite.\n"
                "Dùng [🚀 Cài Smart] hoặc [✅ winget].")
            return

        slugs = [sw["ninite"] for sw in ninite_apps]
        url   = "https://ninite.com/" + "-".join(slugs) + "/ninite.exe"
        lines = [f"⭐ Cài {len(ninite_apps)} app qua Ninite:"]
        for sw in ninite_apps:
            lines.append(f"  • {sw['icon']} {sw['name']}")
        if no_ninite:
            lines.append(f"\n⚠ {len(no_ninite)} app không có Ninite (bỏ qua):")
            for sw in no_ninite:
                lines.append(f"  • {sw['icon']} {sw['name']}")
        lines += [f"\nURL: {url}\n\nTiếp tục?"]
        if not messagebox.askyesno("⭐ Ninite", "\n".join(lines)):
            return

        def task():
            self._clear_log(self.log_inst)
            self.log(self.log_inst, f"⭐ Ninite — {len(ninite_apps)} app")
            self.log(self.log_inst, f"  URL: {url}")
            self.log(self.log_inst, "  ⏳ Đang tải …")
            exe = Path(tempfile.gettempdir()) / \
                  f"ninite_{'_'.join(slugs[:4])}.exe"
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    exe.write_bytes(resp.read())
                self.log(self.log_inst,
                         f"  ✅ Tải xong ({exe.stat().st_size // 1024} KB)")
            except Exception as e:
                self.log(self.log_inst, f"  ❌ Lỗi tải: {e}")
                webbrowser.open(f"https://ninite.com/{'-'.join(slugs)}/")
                self.root.after(0, lambda: messagebox.showwarning(
                    "Lỗi", f"Không tải được Ninite.\nĐã mở trang web."))
                return

            self.log(self.log_inst, "  🚀 Chạy Ninite installer …")
            try:
                proc = subprocess.Popen(
                    str(exe), shell=False,
                    creationflags=subprocess.CREATE_NEW_CONSOLE)
                proc.wait(timeout=1800)
                self.log(self.log_inst,
                         f"  ✅ Ninite xong! rc={proc.returncode}")
            except subprocess.TimeoutExpired:
                self.log(self.log_inst, "  ⚠ Timeout 30 phút")
            except Exception as e:
                self.log(self.log_inst, f"  ❌ {e}")

            self._inst_scan_installed()

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Install: winget only ──────────────────────────────────────

    def _sw_install_winget(self):
        selected = [sw for sw in SOFTWARE_CATALOG
                    if self.sw_install_vars.get(sw["key"], tk.BooleanVar()).get()]
        if not selected:
            messagebox.showwarning("Lỗi", "Chưa chọn phần mềm nào!"); return

        can_wg  = [sw for sw in selected if sw.get("winget")]
        no_wg   = [sw for sw in selected if not sw.get("winget")]

        msg = f"📦 Cài {len(can_wg)} app qua winget"
        if no_wg:
            msg += f"\n🌐 Mở web {len(no_wg)} app (không có winget ID):\n"
            msg += ", ".join(sw["name"] for sw in no_wg)
        if not messagebox.askyesno("winget", msg + "\n\nTiếp tục?"): return

        def task():
            self._clear_log(self.log_inst)
            for sw in no_wg:
                self.log(self.log_inst, f"🌐 Mở web: {sw['name']}")
                webbrowser.open(sw["url"])
                time.sleep(0.4)
            if not can_wg: return
            self.log(self.log_inst,
                     f"📦 winget — {len(can_wg)} app …")
            self.log(self.log_inst, "─" * 56)
            ok = fail = 0
            ALREADY = -1978335189
            for sw in can_wg:
                self.log(self.log_inst,
                         f"  ▶ {sw['icon']} {sw['name']} …")
                cmd = (f'winget install --id {sw["winget"]} '
                       f'--accept-package-agreements '
                       f'--accept-source-agreements -e --silent')
                code, out = run_cmd(cmd, timeout=300)
                # Log last 3 lines output
                for line in (out or "").splitlines()[-3:]:
                    if line.strip():
                        self.log(self.log_inst, f"    {line.strip()}")
                if code == 0:
                    ok += 1
                    self.log(self.log_inst, f"    ✅ Đã cài {sw['name']}")
                elif code == ALREADY:
                    ok += 1
                    self.log(self.log_inst,
                             f"    ✅ {sw['name']} đã có sẵn")
                else:
                    fail += 1
                    self.log(self.log_inst,
                             f"    ❌ Lỗi rc={code} → mở web")
                    webbrowser.open(sw["url"])
                time.sleep(0.3)
            self.log(self.log_inst, "─" * 56)
            self.log(self.log_inst, f"🏁 Xong: ✅ {ok}  ❌ {fail}")
            self.root.after(0, lambda: messagebox.showinfo(
                "winget", f"OK={ok} | FAIL={fail}"))
            self._inst_scan_installed()

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ── Open web ─────────────────────────────────────────────────

    def _sw_open_web_selected(self):
        selected = [sw for sw in SOFTWARE_CATALOG
                    if self.sw_install_vars.get(sw["key"], tk.BooleanVar()).get()]
        if not selected:
            messagebox.showwarning("Lỗi", "Chưa chọn phần mềm nào!"); return
        for sw in selected:
            webbrowser.open(sw["url"])
            self.log(self.log_inst,
                     f"🌐 {sw['icon']} {sw['name']} → {sw['url']}")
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
