"""
khanh_tool.ui.widgets_lib.factory
Cac widget factory helper dung chung toan UI.
Khong co logic - chi tao widget va tra ve.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from khanh_tool.core.constants import C


def make_section(parent: tk.Widget, title: str,
                 px: callable, pady: tuple = (0, 14)) -> tk.Frame:
    """Tao section voi thanh accent ben trai va content frame."""
    wrapper = tk.Frame(parent, bg=C["panel"])
    wrapper.pack(fill=tk.X, padx=px(14), pady=pady)

    title_row = tk.Frame(wrapper, bg=C["panel"])
    title_row.pack(fill=tk.X, pady=(0, px(4)))
    tk.Frame(title_row, bg=C["accent"],
             width=px(4), height=px(22)).pack(side=tk.LEFT, fill=tk.Y)
    tk.Label(title_row, text=f"  {title}",
             bg=C["panel"], fg=C["text"],
             font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, pady=px(3))

    content = tk.Frame(wrapper, bg=C["card"],
                       highlightthickness=1,
                       highlightbackground=C["border"])
    content.pack(fill=tk.X)
    return content


def make_row(parent: tk.Widget, pady: int = 5) -> tk.Frame:
    try:
        bg = parent.cget("bg")
    except Exception:
        bg = C["card"]
    r = tk.Frame(parent, bg=bg)
    r.pack(fill=tk.X, padx=10, pady=pady)
    return r


def make_label(parent: tk.Widget, text: str, dim: bool = False,
               font: tuple | None = None) -> tk.Label:
    try:
        bg = parent.cget("bg")
    except Exception:
        bg = C["card"]
    lbl = tk.Label(
        parent, text=text, bg=bg,
        fg=C["text_dim"] if dim else C["text"],
        font=font or ("Segoe UI", 9),
    )
    lbl.pack(side=tk.LEFT)
    return lbl


def make_entry(parent: tk.Widget, var: tk.StringVar,
               expand: bool = True, width: int | None = None) -> tk.Entry:
    kw = {} if width is None else {"width": width}
    e = tk.Entry(
        parent, textvariable=var,
        bg="#21262d", fg=C["text"],
        insertbackground=C["text"],
        disabledforeground=C["text_dim"],
        relief="flat",
        highlightthickness=1,
        highlightcolor=C["accent"],
        highlightbackground=C["border"],
        font=("Segoe UI", 9), **kw,
    )
    e.pack(side=tk.LEFT, fill=tk.X, expand=expand, padx=(6, 4))
    return e


def make_btn(parent: tk.Widget, text: str, cmd: callable,
             accent: bool = False, danger: bool = False,
             success: bool = False, side: str = tk.LEFT) -> ttk.Button:
    if danger:
        style = "Danger.TButton"
    elif success:
        style = "Success.TButton"
    elif accent:
        style = "Accent.TButton"
    else:
        style = "Small.TButton"
    b = ttk.Button(parent, text=text, command=cmd, style=style)
    b.pack(side=side, padx=3, pady=2)
    return b


def make_progress(parent: tk.Widget,
                  var: tk.IntVar, lbl_var: tk.StringVar,
                  color: str = "green") -> ttk.Progressbar:
    tk.Frame(parent, bg=C["panel"], height=6).pack()
    style = "green.Horizontal.TProgressbar" if color == "green" else "TProgressbar"
    pb = ttk.Progressbar(parent, variable=var, mode="determinate",
                         maximum=100, style=style)
    pb.pack(fill=tk.X, padx=16, pady=(2, 0))
    tk.Label(parent, textvariable=lbl_var, bg=C["panel"],
             fg=C["text_dim"], font=("Segoe UI", 8)).pack(anchor=tk.W, padx=14)
    return pb


def make_scrollable(parent: tk.Widget,
                    bot: tk.Frame | None = None) -> tuple[tk.Widget, tk.Frame]:
    """Stub scrollable - tra ve (parent, bot) de tuong thich voi tab builders."""
    if bot is None:
        bot = tk.Frame(parent, bg=C["panel"])
    return parent, bot
