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


def run_cmd(cmd, timeout=180, _silent=False):
    r = runner.cmd_str(cmd, timeout=timeout)
    return r.returncode, r.output


def run_ps(script, timeout=180):
    r = runner.ps(script, timeout=timeout)
    return r.returncode, r.output


class OptimizeMixin:
    """Tab Tối ưu: giao diện gọn, nhóm theo danh mục, quét khả thi và hoàn tác."""

    def _build_optimize_tab(self, tab, bot=None):
        f, bot = self._scrollable(tab, bot)
        px = self._px

        # ── Header / status ─────────────────────────────────────────────
        top = tk.Frame(f, bg=C["card"], highlightthickness=1, highlightbackground=C["border"])
        top.pack(fill=tk.X, padx=px(6), pady=(px(6), px(4)))

        left = tk.Frame(top, bg=C["card"])
        left.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=px(8), pady=px(8))
        tk.Label(left, text="TỐI ƯU WINDOWS", bg=C["card"], fg=C["text"],
                 font=self._fnb).pack(anchor="w")
        tk.Label(left,
                 text="Chọn mục cần tối ưu, quét khả thi trước khi chạy. Mục rủi ro/cần Admin sẽ được cảnh báo.",
                 bg=C["card"], fg=C["text_dim"], font=self._fd, wraplength=760, justify=tk.LEFT).pack(anchor="w")

        self._opt_feasibility_lbl = tk.StringVar(value="Chưa quét khả thi")
        tk.Label(left, textvariable=self._opt_feasibility_lbl,
                 bg=C["card"], fg="#a3e635", font=self._fd).pack(anchor="w", pady=(px(4), 0))

        right = tk.Frame(top, bg=C["card"])
        right.pack(side=tk.RIGHT, padx=px(8), pady=px(8))
        self._btn(right, "🔍 Quét khả thi", self._opt_run_feasibility, accent=True)
        self._btn(right, "🧠 Đề xuất", self._opt_scan_recommend)

        # ── Category filter ─────────────────────────────────────────────
        filter_bar = tk.Frame(f, bg=C["panel"], highlightthickness=1, highlightbackground=C["border"])
        filter_bar.pack(fill=tk.X, padx=px(6), pady=(0, px(4)))
        tk.Label(filter_bar, text="Danh mục:", bg=C["panel"], fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT, padx=px(8), pady=px(6))
        self._opt_cat_var = tk.StringVar(value="Tất cả")
        self._opt_cat_buttons: dict[str, tk.Label] = {}

        # ── Content area ────────────────────────────────────────────────
        content = tk.Frame(f, bg=C["bg"])
        content.pack(fill=tk.BOTH, expand=True, padx=px(6), pady=(0, px(4)))
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.rowconfigure(0, weight=1)

        left_col = tk.Frame(content, bg=C["bg"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, px(4)))
        right_col = tk.Frame(content, bg=C["bg"])
        right_col.grid(row=0, column=1, sticky="nsew")

        self._opt_list_host = tk.Frame(left_col, bg=C["bg"])
        self._opt_list_host.pack(fill=tk.BOTH, expand=True)

        # Log panel
        log_box = tk.LabelFrame(right_col, text="  Nhật ký tối ưu  ", bg=C["panel"], fg=C["text"],
                                font=self._fnb, bd=1, relief=tk.GROOVE)
        log_box.pack(fill=tk.BOTH, expand=True)
        self.log_opt = self._log_widget(log_box, color="#a3e635", height=18)

        # ── Build categories/actions ────────────────────────────────────
        self._opt_badges = {}
        self._opt_undo_btns = {}
        self._opt_cards = {}
        self._opt_card_frames = []

        cats = []
        for a in self.opt_actions:
            if a.category not in cats:
                cats.append(a.category)
        self._opt_categories = ["Tất cả"] + cats

        def make_cat_btn(name):
            lbl = tk.Label(filter_bar, text=name, bg=C["card2"], fg=C["text"], font=self._fd,
                           padx=10, pady=4, cursor="hand2")
            lbl.pack(side=tk.LEFT, padx=px(3), pady=px(5))
            lbl.bind("<Button-1>", lambda _e, n=name: self._opt_set_category(n))
            self._opt_cat_buttons[name] = lbl

        for c in self._opt_categories:
            make_cat_btn(c)

        self._opt_render_actions()
        self._opt_set_category("Tất cả")

        # ── Bottom bar ──────────────────────────────────────────────────
        self._btn(bot, "🗑 Xóa log", lambda: self._clear_log(self.log_opt))
        self._btn(bot, "Bỏ chọn", self._opt_select_none)
        self._btn(bot, "Chọn an toàn", self._opt_select_safe)
        self._btn(bot, "Chọn tất cả", self._opt_select_all)
        self._btn(bot, "↩ Hoàn tác mục đã chọn", self._opt_run_undo_all_selected, side=tk.RIGHT)
        self._btn(bot, "🚀 Chạy tối ưu", self._opt_run_selected, accent=True, side=tk.RIGHT)
        self._opt_dry_var = tk.BooleanVar(value=False)
        self._opt_rp_var = tk.BooleanVar(value=True)
        for text, var in (("Chạy thử (không thực thi)", self._opt_dry_var),
                          ("Tạo điểm khôi phục", self._opt_rp_var)):
            tk.Checkbutton(bot, text=text, variable=var,
                           bg=C["panel"], fg=C["text"], selectcolor=C["card"],
                           activebackground=C["panel"], activeforeground=C["text"],
                           font=self._fd).pack(side=tk.RIGHT, padx=self._px(4))

    def _opt_set_category(self, name: str):
        self._opt_cat_var.set(name)
        for n, lbl in self._opt_cat_buttons.items():
            active = n == name
            lbl.configure(bg=C["accent"] if active else C["card2"],
                          fg="#001018" if active else C["text"])
        self._opt_render_actions()

    def _opt_render_actions(self):
        for w in self._opt_list_host.winfo_children():
            w.destroy()
        self._opt_badges.clear()
        self._opt_undo_btns.clear()
        self._opt_card_frames.clear()

        px = self._px
        canvas = tk.Canvas(self._opt_list_host, bg=C["bg"], highlightthickness=0)
        vsb = ttk.Scrollbar(self._opt_list_host, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=C["bg"])
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        def _wheel(e):
            try:
                if not canvas.winfo_exists():
                    return
                x, y = canvas.winfo_pointerxy()
                w = canvas.winfo_containing(x, y)
                if w is None:
                    return
                rootw = w
                over = False
                while rootw is not None:
                    if rootw == canvas or rootw == inner:
                        over = True
                        break
                    try:
                        rootw = rootw.master
                    except Exception:
                        break
                if over:
                    canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
            except Exception:
                pass
        canvas.bind_all("<MouseWheel>", _wheel, add="+")
        canvas.bind("<Destroy>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        selected_cat = self._opt_cat_var.get() if hasattr(self, "_opt_cat_var") else "Tất cả"
        RISK_BG = {"safe": "#14532d", "warn": "#713f12", "danger": "#7f1d1d"}
        RISK_FG = {"safe": "#4ade80", "warn": "#fbbf24", "danger": "#f87171"}
        RISK_LBL = {"safe": "An toàn", "warn": "Cẩn thận", "danger": "Rủi ro"}

        grouped = {}
        for act in self.opt_actions:
            if selected_cat != "Tất cả" and act.category != selected_cat:
                continue
            grouped.setdefault(act.category, []).append(act)

        if not grouped:
            tk.Label(inner, text="Không có mục nào.", bg=C["bg"], fg=C["text_dim"], font=self._fd).pack(padx=12, pady=12)
            return

        for cat, actions in grouped.items():
            grp = tk.LabelFrame(inner, text=f"  {cat}  ", bg=C["panel"], fg=C["accent2"],
                                font=self._fnb, bd=1, relief=tk.GROOVE)
            grp.pack(fill=tk.X, padx=px(2), pady=(0, px(6)))

            for act in actions:
                card = tk.Frame(grp, bg=C["card"], highlightthickness=1, highlightbackground=C["border"])
                card.pack(fill=tk.X, padx=px(6), pady=px(4))
                self._opt_card_frames.append(card)

                v = self.opt_vars.get(act.key)
                if v is None:
                    v = tk.BooleanVar(value=False)
                    self.opt_vars[act.key] = v

                cb = tk.Checkbutton(card, variable=v, bg=C["card"], activebackground=C["card"],
                                    selectcolor=C["panel"], cursor="hand2")
                cb.pack(side=tk.LEFT, padx=(px(6), px(2)), pady=px(6))

                info = tk.Frame(card, bg=C["card"])
                info.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=px(6))
                tk.Label(info, text=act.title, bg=C["card"], fg=C["text"], font=self._fnb, anchor="w").pack(fill=tk.X)
                tk.Label(info, text=act.desc, bg=C["card"], fg=C["text_dim"], font=self._fd,
                         anchor="w", justify=tk.LEFT, wraplength=520).pack(fill=tk.X)

                meta = tk.Frame(card, bg=C["card"])
                meta.pack(side=tk.RIGHT, padx=px(6), pady=px(6))

                tk.Label(meta, text=RISK_LBL.get(act.risk, act.risk), bg=RISK_BG.get(act.risk, C["card2"]),
                         fg=RISK_FG.get(act.risk, C["text"]), font=self._fdb, padx=6, pady=1).pack(anchor="e")
                if act.requires_admin:
                    tk.Label(meta, text="Cần Admin", bg="#1e3a5f", fg="#93c5fd", font=self._fdb, padx=6, pady=1).pack(anchor="e", pady=(2,0))
                tk.Label(meta, text=f"⏱ {act.estimated_time}", bg=C["card"], fg=C["text_dim"], font=self._fd).pack(anchor="e", pady=(2,0))

                badge = tk.Label(meta, text="Chưa quét", bg=C["card"], fg=C["text_dim"], font=self._fd)
                badge.pack(anchor="e")
                self._opt_badges[act.key] = badge

                if act.can_revert:
                    btn = tk.Button(meta, text="↩ Hoàn tác", font=self._fdb, bg="#3b1f1f", fg="#fca5a5",
                                    activebackground="#7f1d1d", activeforeground="#fff", relief=tk.FLAT, padx=6, pady=2,
                                    command=lambda a=act: self._opt_run_undo(a))
                    btn.pack(anchor="e", pady=(4, 0))
                    self._opt_undo_btns[act.key] = btn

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

                if badge:
                    self.root.after(0, lambda b=badge, t=txt, c=fg: b.configure(text=t, fg=c))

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

            try:
                ev = Path(r"C:\Windows\System32\winevt\Logs")
                if ev.exists() and get_dir_size(ev) > 512 * 1024 * 1024:
                    rec.add("cleanup_event_logs")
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
                snap_dir = Path(os.environ.get("TEMP", r"C:\Windows\Temp"))
                ts = time.strftime("%Y%m%d_%H%M%S")
                keys = [
                    r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                    r"HKCU\Control Panel\Desktop",
                    r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                    r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                ]
                for i, k in enumerate(keys):
                    out = snap_dir / f"KhanhTool_Snap_{ts}_{i}.reg"
                    runner.cmd(["reg", "export", k, str(out), "/y"], timeout=15)
                self.log(self.log_opt, f"  💾 Đã export snapshot registry: {snap_dir}\\KhanhTool_Snap_{ts}_*.reg")
            except Exception as e:
                self.log(self.log_opt, f"  ⚠ Không tạo được snapshot: {e}")

            for i, act in enumerate(selected, 1):
                self.log(self.log_opt, "─" * 56)
                self.log(self.log_opt, f"[{i}/{len(selected)}] {act.title}")
                if act.requires_admin and not is_admin():
                    self.log(self.log_opt, "  ⏭ Bỏ qua: cần Admin")
                    skip += 1
                    continue
                if act.feasibility_check is not None:
                    try:
                        feasible, reason = act.feasibility_check(lambda m: self.log(self.log_opt, f"  {m}"))
                        if not feasible:
                            self.log(self.log_opt, f"  ⏭ Bỏ qua: {reason}")
                            skip += 1
                            continue
                    except Exception:
                        pass
                t0 = time.time()
                try:
                    good = act.run(lambda m: self.log(self.log_opt, m))
                except Exception as e:
                    self.log(self.log_opt, f"  ❌ Exception: {e}")
                    good = False
                if good:
                    ok += 1
                    session_record("optimize", act.title, "success", f"{act.category}|{act.risk}")
                    self.log(self.log_opt, f"  ✅ Xong ({time.time()-t0:.1f}s)")
                else:
                    fail += 1
                    session_record("optimize", act.title, "failed", f"{act.category}|{act.risk}")
                    self.log(self.log_opt, f"  ❌ Thất bại ({time.time()-t0:.1f}s)")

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
        if not messagebox.askyesno("Hoàn tác", f"Hoàn tác mục:\n\n{act.title}\n\nTiếp tục?"):
            return

        def task():
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, f"↩ Hoàn tác: {act.title}")
            btn = self._opt_undo_btns.get(act.key)
            if btn:
                self.root.after(0, lambda: btn.configure(text="...", state=tk.DISABLED))
            try:
                ok = act.revert(lambda m: self.log(self.log_opt, m))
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
        if not messagebox.askyesno("Hoàn tác", f"Hoàn tác {len(selected)} mục đã chọn?\n\nTiếp tục?"):
            return

        def task():
            ok = fail = 0
            self.log(self.log_opt, "─" * 56)
            self.log(self.log_opt, f"↩ Hoàn tác {len(selected)} mục...")
            for a in selected:
                try:
                    good = a.revert(lambda m: self.log(self.log_opt, m))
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
