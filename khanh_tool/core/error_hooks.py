"""
khanh_tool.core.error_hooks
Ghi vao log cac loi khong ai bat. Ban EXE khong co console nen neu khong co
phan nay thi loi trong nut bam / thread nen bien mat khong dau vet.
"""
from __future__ import annotations

import threading
import tkinter as tk
import traceback
from tkinter import messagebox

from khanh_tool.core.constants import APP_TITLE
from khanh_tool.core.logger import _LOG_FILE, log_event


def install_error_hooks(root: tk.Tk) -> None:
    shown: set[str] = set()   # moi loi chi hien 1 lan, tranh after() lap lai mo hang loat hop thoai

    def on_callback_error(exc, val, tb) -> None:
        log_event("Loi giao dien:\n" + "".join(traceback.format_exception(exc, val, tb)), "ERROR")
        # TclError hay gap khi widget da dong: chi ghi log
        key = f"{exc.__name__}: {val}"
        if issubclass(exc, tk.TclError) or key in shown:
            return
        shown.add(key)
        messagebox.showerror(APP_TITLE, f"Thao tác vừa rồi gặp lỗi:\n{key}\n\nChi tiết: {_LOG_FILE}")

    def on_thread_error(args) -> None:
        if args.exc_type is SystemExit:
            return
        # Khong mo hop thoai: Tkinter khong an toan ngoai main thread
        name = args.thread.name if args.thread else "?"
        log_event(f"Loi thread {name}:\n" + "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)), "ERROR")

    root.report_callback_exception = on_callback_error
    threading.excepthook = on_thread_error
