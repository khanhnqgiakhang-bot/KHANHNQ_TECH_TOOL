"""
Bố cục danh sách / chi tiết dùng chung cho các tab công cụ.

    ld = ListDetail(app, frame, "Tiêu đề", "Mô tả ngắn", log_color="#c084fc")
    ld.tab("🖥 Hệ thống")                       # tuỳ chọn — không gọi thì chỉ 1 trang
    box = ld.item("Nhóm", "Tên mục", "Mô tả…", tag="khuyến nghị")
    r = app._row(box); app._btn(r, "Chạy", fn)  # dựng nút vào box như cũ
    ...
    ld.finish()
    ld.log  -> tk.Text nhật ký chung

Mọi trang được dựng sẵn một lần, chuyển mục/tab chỉ ẩn/hiện, nên biến và
nút giữ nguyên tham chiếu (guard list chống bấm trùng vẫn đúng).
"""
from __future__ import annotations

import tkinter as tk

from khanh_tool.core.constants import C


class ListDetail:
    def __init__(self, app, parent, title: str, subtitle: str = "",
                 log_color: str = "#3fb950", log_title: str = "Nhật ký",
                 log_height: int = 12, header_extra=None):
        self.app = app
        px = self.px = app._px
        self._tabs: list[str] = []
        self._list_pages: dict[str, tk.Frame] = {}
        self._rows: list[tuple] = []        # (tab, row, labels, detail)
        self._first: dict[str, tuple] = {}
        self._last: dict[str, tuple] = {}
        self._cur_row = None
        self._cur_tab = None
        self._group: dict[str, str] = {}

        head = tk.Frame(parent, bg=C["panel"])
        head.pack(fill=tk.X, padx=px(14), pady=(px(12), 0))
        left = tk.Frame(head, bg=C["panel"])
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(left, text=title, bg=C["panel"], fg=C["text"],
                 font=app._flbb).pack(anchor="w")
        if subtitle:
            tk.Label(left, text=subtitle, bg=C["panel"], fg=C["text_dim"],
                     font=app._fd).pack(anchor="w")
        self.header = head            # chỗ gắn nút phụ (pack side=RIGHT)
        if header_extra:
            header_extra(head)

        self._strip = tk.Frame(parent, bg=C["panel"])
        self._strip.pack(fill=tk.X, padx=px(14), pady=(px(10), 0))
        tk.Frame(parent, bg=C["border"], height=1).pack(fill=tk.X, padx=px(14))
        self._tab_btns: dict[str, tuple[tk.Label, tk.Frame]] = {}

        body = tk.Frame(parent, bg=C["panel"])
        body.pack(fill=tk.BOTH, expand=True, padx=px(14), pady=(px(10), px(4)))
        body.columnconfigure(0, weight=4, uniform="ld")
        body.columnconfigure(1, weight=6, uniform="ld")
        body.rowconfigure(0, weight=1)

        self._list_box = self._boxed(body)
        self._list_box.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        right = tk.Frame(body, bg=C["panel"])
        right.grid(row=0, column=1, sticky="nsew")
        self._detail_box = self._boxed(right)
        self._detail_box.pack(fill=tk.X)
        log_box = self._boxed(right)
        log_box.pack(fill=tk.BOTH, expand=True, pady=(px(8), 0))
        tk.Label(log_box, text=f"  {log_title}", bg=C["card"], fg=C["text_dim"],
                 font=app._fdb, anchor="w").pack(fill=tk.X, pady=(px(6), 0))
        self.log = app._log_widget(log_box, color=log_color, height=log_height)

    @staticmethod
    def _boxed(parent):
        return tk.Frame(parent, bg=C["card"], highlightthickness=1,
                        highlightbackground=C["border"])

    # ── Dựng ───────────────────────────────────────────────────────
    def tab(self, name: str) -> None:
        """Mở tab mới, hoặc quay lại thêm mục vào tab đã có."""
        if name in self._list_pages:
            self._cur_tab = name
            return
        self._tabs.append(name)
        self._list_pages[name] = tk.Frame(self._list_box, bg=C["card"])
        self._cur_tab = name

    def item(self, group: str, title: str, desc: str = "", tag: str = "",
             tag_color: str = "warning", tab: str | None = None) -> tk.Frame:
        app, px = self.app, self.px
        if tab is not None:
            self.tab(tab)
        if self._cur_tab is None:
            self.tab("")
        tab = self._cur_tab
        lp = self._list_pages[tab]
        if self._group.get(tab) != group:
            first = tab not in self._group
            self._group[tab] = group
            if group:
                tk.Label(lp, text=group, bg=C["card"], fg=C["text_dim"], font=app._fd,
                         anchor="w").pack(fill=tk.X, padx=px(14),
                                          pady=(px(10) if first else px(12), px(2)))

        rw = tk.Frame(lp, bg=C["card"], cursor="hand2")
        rw.pack(fill=tk.X)
        bar = tk.Frame(rw, bg=C["card"], width=px(3))
        bar.pack(side=tk.LEFT, fill=tk.Y)
        lbl = tk.Label(rw, text=title, bg=C["card"], fg=C["text"], font=app._fn,
                       anchor="w", pady=px(7))
        lbl.pack(side=tk.LEFT, padx=(px(11), 0))
        lbls = [bar, lbl]
        if tag:
            t = tk.Label(rw, text=tag, bg=C["card"], fg=C.get(tag_color, tag_color),
                         font=app._fd)
            t.pack(side=tk.LEFT, padx=px(8))
            lbls.append(t)

        d = tk.Frame(self._detail_box, bg=C["card"])
        tk.Label(d, text=title, bg=C["card"], fg=C["text"], font=app._flb,
                 anchor="w").pack(fill=tk.X, padx=px(16), pady=(px(14), px(6)))
        if desc:
            tk.Label(d, text=desc, bg=C["card"], fg=C["text_dim"], font=app._fn,
                     anchor="w", justify=tk.LEFT, wraplength=px(480)
                     ).pack(fill=tk.X, padx=px(16))
        act = tk.Frame(d, bg=C["panel"], pady=px(6))
        act.pack(fill=tk.X, padx=px(16), pady=(px(12), px(16)))

        e = (tab, rw, lbls, d)
        self._rows.append(e)
        self._first.setdefault(tab, e)
        for w in [rw] + lbls:
            w.bind("<Button-1>", lambda _e, e=e: self._select(e))
        return act

    def finish(self, start_tab: str | None = None) -> None:
        app, px = self.app, self.px
        if len(self._tabs) > 1:
            for name in self._tabs:
                cell = tk.Frame(self._strip, bg=C["panel"])
                cell.pack(side=tk.LEFT, padx=(0, px(18)))
                lbl = tk.Label(cell, text=name, bg=C["panel"], fg=C["text_dim"],
                               font=app._fn, cursor="hand2", pady=px(4))
                lbl.pack()
                line = tk.Frame(cell, bg=C["panel"], height=2)
                line.pack(fill=tk.X)
                lbl.bind("<Button-1>", lambda _e, n=name: self.show(n))
                self._tab_btns[name] = (lbl, line)
        else:
            self._strip.configure(height=1)
        self.show(start_tab or self._tabs[0])

    # ── Chuyển ─────────────────────────────────────────────────────
    def _select(self, e) -> None:
        for t, rw, ls, d in self._rows:
            on = rw is e[1]
            bg = C["accentbg"] if on else C["card"]
            rw.configure(bg=bg)
            for w in ls:
                w.configure(bg=bg)
            ls[0].configure(bg=C["accent"] if on else C["card"])
            if on:
                d.pack(fill=tk.X)
            else:
                d.pack_forget()
        self._cur_row = e
        self._last[e[0]] = e

    def show(self, name: str) -> None:
        app = self.app
        for n, (lbl, line) in self._tab_btns.items():
            on = n == name
            lbl.configure(fg=C["accent"] if on else C["text_dim"],
                          font=app._fnb if on else app._fn)
            line.configure(bg=C["accent"] if on else C["panel"])
        for n, lp in self._list_pages.items():
            if n == name:
                lp.pack(fill=tk.BOTH, expand=True, pady=(0, self.px(8)))
            else:
                lp.pack_forget()
        e = self._last.get(name) or self._first.get(name)
        if e:
            self._select(e)
