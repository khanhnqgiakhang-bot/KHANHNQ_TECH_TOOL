"""
khanh_tool/run.py - entry point cua package.

Cach chay DUNG:
    1. Tu thu muc cha:   python -m khanh_tool.run
    2. File run.py ngoai: python run.py           (tu thu muc cha)
    3. START.bat                                  (double-click)

Khong chay: python -m run.py  (sai cu phap)
            python run.py     (tu ben trong khanh_tool/ - thieu path)
"""
from __future__ import annotations
import sys
import os
import traceback


def main() -> int:
    # Dam bao thu muc cha duoc them vao path
    # de 'import khanh_tool' hoat dong du chay tu dau
    here = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(here)
    for p in (parent, here):
        if p not in sys.path:
            sys.path.insert(0, p)

    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        print("LOI: Khong tim thay tkinter. Cai lai Python co tkinter.")
        return 1

    root = None
    try:
        from khanh_tool.core.constants import APP_TITLE
        from khanh_tool.core.error_hooks import install_error_hooks
        from khanh_tool.ui.app import TechTool
        root = tk.Tk()
        install_error_hooks(root)
        TechTool(root)
        root.mainloop()
        return 0
    except tk.TclError as e:
        print(f"LOI Tkinter: {e}", flush=True)
        return 1
    except Exception:
        tb = traceback.format_exc()
        print(f"LOI khoi dong:\n{tb}", flush=True)
        try:
            from khanh_tool.core.constants import APP_TITLE
            from khanh_tool.core.logger import _LOG_FILE, log_event
            log_event(f"Loi khoi dong:\n{tb}", "ERROR")
            messagebox.showerror(APP_TITLE, f"Lỗi khởi động. Chi tiết: {_LOG_FILE}")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
