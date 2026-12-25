"""
khanh_tool.ui.app
TechTool - lop chinh cua ung dung.
Ke thua tat ca feature mixins.
Su dung TaskQueue cho thread safety - khong spam click.
Tkinter log chi duoc goi qua LogWidget (thread-safe queue).
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Callable

from khanh_tool.core.constants import (
    APP_TITLE, APP_VERSION, PHONE, C, ITEM_KEYS,
    CHECKLIST_ITEMS, DNS_PRESETS,
)
from khanh_tool.core.models import (
    Item, build_items, SESSION, session_record, optimize_catalog,
)
from khanh_tool.core.system import is_admin, is_winpe, sys_drive, fmt_size
from khanh_tool.core.command_runner import runner
from khanh_tool.core.task_queue import TaskQueue
from khanh_tool.core.logger import log_event

from khanh_tool.services import network_svc, system_svc, user_svc

# Import tat ca feature mixins
from khanh_tool.features.backup    import BackupMixin
from khanh_tool.features.restore   import RestoreMixin
from khanh_tool.features.optimize  import OptimizeMixin
from khanh_tool.features.repair_mixin import RepairMixin
from khanh_tool.features.install   import InstallMixin
from khanh_tool.features.sysinfo   import SysInfoMixin
from khanh_tool.features.dashboard import DashboardMixin
from khanh_tool.features.checklist import ChecklistMixin
from khanh_tool.features.handover  import HandoverMixin
from khanh_tool.features.health    import HealthMixin
from khanh_tool.features.office    import OfficeMixin
from khanh_tool.features.bsod      import BsodMixin
from khanh_tool.features.printer   import PrinterMixin
from khanh_tool.features.config_mixin import ConfigMixin
from khanh_tool.features.network_mixin import NetworkMixin
from khanh_tool.features.drivers   import DriversMixin
from khanh_tool.features.wifi      import WifiMixin
from khanh_tool.features.docx_convert import DocxConvertMixin

from khanh_tool.ui.widgets_lib.factory import (
    make_section, make_row, make_label, make_entry,
    make_btn, make_progress, make_scrollable,
)


class TechTool(
    DashboardMixin, BackupMixin, RestoreMixin, OptimizeMixin, RepairMixin,
    InstallMixin, SysInfoMixin, ChecklistMixin, HandoverMixin, HealthMixin,
    OfficeMixin, BsodMixin, PrinterMixin, ConfigMixin,
    NetworkMixin, DriversMixin, WifiMixin, DocxConvertMixin,
):
    """
    Lop chinh - ket hop tat ca Mixin.
    Xu ly: khoi tao window, TaskQueue, state variables.
    Moi thao tac nang (subprocess, IO) phai dung self.tq.submit().
    Log ra UI phai dung self.root.after(0, ...) hoac LogWidget.
    """

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._is_winpe = is_winpe()

        # ── Responsive scaling ────────────────────────────────────
        self._sc  = self._compute_scale()
        self._flbb = ("Segoe UI", self._fs(14), "bold")
        self._fxb  = ("Segoe UI", self._fs(13), "bold")
        self._flb  = ("Segoe UI", self._fs(11), "bold")
        self._fb   = ("Segoe UI", self._fs(10), "bold")
        self._fnb  = ("Segoe UI", self._fs(9),  "bold")
        self._fn   = ("Segoe UI", self._fs(9))
        self._fdb  = ("Segoe UI", self._fs(8),  "bold")
        self._fd   = ("Segoe UI", self._fs(8))
        self._fm   = ("Consolas", self._fs(9))

        # ── Window setup ──────────────────────────────────────────
        self.root.title(f"{APP_TITLE} {APP_VERSION} | {PHONE}")
        self.root.geometry(f"{self._px(1200)}x{self._px(800)}")
        self.root.minsize(self._px(860), self._px(580))
        self.root.configure(bg=C["bg"])
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # ── TaskQueue: quan ly tat ca background thread ───────────
        self.tq = TaskQueue(self.root)

        # ── Enable long path (Windows 10+) ────────────────────────
        try:
            import winreg
            k = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\FileSystem",
                0, winreg.KEY_READ | winreg.KEY_WRITE,
            )
            cur, _ = winreg.QueryValueEx(k, "LongPathsEnabled")
            if cur != 1:
                winreg.SetValueEx(k, "LongPathsEnabled", 0, winreg.REG_DWORD, 1)
            winreg.CloseKey(k)
        except Exception:
            pass

        # ── State variables ───────────────────────────────────────
        self._init_vars()

        # ── Build UI ──────────────────────────────────────────────
        self._apply_styles()
        self._build_layout()

        # ── Init source/target (backup/restore) ───────────────────
        self._init_source()
        self._init_target()

        # ── Preload winget check trong background ─────────────────
        import threading
        threading.Thread(
            target=lambda: runner.has_winget(),   # uses _WingetLocator - finds full path
            daemon=True, name="winget-preload",
        ).start()
        threading.Thread(target=self._check_update_bg, daemon=True, name="update-check").start()

    # ── Scaling ───────────────────────────────────────────────────
    def _compute_scale(self) -> float:
        try:
            self.root.update_idletasks()
            sh = self.root.winfo_screenheight()
        except Exception:
            return 1.0
        if sh >= 1080: return 1.0
        if sh >= 960:  return 0.92
        if sh >= 900:  return 0.88
        if sh >= 800:  return 0.83
        if sh >= 768:  return 0.80
        return 0.75

    def _fs(self, base: int) -> int:
        return max(base - 2, round(base * self._sc))

    def _px(self, base: int) -> int:
        return max(1, round(base * self._sc))

    # ── State variables init ──────────────────────────────────────
    def _init_vars(self) -> None:
        # Backup / restore
        self.win_drive_var    = tk.StringVar()
        self.user_var         = tk.StringVar()
        self.custom_src_var   = tk.StringVar()
        self.source_home_var  = tk.StringVar(value="(chua chon)")
        self.src_status_var   = tk.StringVar()
        self.restore_user_var = tk.StringVar()
        self.custom_tgt_var   = tk.StringVar()
        self.target_home_var  = tk.StringVar(value="(chua chon)")
        self.backup_path_var  = tk.StringVar()
        self.backup_name_var  = tk.StringVar()
        self.restore_path_var = tk.StringVar()
        self.estimate_var     = tk.StringVar()
        self._rst_restore_drivers_var = tk.BooleanVar(value=False)

        # Driver
        self._drv_rst_var        = tk.StringVar()
        self._drv_rst_status_var = tk.StringVar(value="Chua chay")

        # Progress bars
        self.prog_bak_var = tk.IntVar()
        self.prog_bak_lbl = tk.StringVar()
        self.prog_rst_var = tk.IntVar()
        self.prog_rst_lbl = tk.StringVar()
        self.prog_drv_var = tk.IntVar()
        self.prog_drv_lbl = tk.StringVar()

        # Items
        self.items_source: list[Item] = []
        self.items_target: list[Item] = []
        self.check_vars:   dict[str, tk.BooleanVar] = {}
        self.checklist_vars: list[tk.BooleanVar]    = []

        # Copy stats
        import threading
        self._copy_lock      = threading.Lock()
        self._copy_ok        = 0
        self._copy_fail      = 0
        self._copy_skipped   = 0
        self._copy_fail_list: list[tuple[str, str, str]] = []
        self._copy_ok_list:   list[tuple[str, str, int]] = []
        self._copy_skip_list: list[tuple[str, str]]      = []

        # Optimize
        self.opt_actions = optimize_catalog()
        self.opt_vars:       dict[str, tk.BooleanVar] = {}
        self._opt_badges:    dict[str, tk.Label]      = {}
        self._opt_undo_btns: dict[str, tk.Button]     = {}

        # Misc
        _up = os.environ.get("USERPROFILE") or str(Path.home())
        self.battery_out_var  = tk.StringVar(value=str(Path(_up) / "Desktop"))
        self._wifi_path_var   = tk.StringVar()
        self._print_name_var  = tk.StringVar()
        self._print_status_var = tk.StringVar(value="Chua chan doan")

        # Install
        self._winget_status_var = tk.StringVar(value="winget: ?")
        self._inst_sel_count    = tk.StringVar(value="0 app da chon")
        self._inst_search_var   = tk.StringVar()
        self._inst_filter_val   = "all"
        self._inst_chip_btns:   dict = {}
        self._inst_app_widgets: dict = {}
        self._wifi_rst_var      = tk.StringVar()
        self._sw_path_var       = tk.StringVar()
        self._drv_path_var      = tk.StringVar()
        self.dns_preset_var     = tk.StringVar(value="Google (8.8.8.8)")
        self.dns_adapter_var    = tk.StringVar()
        self.net_ping_hosts_var = tk.StringVar(value="8.8.8.8, 1.1.1.1, google.com")
        self.tracert_host_var   = tk.StringVar(value="8.8.8.8")
        self.sw_install_vars:   dict[str, tk.BooleanVar] = {}

        # Config
        self._fw_uac_var      = tk.StringVar(value="Bat")
        self._fw_toast_var    = tk.StringVar(value="Bat")
        self._fw_smartscr_var = tk.StringVar(value="Bat")
        self._fw_firewall_var = tk.StringVar(value="Bat")
        self._fw_secalert_var = tk.StringVar(value="Bat")

        self._cfg_tz_var           = tk.BooleanVar(value=True)
        self._cfg_24h_var          = tk.BooleanVar(value=True)
        self._cfg_explorer_var     = tk.BooleanVar(value=True)
        self._cfg_comma_var        = tk.BooleanVar(value=False)
        self._cfg_ctxmenu_var      = tk.BooleanVar(value=False)
        self._cfg_photoview_var    = tk.BooleanVar(value=True)
        self._cfg_nobrightness_var = tk.BooleanVar(value=False)
        self._cfg_kbd_var          = tk.BooleanVar(value=False)
        self._slp_ac_var   = tk.StringVar(value="0")
        self._slp_bat_var  = tk.StringVar(value="15")
        self._scr_ac_var   = tk.StringVar(value="10")
        self._scr_bat_var  = tk.StringVar(value="5")
        self._slp_both_var = tk.BooleanVar(value=True)
        _cur_user = os.environ.get("USERNAME", "")
        _cur_pc   = os.environ.get("COMPUTERNAME", "")
        self._cfg_cur_user_var = tk.StringVar(value=_cur_user)
        self._cfg_new_user_var = tk.StringVar()
        self._cfg_new_pc_var   = tk.StringVar(value=_cur_pc)
        self._cfg_wg_var       = tk.StringVar(value="WORKGROUP")
        self._cfg_pw_user_var  = tk.StringVar(value=_cur_user)
        self._cfg_pw_new_var   = tk.StringVar()
        self._cfg_pw_show_var  = tk.BooleanVar(value=False)
        self._cfg_pw_status    = tk.StringVar(value="San sang.")
        self._cfg_telemetry_var     = tk.BooleanVar(value=True)
        self._cfg_adid_var          = tk.BooleanVar(value=True)
        self._cfg_acthistory_var    = tk.BooleanVar(value=True)
        self._cfg_tips_var          = tk.BooleanVar(value=True)
        self._cfg_feedback_var      = tk.BooleanVar(value=True)
        self._cfg_diagtrack_var     = tk.BooleanVar(value=True)
        self._cfg_cortana_var       = tk.BooleanVar(value=False)
        self._cfg_localsearch_var   = tk.BooleanVar(value=True)
        self._cfg_prefetch_var      = tk.BooleanVar(value=False)
        self._cfg_visual_var        = tk.BooleanVar(value=True)
        self._cfg_page_file_var     = tk.BooleanVar(value=False)
        self._cfg_ntu_var           = tk.BooleanVar(value=True)
        self._cfg_melt_var          = tk.BooleanVar(value=True)
        self._cfg_hibernate_var     = tk.BooleanVar(value=False)
        self._cfg_svc_xbox_var      = tk.BooleanVar(value=True)
        self._cfg_svc_fax_var       = tk.BooleanVar(value=True)
        self._cfg_wu_auto_var       = tk.StringVar(value="Tu dong")
        self._cfg_wu_p2p_var        = tk.BooleanVar(value=True)
        self._cfg_wu_driver_var     = tk.BooleanVar(value=True)
        self._cfg_dpi_var           = tk.StringVar(value="100")
        self._cfg_dark_var          = tk.StringVar(value="Sang")
        self._cfg_taskbar_var       = tk.BooleanVar(value=True)
        self._cfg_snap_var          = tk.BooleanVar(value=False)
        self._cfg_anim_var          = tk.BooleanVar(value=False)
        self._cfg_region_var        = tk.StringVar(value="vi-VN")
        self._cfg_list_sep_var      = tk.StringVar(value=",")
        self._cfg_date_fmt_var      = tk.StringVar(value="dd/MM/yyyy")
        self._cfg_feasibility: dict[str, tuple[bool, str]] = {}

        # Office
        self._off_new_doc_var    = tk.BooleanVar(value=True)
        self._off_show_after_var = tk.BooleanVar(value=True)
        self._off_normal_var     = tk.BooleanVar(value=True)
        self._off_protview_var   = tk.BooleanVar(value=True)
        self._off_startscr_var   = tk.BooleanVar(value=True)
        self._off_unit_cm_var    = tk.BooleanVar(value=True)
        self._off_spell_var      = tk.BooleanVar(value=True)
        self._off_grammar_var    = tk.BooleanVar(value=True)
        self._off_autosave_var   = tk.BooleanVar(value=True)
        self._off_autorecover_var = tk.BooleanVar(value=True)
        self._off_recent_var     = tk.BooleanVar(value=False)
        self._off_addins_var     = tk.BooleanVar(value=False)
        self._off_hw_accel_var   = tk.BooleanVar(value=False)
        self._olk_cache_days_var = tk.StringVar(value="90")
        self._olk_profile_var    = tk.StringVar(value="")
        self._xl_sheet_count_var = tk.StringVar(value="3")
        self._xl_calc_var        = tk.StringVar(value="Automatic")
        self._xl_path_var        = tk.StringVar()
        self._off_detect_var     = tk.StringVar(value="(chua quet)")

        # Dọn macro Office (docm -> docx)
        self._docx_src_var    = tk.StringVar()
        self._docx_out_var    = tk.StringVar()
        self._docx_deep_var   = tk.BooleanVar(value=False)
        self._docx_force_var  = tk.BooleanVar(value=False)
        self._docx_prog_var   = tk.IntVar(value=0)
        self._docx_prog_lbl   = tk.StringVar(value="Sẵn sàng")
        self._docx_files: list[str] = []
        self._docx_cancel: threading.Event | None = None
        # Cách ly tại chỗ
        self._docx_q_src_var  = tk.StringVar()
        self._docx_q_bak_var  = tk.StringVar(
            value=str(Path(os.environ.get("USERPROFILE", "C:\\")) / "KhanhToolQuarantine"))
        self._docx_q_dry_var  = tk.BooleanVar(value=True)
        self._docx_q_deep_var = tk.BooleanVar(value=False)
        self._docx_q_force_var = tk.BooleanVar(value=False)
        self._docx_q_backup_clean_var = tk.BooleanVar(value=False)
        self._docx_q_undo_done_var = tk.BooleanVar(value=False)
        self._docx_last_journal: str = ""

        # Handover
        self._ho_customer_var   = tk.StringVar()
        self._ho_phone_var      = tk.StringVar()
        self._ho_device_var     = tk.StringVar()
        self._ho_serial_var     = tk.StringVar()
        self._ho_tech_var       = tk.StringVar(value=os.environ.get("USERNAME", ""))
        self._ho_tech_phone_var = tk.StringVar(value=PHONE)
        self._ho_note_var       = tk.StringVar()
        self._ho_out_var        = tk.StringVar(
            value=str(Path(os.environ.get("USERPROFILE", "C:\\Users\\Default")) / "Desktop")
        )
        self._ho_status_var     = tk.StringVar(value="San sang tao bao cao.")
        self._ho_hw_cache: dict = {}
        self._ho_last_report_path: str = ""

    # ── Styles ────────────────────────────────────────────────────
    def _apply_styles(self) -> None:
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TFrame",     background=C["panel"])
        s.configure("TLabel",     background=C["panel"], foreground=C["text"], font=self._fn)
        s.configure("TLabelframe",
                    background=C["panel"], foreground=C["text_dim"],
                    bordercolor=C["border"], font=self._fnb)
        s.configure("TLabelframe.Label", background=C["panel"], foreground=C["accent"])
        s.configure("TEntry",
                    fieldbackground="#21262d", foreground=C["text"],
                    insertcolor=C["text"], bordercolor=C["border"],
                    selectbackground=C["accent"], selectforeground="#ffffff")
        s.configure("TCombobox",
                    fieldbackground="#21262d", foreground=C["text"],
                    background=C["card"], selectbackground=C["accent"],
                    selectforeground="#ffffff")
        s.map("TCombobox",
              fieldbackground=[("readonly", "#21262d")],
              foreground=[("readonly", C["text"])])
        s.configure("TCheckbutton",
                    background=C["card"], foreground=C["text"],
                    indicatorcolor=C["accent"], font=self._fn)
        s.map("TCheckbutton",
              background=[("active", C["card2"])],
              indicatorcolor=[("selected", C["accent"]), ("!selected", "#444c56")],
              foreground=[("active", C["text"])])
        s.configure("TScrollbar",
                    background=C["card2"], troughcolor=C["sidebar"],
                    borderwidth=0, arrowsize=12)
        s.map("TScrollbar", background=[("active", C["accent"])])
        s.configure("Accent.TButton",
                    background=C["accent"], foreground="#ffffff",
                    font=self._fnb, padding=[self._px(14), self._px(7)],
                    borderwidth=0, relief="flat")
        s.map("Accent.TButton",
              background=[("active", C["accent2"]), ("pressed", C["accent2"])])
        s.configure("Success.TButton",
                    background=C["success"], foreground="#ffffff",
                    font=self._fnb, padding=[self._px(12), self._px(6)], borderwidth=0)
        s.map("Success.TButton",
              background=[("active", "#2ea043"), ("pressed", "#2ea043")])
        s.configure("Danger.TButton",
                    background=C["danger"], foreground="#ffffff",
                    font=self._fnb, padding=[self._px(12), self._px(6)], borderwidth=0)
        s.map("Danger.TButton",
              background=[("active", "#da3633"), ("pressed", "#da3633")])
        s.configure("Small.TButton",
                    background=C["card2"], foreground=C["text"],
                    font=self._fd, padding=[self._px(10), self._px(5)], borderwidth=0)
        s.map("Small.TButton",
              background=[("active", C["border"]), ("pressed", C["border"])],
              foreground=[("active", C["text"])])
        s.configure("TProgressbar",
                    troughcolor=C["card"], background=C["accent"],
                    borderwidth=0, thickness=self._px(8))
        s.configure("green.Horizontal.TProgressbar",
                    troughcolor=C["card"], background=C["success"],
                    borderwidth=0, thickness=self._px(8))
        s.configure("TNotebook", background=C["sidebar"], borderwidth=0,
                    tabmargins=[0, 0, 0, 0])
        s.configure("TNotebook.Tab",
                    background=C["sidebar"], foreground=C["text_dim"],
                    font=self._fn, padding=[self._px(14), self._px(8)])
        s.map("TNotebook.Tab",
              background=[("selected", C["panel"])],
              foreground=[("selected", C["text"])])

    # ── Layout ────────────────────────────────────────────────────
    def _build_layout(self) -> None:
        px = self._px
        self.root.configure(bg=C["bg"])

        # Header
        hdr = tk.Frame(self.root, bg=C["sidebar"])
        hdr.pack(fill=tk.X, side=tk.TOP)
        tk.Frame(hdr, bg=C["accent"], height=3).pack(fill=tk.X, side=tk.TOP)
        hdr_inner = tk.Frame(hdr, bg=C["sidebar"])
        hdr_inner.pack(fill=tk.X, padx=px(14), pady=px(7))
        tk.Label(hdr_inner, text="KHANHNQ",
                 font=self._fxb, bg=C["sidebar"], fg=C["text"]).pack(side=tk.LEFT)
        tk.Label(hdr_inner, text=f" {APP_VERSION}",
                 font=self._fd, bg=C["sidebar"], fg=C["text_dim"]).pack(side=tk.LEFT)
        tk.Label(hdr_inner, text=f"  {PHONE}",
                 font=self._fd, bg=C["sidebar"], fg=C["accent"]).pack(side=tk.LEFT)
        self._update_lbl_var = tk.StringVar(value="Kiểm tra update...")
        self._update_btn = tk.Button(hdr_inner, textvariable=self._update_lbl_var, command=self._open_update_page,
                  font=self._fd, bg=C["card"], fg=C["text_dim"], activebackground=C["card2"],
                  activeforeground=C["text"], relief="flat", padx=8, pady=2, cursor="hand2")
        self._update_btn.pack(side=tk.LEFT, padx=(10,0))
        mode_ic = "WinPE" if self._is_winpe else "Windows"
        adm_txt = "Admin" if is_admin() else "User"
        adm_col = C["success"] if is_admin() else C["warning"]
        ps_ok   = runner.has_powershell()
        ps_txt  = "PS:OK" if ps_ok else "PS:X"
        right = tk.Frame(hdr_inner, bg=C["sidebar"])
        right.pack(side=tk.RIGHT)
        tk.Label(right, text=f"{mode_ic}  {ps_txt}",
                 font=self._fd, bg=C["sidebar"], fg=C["text_dim"]).pack(anchor=tk.E)
        tk.Label(right, text=adm_txt,
                 font=self._fdb, bg=C["sidebar"], fg=adm_col).pack(anchor=tk.E)

        # Body
        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill=tk.BOTH, expand=True)

        # Sidebar
        sb_width = px(148)
        sidebar  = tk.Frame(body, bg=C["sidebar"], width=sb_width)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)
        sb_canvas = tk.Canvas(sidebar, bg=C["sidebar"],
                              highlightthickness=0, bd=0, width=sb_width)
        sb_vsb = ttk.Scrollbar(sidebar, orient="vertical", command=sb_canvas.yview)
        sb_canvas.configure(yscrollcommand=sb_vsb.set)
        sb_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb_inner = tk.Frame(sb_canvas, bg=C["sidebar"])
        sb_win = sb_canvas.create_window((0, 0), window=sb_inner, anchor="nw")
        sb_inner.bind("<Configure>",
                      lambda e: sb_canvas.configure(scrollregion=sb_canvas.bbox("all")))
        sb_canvas.bind("<Configure>",
                       lambda e: sb_canvas.itemconfig(sb_win, width=e.width))
        sb_canvas.bind("<Enter>",
                       lambda e: sb_canvas.bind_all(
                           "<MouseWheel>",
                           lambda ev: sb_canvas.yview_scroll(int(-1*(ev.delta/120)), "units")))
        sb_canvas.bind("<Leave>", lambda e: sb_canvas.unbind_all("<MouseWheel>"))

        tk.Frame(body, bg=C["border"], width=1).pack(side=tk.LEFT, fill=tk.Y)
        self._content = tk.Frame(body, bg=C["panel"])
        self._content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._pages:         dict[str, tk.Frame]    = {}
        self._nav_btns:      dict[str, tk.Label]    = {}
        self._page_builders: dict[str, Callable]    = {}
        self._active_key     = ""

        NAV_GROUPS = [
            ("TỔNG QUAN", [
                ("Dashboard",   "dashboard", self._build_dashboard_tab),
            ]),
            ("DỮ LIỆU", [
                ("Sao lưu",     "backup",   self._build_backup_tab),
                ("Khôi phục",   "restore",  self._build_restore_tab),
            ]),
            ("CÔNG CỤ", [
                ("Cấu hình",    "config",   self._build_config_tab),
                ("Tối ưu",      "optimize", self._build_optimize_tab),
                ("Sửa Windows", "repair",   self._build_repair_tab),
                ("BSOD",        "bsod",     self._build_bsod_tab),
                ("Máy in",      "printer",  self._build_printer_tab),
            ]),
            ("THÔNG TIN", [
                ("Hệ thống",    "sysinfo",  self._build_sysinfo_tab),
            ]),
            ("CÀI ĐẶT", [
                ("Phần mềm",    "install",  self._build_install_tab),
                ("Office",      "office",   self._build_office_tab),
            ]),
            ("KHÁC", [
                ("Checklist",   "checklist", self._build_checklist_tab),
                ("Bàn giao",    "handover",  self._build_handover_tab),
            ]),
        ]

        # Sidebar user info
        user_strip = tk.Frame(sb_inner, bg=C["sidebar"])
        user_strip.pack(fill=tk.X, pady=(px(10), px(6)), padx=px(10))
        tk.Label(user_strip, text=f"  {mode_ic}",
                 bg=C["sidebar"], fg=C["text_dim"], font=self._fd).pack(anchor=tk.W)
        tk.Label(user_strip, text=f"  {adm_txt}",
                 bg=C["sidebar"], fg=adm_col, font=self._fdb).pack(anchor=tk.W)
        tk.Label(user_strip, text=f"  {ps_txt}",
                 bg=C["sidebar"], fg=C["text_dim"], font=self._fd).pack(anchor=tk.W)
        tk.Frame(sb_inner, bg=C["border"], height=1).pack(
            fill=tk.X, padx=px(8), pady=(px(4), 0))

        first_key = None
        for group_title, items in NAV_GROUPS:
            g_frame = tk.Frame(sb_inner, bg=C["sidebar"])
            g_frame.pack(fill=tk.X, pady=(px(8), 0))
            tk.Label(g_frame, text=f"  {group_title}",
                     bg=C["sidebar"], fg=C["text_dim"],
                     font=(self._fd[0], self._fd[1], "bold")).pack(
                         anchor=tk.W, padx=px(4))
            for label, key, builder in items:
                self._page_builders[key] = builder
                btn = tk.Label(sb_inner, text=f"  {label}",
                               bg=C["sidebar"], fg=C["text"],
                               font=self._fn, anchor=tk.W, cursor="hand2",
                               padx=px(4), pady=px(5))
                btn.pack(fill=tk.X)
                btn.bind("<Button-1>", lambda e, k=key: self._nav_goto(k))
                btn.bind("<Enter>",    lambda e, b=btn, k=key: b.configure(
                    bg=C["accentbg"] if k != self._active_key else C["accent"]))
                btn.bind("<Leave>",    lambda e, b=btn, k=key: b.configure(
                    bg=C["accentbg"] if k == self._active_key else C["sidebar"]))
                self._nav_btns[key] = btn
                if first_key is None:
                    first_key = key

        tk.Frame(sb_inner, bg=C["border"], height=1).pack(
            fill=tk.X, padx=px(8), pady=px(6))
        tk.Label(sb_inner, text="  KHANHNQ Tech Tool",
                 bg=C["sidebar"], fg=C["text_dim"], font=self._fd).pack(
                     anchor=tk.W, pady=(0, px(8)))

        if first_key:
            self._nav_goto(first_key)

    def _nav_goto(self, key: str) -> None:
        """Chuyen sang page - lazy build lan dau."""
        if key not in self._pages:
            pg = tk.Frame(self._content, bg=C["panel"])
            self._pages[key] = pg
            self._build_page_frame(pg, self._page_builders[key])
        # Deactivate cu
        if self._active_key and self._active_key in self._pages:
            self._pages[self._active_key].pack_forget()
        if self._active_key and self._active_key in self._nav_btns:
            self._nav_btns[self._active_key].configure(bg=C["sidebar"])
        # Activate moi
        self._pages[key].pack(fill=tk.BOTH, expand=True)
        if key in self._nav_btns:
            self._nav_btns[key].configure(bg=C["accentbg"])
        self._active_key = key

    def _build_page_frame(self, pg: tk.Frame, builder: Callable) -> None:
        """Tao scrollable content + bottom bar cho 1 page."""
        px = self._px
        tk.Frame(pg, bg=C["border"], height=1).pack(side=tk.BOTTOM, fill=tk.X)
        bottom = tk.Frame(pg, bg=C["sidebar"], pady=px(8), padx=px(16))
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        canvas = tk.Canvas(pg, bg=C["panel"], highlightthickness=0, bd=0)
        vsb    = ttk.Scrollbar(pg, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        inner  = tk.Frame(canvas, bg=C["panel"])
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(win_id, width=e.width))
        def _bind(e):
            canvas.bind_all("<MouseWheel>",
                lambda ev: canvas.yview_scroll(int(-1*(ev.delta/120)), "units"))
        def _unbind(e):
            canvas.unbind_all("<MouseWheel>")
        canvas.bind("<Enter>", _bind)
        canvas.bind("<Leave>", _unbind)
        inner.bind("<Enter>",  _bind)
        builder(inner, bottom)

    # ── Widget helpers (compat voi feature mixins cu) ─────────────
    def _scrollable(self, parent, bot=None):
        if bot is None:
            bot = tk.Frame(parent, bg=C["panel"])
        return parent, bot

    def _section(self, parent, title, pady=(0, 14)):
        return make_section(parent, title, self._px, pady)

    def _row(self, parent, pady=5):
        return make_row(parent, pady)

    def _label(self, parent, text, dim=False):
        return make_label(parent, text, dim, self._fn)

    def _entry(self, parent, var, expand=True, width=None):
        return make_entry(parent, var, expand, width)

    def _btn(self, parent, text, cmd, accent=False,
             side=tk.LEFT, danger=False, success=False):
        return make_btn(parent, text, cmd, accent, danger, success, side)

    def _log_widget(self, parent, color="#3fb950", height=9):
        from khanh_tool.ui.widgets_lib.log_widget import LogWidget
        lw = LogWidget(parent, self.root, color=color, height=height, font=self._fm)
        lw.frame.pack(fill=tk.BOTH, expand=True,
                      padx=self._px(14), pady=(self._px(8), self._px(4)))
        return lw._txt   # tra ve tk.Text de tuong thich voi code cu

    def _progress(self, parent, var, lbl_var, color="blue"):
        return make_progress(parent, var, lbl_var, color)

    def log(self, widget: tk.Text, msg: str) -> None:
        """
        Thread-safe log vao Text widget.
        Dung root.after(0,...) thay vi ghi truc tiep tu worker thread.
        """
        self.root.after(0, self._log_main, widget, msg)

    def _log_main(self, widget: tk.Text, msg: str) -> None:
        """Chi goi tren main thread."""
        from datetime import datetime
        from khanh_tool.core.constants import LOG_MAX_LINES
        ts = datetime.now().strftime("%H:%M:%S")
        widget.configure(state="normal")
        widget.insert(tk.END, f"[{ts}] {msg}\n")
        line_count = int(widget.index(tk.END).split(".")[0])
        if line_count > LOG_MAX_LINES:
            widget.delete("1.0", f"{line_count - LOG_MAX_LINES}.0")
        widget.see(tk.END)
        widget.configure(state="disabled")

    def _clear_log(self, w: tk.Text) -> None:
        self.root.after(0, lambda: (
            w.configure(state="normal"),
            w.delete("1.0", tk.END),
            w.configure(state="disabled"),
        ))

    # ── TaskQueue helpers cho features ───────────────────────────
    def _run_in_bg(self, slot: str, fn: Callable,
                   *args, on_done: Callable | None = None,
                   on_busy_msg: str = "Dang chay, vui long cho...") -> bool:
        """
        Chay fn trong background. Tu dong block neu slot dang ban.
        Thay the truc tiep threading.Thread().start() - tranh spam click.
        """
        def _busy():
            from tkinter import messagebox
            messagebox.showwarning("Dang chay", on_busy_msg)
        return self.tq.submit(slot, fn, *args, on_done=on_done, on_busy=_busy)

    # ── Shutdown ─────────────────────────────────────────────────

    def _set_update_label(self, txt: str, fg: str = "") -> None:
        """Cap nhat nhan update (an toan tu moi thread)."""
        def _ui():
            try:
                self._update_lbl_var.set(txt)
                if fg and hasattr(self, "_update_btn"):
                    self._update_btn.configure(fg=fg)
            except Exception:
                pass
        try:
            import threading as _th
            if _th.current_thread() is _th.main_thread():
                _ui()
            else:
                self.root.after(0, _ui)
        except Exception:
            pass

    def _update_label_for(self, info) -> tuple[str, str]:
        """Tra ve (text, mau) cho nhan update."""
        if "Chưa cấu hình GITHUB_REPO" in (info.notes or ""):
            return "Update: chưa cấu hình repo", C.get("warning", "#d29922")
        if info.has_update:
            return f"⬆ Có bản mới: {info.latest} — bấm để cập nhật", C.get("success", "#3fb950")
        return f"Đang mới nhất ({info.current})", C.get("text_dim", "#768390")

    def _check_update_bg(self) -> None:
        try:
            from khanh_tool.core.updater import check_for_update
            info = check_for_update(timeout=8)
            self._latest_update_info = info
            txt, fg = self._update_label_for(info)
        except Exception as e:
            self._latest_update_info = None
            txt, fg = "Update: lỗi kiểm tra", C.get("text_dim", "#768390")
            log_event(f"Update check failed: {e}", "WARNING")
        self._set_update_label(txt, fg)

    # ── Tu cap nhat: tai + cai khong can trinh duyet ─────────────
    def _open_update_page(self) -> None:
        """Nut tren header: kiem tra roi tai & cai ban moi."""
        if self.tq.is_busy("update_check") or self.tq.is_busy("app_update"):
            messagebox.showwarning("Cập nhật", "Đang kiểm tra/cập nhật, vui lòng chờ...")
            return
        info = getattr(self, "_latest_update_info", None)
        if info is None:
            self._refresh_update()
            return
        self._offer_update(info)

    def _refresh_update(self) -> None:
        from khanh_tool.core.updater import check_for_update
        self._set_update_label("Đang kiểm tra bản mới...", C.get("text_dim", "#768390"))

        def _done(res):
            if not res.success:
                self._set_update_label("Update: lỗi kiểm tra", C.get("text_dim", "#768390"))
                messagebox.showerror("Cập nhật", f"Không kiểm tra được bản mới:\n{res.error}")
                return
            info = res.value
            self._latest_update_info = info
            txt, fg = self._update_label_for(info)
            self._set_update_label(txt, fg)
            self._offer_update(info)

        self.tq.submit("update_check", lambda: check_for_update(timeout=8), on_done=_done)

    def _offer_update(self, info) -> None:
        from khanh_tool.core import updater

        if "Chưa cấu hình GITHUB_REPO" in (info.notes or ""):
            messagebox.showinfo("Cập nhật", info.notes)
            return

        if not info.has_update:
            if messagebox.askyesno(
                "Cập nhật",
                f"Bạn đang dùng bản mới nhất ({info.current}).\n\nMở trang releases trên GitHub?",
            ):
                updater.open_release_page(info.url)
            return

        # Có bản mới
        if not updater.is_frozen_app():
            messagebox.showinfo(
                "Cập nhật",
                f"Có bản mới {info.latest}.\n\n"
                "Bạn đang chạy từ mã nguồn nên tự cập nhật bằng lệnh:\n"
                "    git pull\n\n"
                "Sau đó chạy lại run.py. (Nút tự cập nhật chỉ dùng cho bản EXE.)",
            )
            return

        if not info.asset_url:
            if messagebox.askyesno(
                "Cập nhật",
                f"Có bản mới {info.latest} nhưng release không có file .zip để tự cài.\n\n"
                "Mở trang tải trên GitHub?",
            ):
                updater.open_release_page(info.url)
            return

        msg = (
            f"Đang dùng: {info.current}\n"
            f"Bản mới: {info.latest}\n\n"
            "Tải và cài đặt ngay?\n\n"
            "• Tool sẽ tự đóng, thay file rồi mở lại\n"
            "• Cấu hình và dữ liệu của bạn được giữ nguyên\n"
            f"• Cần kết nối mạng (~12–30 MB)"
        )
        if messagebox.askyesno("Cập nhật", msg, icon="question"):
            self._download_and_install(info)

    def _download_and_install(self, info) -> None:
        from khanh_tool.core import updater

        base = updater.update_work_dir()
        updater.log_update(f"Bat dau tai {info.latest} vao {base}")
        zip_path = base / f"update-{info.latest or 'latest'}.zip"
        payload = base / "payload"
        state = {"pct": -10}

        def _progress(done: int, total: int) -> None:
            pct = int(done * 100 / total) if total else -1
            if pct >= 0 and pct < 100 and pct - state["pct"] < 2:
                return
            state["pct"] = pct
            txt = f"Đang tải {info.latest}... {pct}%" if pct >= 0 else "Đang tải bản mới..."
            self._set_update_label(txt, C.get("accent2", "#388bfd"))

        def _work():
            updater.download_asset(info.asset_url, zip_path, on_progress=_progress, sha256=info.sha256)
            payload_root = updater.extract_update(zip_path, payload)
            updater.verify_payload(payload_root)
            updater.log_update(f"Da giai nen va kiem tra goi: {payload_root}")
            return payload_root

        def _fail(err) -> None:
            updater.log_update(f"LOI: {err}")
            self._set_update_label("Cập nhật thất bại", C.get("danger", "#f85149"))
            if messagebox.askyesno(
                "Cập nhật",
                f"Không tải/cài được bản mới:\n{err}\n\n"
                f"Chi tiết: {updater.update_log_path()}\n\n"
                "Mở trang tải trên GitHub để cài thủ công?",
                icon="warning",
            ):
                updater.open_release_page(info.url)

        def _done(res):
            if not res.success:
                _fail(res.error)
                return
            try:
                zip_path.unlink(missing_ok=True)
            except Exception:
                pass
            self._set_update_label(f"Đã tải {info.latest}", C.get("success", "#3fb950"))
            if not messagebox.askyesno(
                "Cập nhật",
                f"Đã tải xong {info.latest}.\n\n"
                "Tool sẽ đóng để thay file, rồi tự mở lại sau vài giây.\n"
                "Tiếp tục?",
            ):
                return
            try:
                # Kiem tra lai: AV co the xoa exe trong luc nguoi dung doc hop thoai
                updater.verify_payload(res.value)
                script = updater.write_update_script(updater.install_dir(), res.value)
                updater.log_update("Khoi chay script cap nhat, app se thoat")
                updater.launch_update(script)
            except Exception as e:
                _fail(e)
                return
            self._on_close()

        if not self.tq.submit("app_update", _work, on_done=_done):
            messagebox.showwarning("Cập nhật", "Đang có tiến trình khác, thử lại sau.")


    def _check_app_password(self) -> None:
        """Simple startup password lock. Hash stored in config; empty = disabled."""
        try:
            from khanh_tool.core.app_lock import hash_password, is_legacy, verify_password
            from khanh_tool.core.config import config
            from tkinter import simpledialog, messagebox
        except Exception:
            return
        pw_hash = (config.get("app_password_hash", "") or "").strip()
        if not pw_hash:
            return
        # hide until authenticated
        try:
            self.root.withdraw()
        except Exception:
            pass
        for _ in range(5):
            entered = simpledialog.askstring("Khóa bảo vệ", "Nhập mật khẩu để mở tool:", show="*", parent=self.root)
            if entered is None:
                self.root.destroy()
                return
            if verify_password(entered, pw_hash):
                if is_legacy(pw_hash):
                    config.set("app_password_hash", hash_password(entered))
                    config.save()
                try:
                    self.root.deiconify()
                    self.root.lift()
                    self.root.focus_force()
                except Exception:
                    pass
                return
            messagebox.showerror("Sai mật khẩu", "Mật khẩu không đúng.", parent=self.root)
        messagebox.showerror("Khóa bảo vệ", "Nhập sai quá nhiều lần. Tool sẽ đóng.")
        self.root.destroy()

    def _on_close(self) -> None:
        self.tq.shutdown(wait=False)
        self.root.destroy()

    # ── Compat stubs (giu de khong loi voi code cu) ──────────────
    def _add_scrollable_tab(self, nb, label, builder): pass
    def _nav_select(self, attr: str): pass
    def _build_header(self): pass
    def _build_notebook(self): pass

    # ── Drive / user helpers (dung boi backup/restore mixins) ────
    def _list_drives(self) -> list[str]:
        seen, drives = set(), []
        for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            p = f"{c}:\\"
            if os.path.exists(p) and p not in seen:
                seen.add(p)
                drives.append(p)
        return drives

    def _list_users(self, users_dir: Path) -> list[str]:
        from khanh_tool.core.constants import IGNORE_USERS
        if not users_dir.exists():
            return []
        try:
            return sorted(
                (p.name for p in users_dir.iterdir()
                 if p.is_dir()
                 and p.name not in IGNORE_USERS
                 and not p.name.lower().startswith("default")),
                key=str.lower,
            )
        except Exception:
            return []

    def _refresh_drives(self) -> None:
        all_d  = self._list_drives()
        win_d  = [d for d in all_d if (Path(d) / "Windows" / "System32").exists()]
        vals   = win_d or all_d
        self.src_status_var.set("O co Windows" if win_d else "Tat ca o")
        if hasattr(self, "drive_combo"):
            self.drive_combo["values"] = vals
        if self.win_drive_var.get() not in vals:
            self.win_drive_var.set(vals[0] if vals else "")

    def _refresh_win_users(self) -> None:
        users = self._list_users(sys_drive() / "Users")
        if hasattr(self, "restore_user_combo"):
            self.restore_user_combo["values"] = users
        if users and not self.restore_user_var.get().strip():
            self.restore_user_var.set(users[0])

    def _init_source(self) -> None:
        if self._is_winpe:
            self._refresh_drives()
        else:
            cur = Path(os.environ.get("USERPROFILE") or str(Path.home()))
            self.custom_src_var.set(str(cur))
            self._apply_src_home(cur)

    def _init_target(self) -> None:
        if self._is_winpe:
            self.items_target = []
            self.target_home_var.set("(WinPE: chon thu cong)")
            return
        self._refresh_win_users()
        cur = Path(os.environ.get("USERPROFILE") or str(Path.home()))
        if (sys_drive() / "Users") in cur.parents:
            self.restore_user_var.set(cur.name)
        if self.restore_user_var.get().strip():
            self._on_restore_user_change()
        else:
            self._apply_tgt_home(cur)

    def _on_drive_change(self, auto: bool = False) -> None:
        drive = self.win_drive_var.get().strip()
        if not drive:
            self.items_source = []
            return
        users = self._list_users(Path(drive) / "Users")
        if hasattr(self, "user_combo"):
            self.user_combo["values"] = users
        if users:
            self.user_var.set(users[0])
            self._on_user_change()
        else:
            self.user_var.set("")
            self.items_source = []

    def _on_user_change(self) -> None:
        drive = self.win_drive_var.get().strip()
        user  = self.user_var.get().strip()
        if drive and user:
            self._apply_src_home(Path(drive) / "Users" / user)

    def _on_restore_user_change(self) -> None:
        user = self.restore_user_var.get().strip()
        if user:
            self._apply_tgt_home(sys_drive() / "Users" / user)

    def _browse_src(self) -> None:
        from tkinter import filedialog
        p = filedialog.askdirectory(title="Chon Source")
        if p:
            self.custom_src_var.set(p)

    def _apply_custom_src(self) -> None:
        from tkinter import messagebox
        p = self.custom_src_var.get().strip()
        if not p:
            messagebox.showwarning("Loi", "Chua chon!")
            return
        h = Path(p)
        if not h.exists():
            messagebox.showwarning("Loi", "Khong ton tai!")
            return
        self._apply_src_home(h)

    def _apply_src_home(self, home: Path) -> None:
        self.source_home_var.set(str(home))
        self.items_source = build_items(home)

    def _browse_tgt(self) -> None:
        from tkinter import filedialog
        p = filedialog.askdirectory(title="Chon Target")
        if p:
            self.custom_tgt_var.set(p)

    def _apply_custom_tgt(self) -> None:
        from tkinter import messagebox
        p = self.custom_tgt_var.get().strip()
        if not p:
            messagebox.showwarning("Loi", "Chua chon!")
            return
        h = Path(p)
        if not h.exists():
            messagebox.showwarning("Loi", "Khong ton tai!")
            return
        self._apply_tgt_home(h)

    def _apply_tgt_home(self, home: Path) -> None:
        self.target_home_var.set(str(home))
        self.items_target = build_items(home)

    def _browse(self, var: tk.StringVar) -> None:
        from tkinter import filedialog
        p = filedialog.askdirectory()
        if p:
            var.set(p)

    def _browse_file(self, var: tk.StringVar, default_name: str) -> None:
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All", "*.*")],
            initialfile=default_name,
        )
        if p:
            var.set(p)

    @staticmethod
    def _sanitize(name: str) -> str:
        import re
        return re.sub(r'[\\/:*?"<>|]', "_", name).strip().rstrip(". ").strip()

    def _set_prog(self, var, lbl, done, total, text=None):
        pct = int(done * 100 / total) if total else 0
        var.set(pct)
        lbl.set(text or f"{done}/{total} ({pct}%)")
