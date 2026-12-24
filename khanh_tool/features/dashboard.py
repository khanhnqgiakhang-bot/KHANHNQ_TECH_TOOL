"""
Tab Tổng quan (Dashboard) — thẻ CPU / RAM / GPU / Máy tính / Hệ điều hành /
Mạng / Ổ cứng. CPU, RAM, dung lượng ổ cập nhật mỗi 2 giây khi tab đang mở.
"""
from __future__ import annotations

import threading
import tkinter as tk

from khanh_tool.core.constants import C
from khanh_tool.core.system import open_url
from khanh_tool.services import dashboard_service as ds

_LIVE_MS = 2000


class DashboardMixin:
    """Mixin — methods được inject vào TechTool."""

    # ── Build ─────────────────────────────────────────────────────
    def _build_dashboard_tab(self, tab, bot=None):
        px = self._px
        self._dash_static: dict = getattr(self, "_dash_static", {}) or {}
        self._dash_cpu = ds.CpuMeter()
        self._dash_live_job = None

        head = tk.Frame(tab, bg=C["panel"])
        head.pack(fill=tk.X, padx=px(14), pady=(px(12), px(6)))
        tk.Label(head, text="Tổng quan máy tính", bg=C["panel"], fg=C["text"],
                 font=self._flbb).pack(side=tk.LEFT)
        self._dash_status = tk.StringVar(value="")
        tk.Label(head, textvariable=self._dash_status, bg=C["panel"],
                 fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT, padx=px(12))
        self._btn(head, "⟳ Tải lại", self._dash_refresh_static, side=tk.RIGHT)

        grid = tk.Frame(tab, bg=C["panel"])
        grid.pack(fill=tk.BOTH, expand=True, padx=px(10))
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="dash")
        self._dash_grid = grid

        # Hàng 1: CPU / RAM / GPU
        self._dash_cpu_card = self._dash_card(grid, 0, 0, "▣  CPU")
        self._dash_ram_card = self._dash_card(grid, 0, 1, "▤  RAM")
        self._dash_gpu_card = self._dash_card(grid, 0, 2, "▭  GPU")
        for card in (self._dash_cpu_card, self._dash_ram_card, self._dash_gpu_card):
            card["sub"] = self._dash_text(card["body"], "Đang tải…", dim=True)
            card["bar"] = self._dash_bar(card["body"])
            row = tk.Frame(card["body"], bg=C["card"])
            row.pack(fill=tk.X, pady=(px(6), 0))
            card["big"] = tk.Label(row, text="—", bg=C["card"], fg=C["text"],
                                   font=self._fxb, anchor=tk.W)
            card["big"].pack(side=tk.LEFT)
            card["small"] = tk.Label(row, text="", bg=C["card"], fg=C["text_dim"],
                                     font=self._fd, anchor=tk.E)
            card["small"].pack(side=tk.RIGHT)

        # Hàng 2: Máy tính / Hệ điều hành / Mạng
        self._dash_pc_card  = self._dash_card(grid, 1, 0, "🖥  Máy tính")
        self._dash_os_card  = self._dash_card(grid, 1, 1, "⊞  Hệ điều hành")
        self._dash_net_card = self._dash_card(grid, 1, 2, "📶  Mạng")
        for card in (self._dash_pc_card, self._dash_os_card, self._dash_net_card):
            card["content"] = tk.Frame(card["body"], bg=C["card"])
            card["content"].pack(fill=tk.BOTH, expand=True)
            self._dash_text(card["content"], "Đang tải…", dim=True)

        # Hàng 3: Ổ cứng (full width)
        self._dash_disk_card = self._dash_card(grid, 2, 0, "🖴  Ổ cứng", colspan=3)
        self._dash_disk_card["content"] = tk.Frame(self._dash_disk_card["body"], bg=C["card"])
        self._dash_disk_card["content"].pack(fill=tk.BOTH, expand=True)
        self._dash_vol_rows: dict[str, dict] = {}

        self._btn(bot, "🔎 Tìm driver", self._dash_open_driver, accent=True, side=tk.RIGHT)

        if self._dash_static:
            self._dash_render_static()
        else:
            self._dash_refresh_static()
        self._dash_live_tick()

    # ── Widget helpers ────────────────────────────────────────────
    def _dash_card(self, grid, row, col, title, colspan=1) -> dict:
        px = self._px
        outer = tk.Frame(grid, bg=C["card"], highlightthickness=1,
                         highlightbackground=C["border"])
        outer.grid(row=row, column=col, columnspan=colspan, sticky="nsew",
                   padx=px(4), pady=px(4))
        grid.rowconfigure(row, weight=0)
        top = tk.Frame(outer, bg=C["card"])
        top.pack(fill=tk.X, padx=px(12), pady=(px(10), px(4)))
        tk.Label(top, text=title, bg=C["card"], fg=C["text"],
                 font=self._fb, anchor=tk.W).pack(side=tk.LEFT)
        tag = tk.Label(top, text="", bg=C["card"], fg=C["text_dim"], font=self._fd)
        tag.pack(side=tk.RIGHT)
        body = tk.Frame(outer, bg=C["card"])
        body.pack(fill=tk.BOTH, expand=True, padx=px(12), pady=(0, px(12)))
        return {"outer": outer, "body": body, "tag": tag}

    def _dash_text(self, parent, text, dim=False, bold=False, color=None) -> tk.Label:
        lbl = tk.Label(parent, text=text, bg=C["card"],
                       fg=color or (C["text_dim"] if dim else C["text"]),
                       font=self._fnb if bold else (self._fd if dim else self._fn),
                       anchor=tk.W, justify=tk.LEFT, wraplength=self._px(300))
        lbl.pack(fill=tk.X, pady=(self._px(2), 0))
        return lbl

    def _dash_bar(self, parent, height=8) -> tk.Canvas:
        cv = tk.Canvas(parent, height=self._px(height), bg=C["card2"],
                       highlightthickness=0, bd=0)
        cv.pack(fill=tk.X, pady=(self._px(10), 0))
        cv._pct = 0.0  # type: ignore[attr-defined]
        cv.bind("<Configure>", lambda e, c=cv: self._dash_draw_bar(c))
        return cv

    @staticmethod
    def _dash_bar_color(pct: float) -> str:
        if pct >= 95:
            return C["danger"]
        if pct >= 85:
            return C["warning"]
        return C["accent"]

    def _dash_set_bar(self, cv: tk.Canvas, pct: float) -> None:
        cv._pct = max(0.0, min(100.0, pct))  # type: ignore[attr-defined]
        self._dash_draw_bar(cv)

    def _dash_draw_bar(self, cv: tk.Canvas) -> None:
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        pct = getattr(cv, "_pct", 0.0)
        if w > 1 and pct > 0:
            cv.create_rectangle(0, 0, max(2, int(w * pct / 100)), h, width=0,
                                fill=self._dash_bar_color(pct))

    def _dash_kv(self, parent, key, value, copy=False) -> None:
        px = self._px
        row = tk.Frame(parent, bg=C["card"])
        row.pack(fill=tk.X, pady=(px(2), 0))
        tk.Label(row, text=key, bg=C["card"], fg=C["text_dim"], font=self._fd,
                 width=11, anchor=tk.W).pack(side=tk.LEFT)
        val = str(value or "—")
        tk.Label(row, text=val, bg=C["card"], fg=C["text"], font=self._fn,
                 anchor=tk.W).pack(side=tk.LEFT)
        if copy and value:
            b = tk.Label(row, text="⧉", bg=C["card"], fg=C["text_dim"],
                         font=self._fn, cursor="hand2")
            b.pack(side=tk.LEFT, padx=(px(6), 0))
            b.bind("<Button-1>", lambda e, v=val, w=b: self._dash_copy(v, w))

    def _dash_copy(self, value: str, widget: tk.Label) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        widget.configure(text="✓", fg=C["success"])
        self.root.after(1200, lambda: widget.winfo_exists() and
                        widget.configure(text="⧉", fg=C["text_dim"]))

    @staticmethod
    def _dash_clear(frame: tk.Frame) -> None:
        for w in frame.winfo_children():
            w.destroy()

    # ── Static info ───────────────────────────────────────────────
    def _dash_refresh_static(self) -> None:
        if getattr(self, "_dash_loading", False):
            return
        self._dash_loading = True
        self._dash_status.set("⏳ Đang đọc thông tin phần cứng…")

        def task():
            data = ds.collect_static()
            self.root.after(0, lambda: self._dash_static_done(data))

        threading.Thread(target=task, daemon=True).start()

    def _dash_static_done(self, data: dict) -> None:
        self._dash_loading = False
        if not data:
            self._dash_status.set("⚠ Không đọc được thông tin (PowerShell lỗi?) — bấm Tải lại")
            return
        self._dash_static = data
        self._dash_status.set("")
        self._dash_render_static()

    def _dash_render_static(self) -> None:
        d = self._dash_static
        if not hasattr(self, "_dash_pc_card") or not self._dash_pc_card["outer"].winfo_exists():
            return

        # CPU / RAM / GPU (phần tĩnh)
        self._dash_cpu_card["sub"].configure(text=d.get("cpu") or "—")
        if d.get("cores"):
            self._dash_cpu_card["small"].configure(text=f"{d['cores']}C / {d.get('threads') or '?'}T")
        ram_total = sum(int(m.get("size") or 0) for m in d.get("ram_modules", []))
        parts = [ds.fmt_bytes(ram_total) if ram_total else ""]
        if d.get("ram_type"):
            parts.append(d["ram_type"] + (f" {d['ram_speed']}" if d.get("ram_speed") else ""))
        self._dash_ram_card["sub"].configure(text=" · ".join(p for p in parts if p) or "—")
        if d.get("ram_slots"):
            self._dash_ram_card["tag"].configure(text=f"Khe {d['ram_used_slots']}/{d['ram_slots']}")
        gpus = d.get("gpus") or []
        if gpus:
            g = gpus[0]
            name = g.get("name") or "—"
            if len(gpus) > 1:
                name += f"  (+{len(gpus) - 1})"
            self._dash_gpu_card["sub"].configure(text=name)
            vram = int(g.get("vram") or 0)
            self._dash_gpu_card["big"].configure(text=ds.fmt_bytes(vram) if vram else "—")
            self._dash_gpu_card["small"].configure(text=f"Driver {g.get('driver') or '—'}")
            self._dash_gpu_card["bar"].pack_forget()   # không có số liệu tải GPU (stdlib)

        # Máy tính
        c = self._dash_pc_card["content"]
        self._dash_clear(c)
        self._dash_kv(c, "Tên máy", d.get("host"), copy=True)
        self._dash_kv(c, "Hãng", d.get("vendor"))
        self._dash_kv(c, "Model", d.get("model"), copy=True)
        self._dash_kv(c, "Bo mạch", d.get("board"))
        self._dash_kv(c, "Serial", d.get("serial"), copy=True)
        self._dash_kv(c, "BIOS", d.get("bios"))
        self._btn(c, "🔎 Tìm driver", self._dash_open_driver, accent=True,
                  side=tk.TOP).pack_configure(fill=tk.X, padx=0, pady=(self._px(10), 0))

        # Hệ điều hành
        c = self._dash_os_card["content"]
        self._dash_clear(c)
        self._dash_text(c, (d.get("os") or "—").replace("Microsoft ", ""), bold=True)
        ver = d.get("display_version") or ""
        self._dash_kv(c, "Phiên bản", f"{ver} (Build {d.get('build')})" if ver else d.get("build"))
        self._dash_kv(c, "Kiến trúc", d.get("arch"))
        self._dash_kv(c, "Ngày cài", d.get("install_date"))
        self._dash_kv(c, "Khởi động", d.get("boot_time"))
        self._dash_kv(c, "Người dùng", d.get("user"))

        # Mạng
        c = self._dash_net_card["content"]
        self._dash_clear(c)
        nets = d.get("net") or []
        if not nets:
            self._dash_text(c, "✖ Không có kết nối mạng", color=C["danger"])
        for i, n in enumerate(nets[:2]):
            if i:
                tk.Frame(c, bg=C["border"], height=1).pack(fill=tk.X, pady=self._px(6))
            row = tk.Frame(c, bg=C["card"])
            row.pack(fill=tk.X)
            tk.Label(row, text=n.get("alias") or "—", bg=C["card"], fg=C["text"],
                     font=self._fnb).pack(side=tk.LEFT)
            tk.Label(row, text="● Kết nối", bg=C["card"], fg=C["success"],
                     font=self._fd).pack(side=tk.RIGHT)
            self._dash_text(c, n.get("desc") or "", dim=True)
            self._dash_kv(c, "IP", n.get("ipv4"), copy=True)
            self._dash_kv(c, "Gateway", n.get("gateway"))
            self._dash_kv(c, "DNS", ", ".join(n.get("dns") or []))
            self._dash_kv(c, "Tốc độ", n.get("speed"))

        # Ổ cứng
        c = self._dash_disk_card["content"]
        self._dash_clear(c)
        self._dash_vol_rows = {}
        for disk in d.get("disks") or []:
            health = disk.get("health") or ""
            col = C["success"] if health == "Healthy" else (
                C["warning"] if health == "Warning" else C["danger"] if health else C["text_dim"])
            hv = {"Healthy": "Tốt", "Warning": "Cảnh báo", "Unhealthy": "Hỏng"}.get(health, health or "?")
            row = tk.Frame(c, bg=C["card"])
            row.pack(fill=tk.X, pady=(self._px(2), 0))
            tk.Label(row, text=f"Disk {disk.get('id')}:", bg=C["card"], fg=C["text_dim"],
                     font=self._fd, width=8, anchor=tk.W).pack(side=tk.LEFT)
            tk.Label(row, text=disk.get("model") or "—", bg=C["card"], fg=C["text"],
                     font=self._fnb).pack(side=tk.LEFT)
            media = " · ".join(x for x in (disk.get("media"), disk.get("bus"))
                               if x and x not in ("Unspecified", "Unknown"))
            tk.Label(row, text=f"  {media}", bg=C["card"], fg=C["text_dim"],
                     font=self._fd).pack(side=tk.LEFT)
            tk.Label(row, text=f"● {hv}", bg=C["card"], fg=col,
                     font=self._fdb).pack(side=tk.RIGHT)
            tk.Label(row, text=ds.fmt_bytes(int(disk.get("size") or 0)), bg=C["card"],
                     fg=C["text"], font=self._fn).pack(side=tk.RIGHT, padx=self._px(16))
        tk.Frame(c, bg=C["border"], height=1).pack(fill=tk.X, pady=self._px(8))
        self._dash_vols_frame = tk.Frame(c, bg=C["card"])
        self._dash_vols_frame.pack(fill=tk.X)
        self._dash_update_volumes()

    def _dash_update_volumes(self) -> None:
        frame = getattr(self, "_dash_vols_frame", None)
        if frame is None or not frame.winfo_exists():
            return
        px = self._px
        vols = ds.fixed_volumes()
        if set(v[0] for v in vols) != set(self._dash_vol_rows):
            self._dash_clear(frame)
            self._dash_vol_rows = {}
            for root, _u, _t in vols:
                row = tk.Frame(frame, bg=C["card"])
                row.pack(fill=tk.X, pady=(px(3), 0))
                tk.Label(row, text=f"Ổ {root[:2]}", bg=C["card"], fg=C["text"],
                         font=self._fnb, width=6, anchor=tk.W).pack(side=tk.LEFT)
                info = tk.Label(row, text="", bg=C["card"], fg=C["text_dim"],
                                font=self._fd, width=28, anchor=tk.E)
                info.pack(side=tk.RIGHT)
                bar = tk.Canvas(row, height=px(8), bg=C["card2"], highlightthickness=0, bd=0)
                bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(10)))
                bar._pct = 0.0  # type: ignore[attr-defined]
                bar.bind("<Configure>", lambda e, cv=bar: self._dash_draw_bar(cv))
                self._dash_vol_rows[root] = {"bar": bar, "info": info}
        for root, used, total in vols:
            r = self._dash_vol_rows.get(root)
            if not r or not total:
                continue
            pct = used * 100 / total
            self._dash_set_bar(r["bar"], pct)
            r["info"].configure(
                text=f"{pct:.0f}%  ·  trống {ds.fmt_bytes(total - used)} / {ds.fmt_bytes(total)}")

    # ── Live CPU / RAM ────────────────────────────────────────────
    def _dash_live_tick(self) -> None:
        card = getattr(self, "_dash_cpu_card", None)
        if card is None or not card["outer"].winfo_exists():
            return
        if getattr(self, "_active_key", "dashboard") == "dashboard":
            cpu = self._dash_cpu.sample()
            if cpu is not None:
                self._dash_set_bar(card["bar"], cpu)
                card["big"].configure(text=f"{cpu:.1f}%")
            mem = ds.memory_usage()
            if mem:
                used, total = mem
                pct = used * 100 / total if total else 0
                rc = self._dash_ram_card
                self._dash_set_bar(rc["bar"], pct)
                rc["big"].configure(text=f"{pct:.1f}%")
                rc["small"].configure(text=f"{ds.fmt_bytes(used)} / {ds.fmt_bytes(total)}")
            self._dash_tick_n = getattr(self, "_dash_tick_n", 0) + 1
            if self._dash_tick_n % 15 == 0:       # dung lượng ổ: mỗi ~30 giây
                self._dash_update_volumes()
        self._dash_live_job = self.root.after(_LIVE_MS, self._dash_live_tick)

    # ── Actions ───────────────────────────────────────────────────
    def _dash_open_driver(self) -> None:
        d = getattr(self, "_dash_static", {}) or {}
        if not d:
            from tkinter import messagebox
            messagebox.showinfo("Chưa có thông tin", "Đang đọc thông tin máy, vui lòng chờ…")
            return
        open_url(ds.driver_url(d.get("vendor", ""), d.get("model", ""), d.get("serial", "")))
