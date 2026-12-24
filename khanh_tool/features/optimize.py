from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from khanh_tool.core.command_runner import runner
from khanh_tool.core.constants import C
from khanh_tool.core.logger import log_event
from khanh_tool.core.models import OptAction, session_record
from khanh_tool.core.system import fmt_size, get_dir_size, is_admin
from khanh_tool.services import optimize_undo


def run_cmd(cmd, timeout=180, _silent=False):
    r = runner.cmd_str(cmd, timeout=timeout)
    return r.returncode, r.output


def run_ps(script, timeout=180):
    r = runner.ps(script, timeout=timeout)
    return r.returncode, r.output


class OptimizeMixin:
    """Tab Tối ưu: giao diện gọn, nhóm theo danh mục, quét khả thi và hoàn tác."""

    # ════════════════════════════════════════════════════════════════════
    # UI: tab "Tự động" (hồ sơ) + tab theo nhóm; log chung bên phải
    # ════════════════════════════════════════════════════════════════════
    _OPT_AUTO = "⚡ Tự động"

    def _build_optimize_tab(self, tab, bot=None):
        from khanh_tool.core.optimize_catalog import OPT_PRESETS
        f, bot = self._scrollable(tab, bot)
        px = self._px
        self._opt_presets = OPT_PRESETS
        self._opt_by_key = {a.key: a for a in self.opt_actions}
        self._opt_badges = {}
        self._opt_undo_btns = {}
        self._opt_feas: dict[str, tuple[str, str]] = {}
        self._opt_state: dict[str, str] = {}
        self._opt_dots: dict[str, tk.Label] = {}
        self._opt_preset_key = OPT_PRESETS[0]["key"]
        for a in self.opt_actions:
            self.opt_vars.setdefault(a.key, tk.BooleanVar(value=False))

        # ── Header ─────────────────────────────────────────────
        head = tk.Frame(f, bg=C["panel"])
        head.pack(fill=tk.X, padx=px(14), pady=(px(12), 0))
        left = tk.Frame(head, bg=C["panel"])
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(left, text="Tối ưu", bg=C["panel"], fg=C["text"],
                 font=self._flbb).pack(anchor="w")
        self._opt_feasibility_lbl = tk.StringVar(
            value="Tinh chỉnh Windows an toàn theo nhóm — chọn hồ sơ hoặc từng mục")
        tk.Label(left, textvariable=self._opt_feasibility_lbl, bg=C["panel"],
                 fg=C["text_dim"], font=self._fd).pack(anchor="w")
        self._btn(head, "🧠 Đề xuất", self._opt_scan_recommend, side=tk.RIGHT)
        self._btn(head, "🔍 Quét khả thi", self._opt_run_feasibility, side=tk.RIGHT)

        # ── Tab strip ──────────────────────────────────────────
        strip = tk.Frame(f, bg=C["panel"])
        strip.pack(fill=tk.X, padx=px(14), pady=(px(10), 0))
        tk.Frame(f, bg=C["border"], height=1).pack(fill=tk.X, padx=px(14))
        cats = []
        for a in self.opt_actions:
            if a.category not in cats:
                cats.append(a.category)
        self._opt_cat_var = tk.StringVar(value=self._OPT_AUTO)
        self._opt_cat_buttons: dict[str, tuple[tk.Label, tk.Frame]] = {}
        for name in [self._OPT_AUTO] + cats:
            cell = tk.Frame(strip, bg=C["panel"])
            cell.pack(side=tk.LEFT, padx=(0, px(14)))
            lbl = tk.Label(cell, text=name, bg=C["panel"], fg=C["text_dim"],
                           font=self._fn, cursor="hand2", pady=px(4))
            lbl.pack()
            line = tk.Frame(cell, bg=C["panel"], height=2)
            line.pack(fill=tk.X)
            lbl.bind("<Button-1>", lambda _e, n=name: self._opt_set_category(n))
            self._opt_cat_buttons[name] = (lbl, line)

        # ── Body: trái (danh sách) | phải (chi tiết + log) ─────
        body = tk.Frame(f, bg=C["panel"])
        body.pack(fill=tk.BOTH, expand=True, padx=px(10), pady=(px(10), px(4)))
        body.columnconfigure(0, weight=5, uniform="opt")
        body.columnconfigure(1, weight=6, uniform="opt")
        self._opt_list_host = tk.Frame(body, bg=C["panel"])
        self._opt_list_host.grid(row=0, column=0, sticky="nsew", padx=(px(4), px(6)))
        right = tk.Frame(body, bg=C["panel"])
        right.grid(row=0, column=1, sticky="nsew", padx=(px(6), px(4)))
        self._opt_detail_host = tk.Frame(right, bg=C["panel"])
        self._opt_detail_host.pack(fill=tk.X)
        log_box = tk.Frame(right, bg=C["card"], highlightthickness=1,
                           highlightbackground=C["border"])
        log_box.pack(fill=tk.BOTH, expand=True, pady=(px(8), 0))
        tk.Label(log_box, text="  Nhật ký tối ưu", bg=C["card"], fg=C["text_dim"],
                 font=self._fdb, anchor="w").pack(fill=tk.X, pady=(px(6), 0))
        self.log_opt = self._log_widget(log_box, color="#a3e635", height=12)

        # ── Bottom bar ─────────────────────────────────────────
        self._btn(bot, "🗑 Xóa log", lambda: self._clear_log(self.log_opt))
        self._btn(bot, "Bỏ chọn", self._opt_select_none)
        self._btn(bot, "Chọn an toàn", self._opt_select_safe)
        self._btn(bot, "↩ Hoàn tác mục đã chọn", self._opt_run_undo_all_selected, side=tk.RIGHT)
        self._btn(bot, "🚀 Chạy mục đã chọn", self._opt_run_selected, accent=True, side=tk.RIGHT)
        self._opt_dry_var = tk.BooleanVar(value=False)
        self._opt_rp_var = tk.BooleanVar(value=True)
        for text, var in (("Chạy thử (không thực thi)", self._opt_dry_var),
                          ("Tạo điểm khôi phục", self._opt_rp_var)):
            tk.Checkbutton(bot, text=text, variable=var,
                           bg=C["sidebar"], fg=C["text"], selectcolor=C["card"],
                           activebackground=C["sidebar"], activeforeground=C["text"],
                           font=self._fd).pack(side=tk.RIGHT, padx=px(4))

        self._opt_apply_preset(self._opt_preset_key)
        self._opt_set_category(self._OPT_AUTO)

    # ── Tabs ─────────────────────────────────────────────────────────────
    def _opt_set_category(self, name: str):
        self._opt_cat_var.set(name)
        for n, (lbl, line) in self._opt_cat_buttons.items():
            active = n == name
            lbl.configure(fg=C["accent"] if active else C["text_dim"],
                          font=self._fnb if active else self._fn)
            line.configure(bg=C["accent"] if active else C["panel"])
        self._opt_render_actions()

    def _opt_render_actions(self):
        for host in (self._opt_list_host, self._opt_detail_host):
            for w in host.winfo_children():
                w.destroy()
        self._opt_badges.clear()
        self._opt_undo_btns.clear()
        self._opt_dots.clear()
        if self._opt_cat_var.get() == self._OPT_AUTO:
            self._opt_render_presets()
        else:
            self._opt_render_category(self._opt_cat_var.get())

    # ── Tab "Tự động": danh sách hồ sơ + chi tiết ────────────────────────
    def _opt_render_presets(self):
        px = self._px
        for p in self._opt_presets:
            active = p["key"] == self._opt_preset_key
            bg = C["accentbg"] if active else C["card"]
            card = tk.Frame(self._opt_list_host, bg=bg, cursor="hand2",
                            highlightthickness=1,
                            highlightbackground=C["accent"] if active else C["border"])
            card.pack(fill=tk.X, pady=(0, px(6)))
            warn = any(self._opt_by_key[k].risk != "safe" for k in p["actions"])
            top = tk.Frame(card, bg=bg)
            top.pack(fill=tk.X, padx=px(12), pady=(px(9), 0))
            tk.Label(top, text=f"{p['icon']}  {p['title']}", bg=bg, fg=C["text"],
                     font=self._fb).pack(side=tk.LEFT)
            if warn:
                tk.Label(top, text="Có mục cẩn thận", bg=bg, fg=C["warning"],
                         font=self._fd).pack(side=tk.RIGHT)
            tk.Label(card, text=p["short"], bg=bg, fg=C["text_dim"], font=self._fd,
                     anchor="w").pack(fill=tk.X, padx=px(12), pady=(px(3), 0))
            tk.Label(card, text=f"{len(p['actions'])} bước  ·  ~{p['time']}", bg=bg,
                     fg=C["text_dim"], font=self._fd, anchor="w").pack(
                         fill=tk.X, padx=px(12), pady=(px(3), px(9)))
            for w in [card] + list(card.winfo_children()) + list(top.winfo_children()):
                w.bind("<Button-1>", lambda _e, k=p["key"]: self._opt_pick_preset(k))
        self._opt_render_preset_detail()

    def _opt_pick_preset(self, key: str):
        if getattr(self, "_opt_running", False):
            return
        self._opt_apply_preset(key)
        self._opt_render_actions()

    def _opt_apply_preset(self, key: str):
        """Chọn đúng các mục của hồ sơ (bỏ chọn phần còn lại)."""
        self._opt_preset_key = key
        p = next(x for x in self._opt_presets if x["key"] == key)
        want = set(p["actions"])
        for k, v in self.opt_vars.items():
            v.set(k in want)

    def _opt_render_preset_detail(self):
        px = self._px
        p = next(x for x in self._opt_presets if x["key"] == self._opt_preset_key)
        box = tk.Frame(self._opt_detail_host, bg=C["card"], highlightthickness=1,
                       highlightbackground=C["border"])
        box.pack(fill=tk.X)
        top = tk.Frame(box, bg=C["card"])
        top.pack(fill=tk.X, padx=px(14), pady=(px(12), px(4)))
        tk.Label(top, text=f"{p['icon']}  {p['title']}", bg=C["card"], fg=C["text"],
                 font=self._flb).pack(side=tk.LEFT)
        self._btn(top, "▶ Bắt đầu", self._opt_run_selected, accent=True, side=tk.RIGHT)
        tk.Label(box, text=p["desc"], bg=C["card"], fg=C["text"], font=self._fn,
                 anchor="w", justify=tk.LEFT, wraplength=px(430)).pack(
                     fill=tk.X, padx=px(14))
        tk.Label(box, text=f"Khoảng {p['time']}    {len(p['actions'])} bước    "
                           "Bỏ tích để loại bước không muốn chạy",
                 bg=C["card"], fg=C["text_dim"], font=self._fd, anchor="w").pack(
                     fill=tk.X, padx=px(14), pady=(px(8), px(6)))
        steps = tk.Frame(box, bg=C["card2"])
        steps.pack(fill=tk.X, padx=px(14), pady=(0, px(14)))
        for i, key in enumerate(p["actions"]):
            act = self._opt_by_key[key]
            row = tk.Frame(steps, bg=C["card2"])
            row.pack(fill=tk.X)
            if i:
                tk.Frame(steps, bg=C["border"], height=1).place(in_=row, relx=0, rely=0,
                                                                 relwidth=1)
            tk.Checkbutton(row, variable=self.opt_vars[key], bg=C["card2"],
                           activebackground=C["card2"], selectcolor=C["panel"],
                           cursor="hand2").pack(side=tk.LEFT, padx=(px(4), 0))
            dot = tk.Label(row, bg=C["card2"], font=self._fn, width=2)
            dot.pack(side=tk.LEFT)
            self._opt_dots[key] = dot
            self._opt_paint_dot(key)
            title = act.title.split(" ", 1)[1] if " " in act.title else act.title
            tk.Label(row, text=title, bg=C["card2"], fg=C["text"], font=self._fn,
                     anchor="w").pack(side=tk.LEFT, pady=px(4))
            cat = act.category.split(" ", 1)[-1]
            tk.Label(row, text=cat, bg=C["card2"], fg=C["text_dim"],
                     font=self._fd).pack(side=tk.RIGHT, padx=px(8))
            if act.risk != "safe":
                tk.Label(row, text="Cẩn thận", bg=C["card2"], fg=C["warning"],
                         font=self._fd).pack(side=tk.RIGHT)

    _DOT = {"": ("○", "text_dim"), "run": ("◐", "accent"), "ok": ("✔", "success"),
            "fail": ("✖", "danger"), "skip": ("⏭", "text_dim")}

    def _opt_paint_dot(self, key: str):
        dot = self._opt_dots.get(key)
        if dot is not None and dot.winfo_exists():
            sym, col = self._DOT.get(self._opt_state.get(key, ""), self._DOT[""])
            dot.configure(text=sym, fg=C[col])

    def _opt_set_state(self, key: str, state: str):
        """Gọi từ worker thread — cập nhật chấm trạng thái trên main thread."""
        self._opt_state[key] = state
        self.root.after(0, lambda: self._opt_paint_dot(key))

    # ── Tab theo nhóm: danh sách từng mục ────────────────────────────────
    def _opt_render_category(self, cat: str):
        px = self._px
        RISK_FG = {"safe": C["success"], "warn": C["warning"], "danger": C["danger"]}
        RISK_LBL = {"safe": "An toàn", "warn": "Cẩn thận", "danger": "Rủi ro"}
        acts = [a for a in self.opt_actions if a.category == cat]
        for act in acts:
            card = tk.Frame(self._opt_list_host, bg=C["card"], highlightthickness=1,
                            highlightbackground=C["border"])
            card.pack(fill=tk.X, pady=(0, px(6)))
            tk.Checkbutton(card, variable=self.opt_vars[act.key], bg=C["card"],
                           activebackground=C["card"], selectcolor=C["panel"],
                           cursor="hand2").pack(side=tk.LEFT, anchor="n",
                                                padx=(px(6), 0), pady=px(8))
            info = tk.Frame(card, bg=C["card"])
            info.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=px(8))
            tk.Label(info, text=act.title, bg=C["card"], fg=C["text"], font=self._fnb,
                     anchor="w").pack(fill=tk.X)
            tk.Label(info, text=act.desc, bg=C["card"], fg=C["text_dim"], font=self._fd,
                     anchor="w", justify=tk.LEFT, wraplength=px(330)).pack(fill=tk.X)
            meta = tk.Label(info, bg=C["card"], fg=C["text_dim"], font=self._fd, anchor="w",
                            text=f"⏱ {act.estimated_time}" +
                                 ("   ·   Cần Admin" if act.requires_admin else ""))
            meta.pack(fill=tk.X, pady=(px(2), 0))
            side = tk.Frame(card, bg=C["card"])
            side.pack(side=tk.RIGHT, anchor="n", padx=px(8), pady=px(8))
            tk.Label(side, text=RISK_LBL.get(act.risk, act.risk), bg=C["card"],
                     fg=RISK_FG.get(act.risk, C["text"]), font=self._fdb).pack(anchor="e")
            txt, fg = self._opt_feas.get(act.key, ("", C["text_dim"]))
            badge = tk.Label(side, text=txt, bg=C["card"], fg=fg, font=self._fd)
            badge.pack(anchor="e")
            self._opt_badges[act.key] = badge
            if act.can_revert:
                b = tk.Label(side, text="↩ Hoàn tác", bg=C["card"], fg=C["danger"],
                             font=self._fd, cursor="hand2")
                b.pack(anchor="e", pady=(px(4), 0))
                b.bind("<Button-1>", lambda _e, a=act: self._opt_run_undo(a))
                self._opt_undo_btns[act.key] = b

        box = tk.Frame(self._opt_detail_host, bg=C["card"], highlightthickness=1,
                       highlightbackground=C["border"])
        box.pack(fill=tk.X)
        n_sel = sum(1 for a in self.opt_actions if self.opt_vars[a.key].get())
        tk.Label(box, text=cat, bg=C["card"], fg=C["text"], font=self._flb,
                 anchor="w").pack(fill=tk.X, padx=px(14), pady=(px(12), px(2)))
        tk.Label(box, text=f"{len(acts)} mục trong nhóm  ·  đang chọn {n_sel} mục (mọi nhóm)",
                 bg=C["card"], fg=C["text_dim"], font=self._fd, anchor="w").pack(
                     fill=tk.X, padx=px(14))
        row = tk.Frame(box, bg=C["card"])
        row.pack(fill=tk.X, padx=px(10), pady=px(10))
        self._btn(row, "Chọn cả nhóm", lambda: self._opt_select_cat(cat, True))
        self._btn(row, "Bỏ nhóm", lambda: self._opt_select_cat(cat, False))
        self._btn(row, "▶ Chạy mục đã chọn", self._opt_run_selected, accent=True,
                  side=tk.RIGHT)

    def _opt_select_cat(self, cat: str, value: bool):
        for a in self.opt_actions:
            if a.category == cat:
                self.opt_vars[a.key].set(value)
        self._opt_render_actions()

    # ── Selection helpers ───────────────────────────────────────────────
    def _opt_select_all(self):
        for v in self.opt_vars.values():
            v.set(True)

    def _opt_select_none(self):
        for v in self.opt_vars.values():
            v.set(False)

    def _opt_select_safe(self):
        for act in self.opt_actions:
            v = self.opt_vars.get(act.key)
            if v:
                v.set(act.risk == "safe")
        self.log(self.log_opt, "✅ Đã chọn các mục an toàn.")
        self._opt_render_actions()

    # ── Feasibility ─────────────────────────────────────────────────────
    def _opt_run_feasibility(self):
        def task():
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, "🔍 Quét khả thi các mục tối ưu...")
            admin = is_admin()
            ok_cnt = warn_cnt = skip_cnt = fail_cnt = 0
            for act in self.opt_actions:
                badge = self._opt_badges.get(act.key)
                var = self.opt_vars.get(act.key)
                txt, fg = "✅ Khả thi", "#4ade80"

                if act.requires_admin and not admin:
                    txt, fg = "❌ Cần Admin", "#f87171"
                    fail_cnt += 1
                    if var: self.root.after(0, lambda v=var: v.set(False))
                elif act.feasibility_check is not None:
                    try:
                        feasible, reason = act.feasibility_check(lambda m: self.log(self.log_opt, f"  {m}"))
                    except Exception as e:
                        feasible, reason = False, str(e)
                    if feasible:
                        ok_cnt += 1
                    else:
                        is_skip = any(w in (reason or "").lower() for w in ["không tồn tại", "không tìm thấy", "không cài", "skip", "bỏ qua", "đã tắt"])
                        if is_skip:
                            txt, fg, skip_cnt = "⏭ Bỏ qua", "#94a3b8", skip_cnt + 1
                        else:
                            txt, fg, warn_cnt = "⚠ Hạn chế", "#fbbf24", warn_cnt + 1
                        if var: self.root.after(0, lambda v=var: v.set(False))
                        self.log(self.log_opt, f"  {txt} {act.title}: {reason}")
                else:
                    ok_cnt += 1

                self._opt_feas[act.key] = (txt, fg)
                if badge:
                    self.root.after(0, lambda b=badge, t=txt, c=fg: b.winfo_exists() and b.configure(text=t, fg=c))

            summary = f"✅ {ok_cnt} khả thi | ⚠ {warn_cnt} hạn chế | ⏭ {skip_cnt} bỏ qua | ❌ {fail_cnt} cần Admin"
            self.log(self.log_opt, summary)
            self.root.after(0, lambda s=summary: self._opt_feasibility_lbl.set(s))

        self._opt_run_bg(task)

    # ── Smart recommendation ────────────────────────────────────────────
    def _opt_scan_recommend(self):
        def task():
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, "🧠 Đang phân tích để đề xuất...")
            rec = set()
            admin = is_admin()

            try:
                import tempfile as _tf
                temp_size = get_dir_size(Path(os.environ.get("TEMP", _tf.gettempdir())))
            except Exception:
                temp_size = 0
            if temp_size > 200 * 1024 * 1024:
                rec.add("cleanup_temp")
                self.log(self.log_opt, f"  • Temp lớn ({fmt_size(temp_size)}): đề xuất dọn Temp")

            try:
                pf = Path(r"C:\Windows\Prefetch")
                if pf.exists():
                    old = [p for p in pf.glob("*.pf") if (time.time() - p.stat().st_mtime) > 30*86400]
                    if len(old) > 20:
                        rec.add("cleanup_prefetch")
            except Exception:
                pass

            rc_dt, out_dt = run_cmd("sc query DiagTrack", timeout=5)
            if rc_dt == 0 and "RUNNING" in (out_dt or "").upper():
                rec.update({"disable_diagtrack_svc", "disable_telemetry"})
            rec.add("flush_dns")

            if not admin:
                rec = {k for k in rec if not any(a.key == k and a.requires_admin for a in self.opt_actions)}

            def _apply():
                for k, v in self.opt_vars.items():
                    v.set(k in rec)
                self.log(self.log_opt, f"✅ Đã chọn {len(rec)} mục đề xuất.")
                self._opt_render_actions()
            self.root.after(0, _apply)

        self._opt_run_bg(task)

    # ── Run selected ────────────────────────────────────────────────────
    def _opt_run_selected(self):
        if getattr(self, "_is_winpe", False):
            messagebox.showwarning("WinPE", "Dùng sau khi cài Windows xong.")
            return
        selected = [a for a in self.opt_actions if self.opt_vars.get(a.key, tk.BooleanVar()).get()]
        if not selected:
            messagebox.showwarning("Chưa chọn", "Chưa chọn mục nào để tối ưu!")
            return
        if self._opt_dry_var.get():
            self._opt_run_bg(lambda: self._opt_dry_run(selected))
            return

        need_admin = [a.title for a in selected if a.requires_admin]
        if need_admin and not is_admin():
            if not messagebox.askyesno("Cần Admin", "Một số mục cần quyền Admin và có thể thất bại:\n\n" + "\n".join(f"• {t}" for t in need_admin[:12]) + "\n\nVẫn tiếp tục?"):
                return
        danger = [a for a in selected if a.risk in ("warn", "danger")]
        if danger and not messagebox.askyesno("Xác nhận", "Có mục cẩn thận/rủi ro:\n\n" + "\n".join(f"• {a.title}" for a in danger[:12]) + "\n\nTiếp tục?"):
            return
        if not messagebox.askyesno("Xác nhận tối ưu", f"Sẽ chạy {len(selected)} mục tối ưu.\n\nTiếp tục?"):
            return

        def task():
            self._clear_log(self.log_opt)
            self.log(self.log_opt, f"🚀 Bắt đầu tối ưu: {len(selected)} mục")
            ok = fail = skip = 0
            start = time.time()

            if self._opt_rp_var.get() and is_admin():
                self.log(self.log_opt, "  🛡 Đang tạo điểm khôi phục hệ thống…")
                try:
                    from khanh_tool.services import system_svc
                    rp_ok = system_svc.create_restore_point("KhanhTool: Toi uu Windows")
                except Exception:
                    rp_ok = False
                self.log(self.log_opt, "  ✅ Đã tạo điểm khôi phục" if rp_ok else
                         "  ⚠ Không tạo được điểm khôi phục (System Restore tắt, "
                         "hoặc Windows giới hạn 1 điểm/24h) — vẫn tiếp tục")
                session_record("optimize", "Tạo điểm khôi phục",
                               "success" if rp_ok else "warning")
            elif self._opt_rp_var.get():
                self.log(self.log_opt, "  ⚠ Cần quyền Admin để tạo điểm khôi phục — bỏ qua")

            # Snapshot important registry keys
            try:
                # Khong de trong %TEMP%: muc "Don %TEMP%" se xoa mat
                snap_dir = optimize_undo.store_path().with_name("reg_du_phong")
                snap_dir.mkdir(parents=True, exist_ok=True)
                ts = time.strftime("%Y%m%d_%H%M%S")
                keys = [
                    r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                    r"HKCU\Control Panel\Desktop",
                    r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                    r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                ]
                saved = 0
                for i, k in enumerate(keys):
                    out = snap_dir / f"KhanhTool_Snap_{ts}_{i}.reg"
                    saved += runner.cmd(["reg", "export", k, str(out), "/y"], timeout=15).ok
                self.log(self.log_opt, f"  💾 Đã export {saved}/{len(keys)} khoá registry: "
                                       f"{snap_dir}\\KhanhTool_Snap_{ts}_*.reg")
            except Exception as e:
                self.log(self.log_opt, f"  ⚠ Không tạo được snapshot: {e}")

            self._opt_running = True
            for a in selected:
                self._opt_set_state(a.key, "")
            for i, act in enumerate(selected, 1):
                self.log(self.log_opt, "─" * 56)
                self.log(self.log_opt, f"[{i}/{len(selected)}] {act.title}")
                self._opt_set_state(act.key, "run")
                if act.requires_admin and not is_admin():
                    self.log(self.log_opt, "  ⏭ Bỏ qua: cần Admin")
                    self._opt_set_state(act.key, "skip")
                    skip += 1
                    continue
                if act.feasibility_check is not None:
                    try:
                        feasible, reason = act.feasibility_check(lambda m: self.log(self.log_opt, f"  {m}"))
                        if not feasible:
                            self.log(self.log_opt, f"  ⏭ Bỏ qua: {reason}")
                            self._opt_set_state(act.key, "skip")
                            skip += 1
                            continue
                    except Exception:
                        pass
                t0 = time.time()
                try:
                    if not optimize_undo.before_run(act.key):
                        self.log(self.log_opt, "  ⚠ Không đọc được hết giá trị cũ — phần thiếu "
                                               "khi hoàn tác sẽ về mặc định Windows")
                except Exception as e:
                    self.log(self.log_opt, f"  ⚠ Không lưu được giá trị cũ: {e}")
                try:
                    good = act.run(lambda m: self.log(self.log_opt, m))
                except Exception as e:
                    self.log(self.log_opt, f"  ❌ Exception: {e}")
                    good = False
                try:
                    optimize_undo.after_run(act.key)
                except Exception as e:
                    self.log(self.log_opt, f"  ⚠ Không cập nhật được bản lưu hoàn tác: {e}")
                self._opt_set_state(act.key, "ok" if good else "fail")
                if good:
                    ok += 1
                    session_record("optimize", act.title, "success", f"{act.category}|{act.risk}")
                    self.log(self.log_opt, f"  ✅ Xong ({time.time()-t0:.1f}s)")
                else:
                    fail += 1
                    session_record("optimize", act.title, "failed", f"{act.category}|{act.risk}")
                    self.log(self.log_opt, f"  ❌ Thất bại ({time.time()-t0:.1f}s)")

            self._opt_running = False
            elapsed = int(time.time() - start)
            self.log(self.log_opt, "═" * 56)
            self.log(self.log_opt, f"🏁 Hoàn tất trong {elapsed}s | ✅ {ok} | ⏭ {skip} | ❌ {fail}")
            self.root.after(0, lambda: messagebox.showinfo("Tối ưu hoàn tất", f"Thành công: {ok}\nBỏ qua: {skip}\nThất bại: {fail}\n\n{'Khởi động lại máy để áp dụng đầy đủ.' if ok else ''}"))

        self._opt_run_bg(task)

    def _opt_dry_run(self, selected):
        """Chỉ liệt kê lệnh sẽ chạy, không thực thi gì."""
        self._clear_log(self.log_opt)
        self.log(self.log_opt, f"🧪 CHẠY THỬ: {len(selected)} mục — không thay đổi gì trên máy")
        admin = is_admin()
        for i, act in enumerate(selected, 1):
            self.log(self.log_opt, "─" * 56)
            risk = OptAction.RISK_LABELS.get(act.risk, act.risk)
            self.log(self.log_opt, f"[{i}/{len(selected)}] {act.title}  ({act.category} · {risk})")
            if act.requires_admin and not admin:
                self.log(self.log_opt, "  ⏭ Sẽ bị bỏ qua: cần Admin")
            for line in act.describe()[:20] or ["(không có mô tả lệnh)"]:
                self.log(self.log_opt, f"  {line[:160]}")
            self.log(self.log_opt, "  ↩ Có thể hoàn tác" if act.can_revert else "  ⚠ Không hỗ trợ hoàn tác")
        self.log(self.log_opt, "═" * 56)
        self.log(self.log_opt, "🧪 Kết thúc chạy thử. Bỏ chọn 'Chạy thử' để thực thi thật.")

    # ── Undo ────────────────────────────────────────────────────────────
    def _opt_run_undo(self, act: OptAction):
        if not act.can_revert:
            messagebox.showinfo("Hoàn tác", f"'{act.title}' không hỗ trợ hoàn tác.")
            return
        if act.requires_admin and not is_admin():
            messagebox.showwarning("Cần Admin", "Mục này cần quyền Administrator để hoàn tác.")
            return
        rec = optimize_undo.get_record(act.key)
        if rec:
            note = f"Trả về giá trị của máy đã lưu lúc {rec['taken']}."
        elif act.key in optimize_undo.TARGETS:
            note = "Chưa lưu giá trị cũ của máy này: sẽ đặt về mặc định Windows."
        else:
            note = "Mục này không lưu được giá trị cũ, chỉ chạy bước hoàn tác có sẵn."
        if not messagebox.askyesno("Hoàn tác", f"Hoàn tác mục:\n\n{act.title}\n\n{note}\n\nTiếp tục?"):
            return

        def task():
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, f"↩ Hoàn tác: {act.title}")
            btn = self._opt_undo_btns.get(act.key)
            if btn:
                self.root.after(0, lambda: btn.configure(text="...", state=tk.DISABLED))
            try:
                ok = optimize_undo.restore(act.key, act.revert, lambda m: self.log(self.log_opt, m))
            except Exception as e:
                ok = False
                self.log(self.log_opt, f"  ❌ {e}")
            if btn:
                self.root.after(0, lambda: btn.configure(text=("✅ Đã hoàn tác" if ok else "❌ Lỗi"), state=tk.NORMAL))
                self.root.after(2500, lambda: btn.configure(text="↩ Hoàn tác"))
            self.log(self.log_opt, "  ✅ Hoàn tác xong" if ok else "  ❌ Hoàn tác thất bại")

        self._opt_run_bg(task)

    def _opt_run_undo_all_selected(self):
        selected = [a for a in self.opt_actions if self.opt_vars.get(a.key, tk.BooleanVar()).get() and a.can_revert]
        if not selected:
            messagebox.showinfo("Hoàn tác", "Không có mục đã chọn nào hỗ trợ hoàn tác.")
            return
        no_rec = [a.title for a in selected if not optimize_undo.get_record(a.key)]
        note = ("\n\nChưa lưu giá trị cũ, sẽ dùng bước hoàn tác mặc định:\n"
                + "\n".join(f"• {t}" for t in no_rec[:12])
                + (f"\n… và {len(no_rec) - 12} mục nữa" if len(no_rec) > 12 else "")) if no_rec else ""
        if not messagebox.askyesno("Hoàn tác", f"Hoàn tác {len(selected)} mục đã chọn?{note}\n\nTiếp tục?"):
            return

        def task():
            ok = fail = 0
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, f"↩ Hoàn tác {len(selected)} mục...")
            for a in reversed(selected):  # nguoc thu tu chay
                self.log(self.log_opt, f"↩ {a.title}")
                try:
                    good = optimize_undo.restore(a.key, a.revert, lambda m: self.log(self.log_opt, m))
                except Exception as e:
                    good = False
                    self.log(self.log_opt, f"  ❌ {a.title}: {e}")
                ok += 1 if good else 0
                fail += 0 if good else 1
            self.log(self.log_opt, f"↩ Kết quả hoàn tác: ✅ {ok} | ❌ {fail}")
            self.root.after(0, lambda: messagebox.showinfo("Hoàn tác", f"Thành công: {ok}\nThất bại: {fail}"))

        self._opt_run_bg(task)

    def _opt_run_bg(self, fn):
        """Run optimize task in background, compatible with app TaskQueue helpers."""
        try:
            # App-level helper: _run_in_bg(slot, fn, ...)
            if hasattr(self, "tq") and hasattr(self.tq, "submit"):
                self.tq.submit("optimize", fn)
                return
        except TypeError:
            try:
                self.tq.submit(fn)
                return
            except Exception:
                pass
        except Exception:
            pass
        threading.Thread(target=fn, daemon=True).start()
