from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import html as _html
import threading, os, re, time, hashlib, shutil, tempfile, zlib, json, random, urllib.request, ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable

from khanh_tool.core.constants import C, ITEM_KEYS, IGNORE_USERS, DNS_PRESETS, _RE_IPV4, CHECKLIST_ITEMS, APP_TITLE, APP_VERSION, PHONE
from khanh_tool.core.models import Item, build_items, SESSION, session_record, OptAction, SessionLog
from khanh_tool.core.system import (
    is_admin, is_winpe, sys_drive, fmt_size, get_dir_size,
    safe_path, safe_copy2, classify_error, shorten_path, open_like_double_click,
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


from khanh_tool.services.dashboard_service import PS_VRAM_FN


class HandoverMixin:
    """Mixin — methods được inject vào TechTool."""
    def _build_handover_tab(self, tab, bot=None):
        """
        Tab tạo Báo cáo Bàn giao tự động:
          ┌─ Thông tin khách hàng & kỹ thuật viên ──────────────────┐
          ├─ Tóm tắt phiên làm việc (SESSION events) ───────────────┤
          ├─ Nơi lưu file + [🔍 Thu thập] [📄 Tạo HTML] [🗑 Reset] ─┤
          └─ Log preview ────────────────────────────────────────────┘
        """
        f, bot = self._scrollable(tab, bot)
        px     = self._px

        # ── Header banner ────────────────────────────────────────
        banner = tk.Frame(f, bg=C["accentbg"], pady=px(10))
        banner.pack(fill=tk.X, padx=px(12), pady=(px(8), px(4)))
        tk.Label(banner,
                 text="  📋  BÁO CÁO BÀN GIAO KHÁCH HÀNG",
                 bg=C["accentbg"], fg=C["accent"],
                 font=self._flb).pack(anchor=tk.W, padx=px(6))
        tk.Label(banner,
                 text="  Nhận máy: 📸 Chụp trước khi sửa  →  sửa máy  →  🔍 Thu thập  →  📄 Tạo báo cáo (có so sánh trước/sau)",
                 bg=C["accentbg"], fg=C["text_dim"],
                 font=self._fd).pack(anchor=tk.W, padx=px(6))

        # ── Thông tin khách hàng ─────────────────────────────────
        sec_cust = self._section(f, "👤 Thông tin khách hàng")
        for label, var, placeholder in [
            ("Tên khách hàng",   self._ho_customer_var, "Nguyễn Văn A / Công ty ABC"),
            ("Số điện thoại",    self._ho_phone_var,    "0912 345 678"),
            ("Tên thiết bị",     self._ho_device_var,   "Laptop Dell Inspiron 15 / PC phòng kế toán"),
            ("Số Serial / IMEI", self._ho_serial_var,   "(để trống nếu không biết)"),
        ]:
            row = self._row(sec_cust, pady=px(3))
            tk.Label(row, text=f"  {label}:",
                     bg=C["panel"], fg=C["text_dim"],
                     font=self._fd, width=20, anchor=tk.W).pack(side=tk.LEFT)
            ent = tk.Entry(row, textvariable=var,
                           bg=C["card"], fg=C["text"],
                           insertbackground=C["text"],
                           font=self._fn, relief="flat",
                           highlightthickness=1,
                           highlightbackground=C["border"],
                           highlightcolor=C["accent"])
            ent.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(8)))
            self._ho_placeholders = getattr(self, "_ho_placeholders", set())
            self._ho_placeholders.add(placeholder)
            if not var.get():
                ent.insert(0, placeholder)
            ent.bind("<FocusIn>",
                     lambda e, p=placeholder, v=var:
                         (v.set("") if v.get() == p else None))

        # ── Thông tin kỹ thuật viên ──────────────────────────────
        sec_tech = self._section(f, "🔧 Kỹ thuật viên")
        for label, var in [
            ("Tên KTV",          self._ho_tech_var),
            ("SĐT KTV",          self._ho_tech_phone_var),
        ]:
            row = self._row(sec_tech, pady=px(3))
            tk.Label(row, text=f"  {label}:",
                     bg=C["panel"], fg=C["text_dim"],
                     font=self._fd, width=20, anchor=tk.W).pack(side=tk.LEFT)
            tk.Entry(row, textvariable=var,
                     bg=C["card"], fg=C["text"],
                     insertbackground=C["text"],
                     font=self._fn, relief="flat",
                     highlightthickness=1,
                     highlightbackground=C["border"],
                     highlightcolor=C["accent"]
                     ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(8)))

        # Ghi chú thêm
        row_note = self._row(sec_tech, pady=px(3))
        tk.Label(row_note, text="  Ghi chú:",
                 bg=C["panel"], fg=C["text_dim"],
                 font=self._fd, width=20, anchor=tk.W).pack(side=tk.LEFT)
        tk.Entry(row_note, textvariable=self._ho_note_var,
                 bg=C["card"], fg=C["text"],
                 insertbackground=C["text"],
                 font=self._fn, relief="flat",
                 highlightthickness=1,
                 highlightbackground=C["border"],
                 highlightcolor=C["accent"]
                 ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(8)))

        # ── Tóm tắt phiên hiện tại ──────────────────────────────
        sec_sum = self._section(f, "📊 Phiên làm việc hiện tại")
        self._ho_summary_frame = tk.Frame(sec_sum, bg=C["card"],
                                          relief="flat", pady=px(6))
        self._ho_summary_frame.pack(fill=tk.X, padx=px(4), pady=px(4))
        self._ho_sum_lbl = tk.Label(
            self._ho_summary_frame,
            text="  (Nhấn 🔄 Làm mới để xem thống kê phiên làm việc)",
            bg=C["card"], fg=C["text_dim"], font=self._fd, anchor=tk.W, justify=tk.LEFT)
        self._ho_sum_lbl.pack(anchor=tk.W, padx=px(8))

        row_sum = self._row(sec_sum, pady=(0, px(4)))
        self._btn(row_sum, "🔄 Làm mới thống kê", self._ho_refresh_summary)
        self._btn(row_sum, "🗑 Xóa lịch sử phiên",
                  lambda: (SESSION.clear(),
                           self._ho_status_var.set("✅ Đã xóa lịch sử phiên."),
                           self._ho_refresh_summary()))

        # ── Nơi lưu file ─────────────────────────────────────────
        sec_out = self._section(f, "📁 Nơi lưu báo cáo")
        row_out = self._row(sec_out, pady=px(4))
        tk.Label(row_out, text="  Thư mục:",
                 bg=C["panel"], fg=C["text_dim"],
                 font=self._fd, width=12, anchor=tk.W).pack(side=tk.LEFT)
        tk.Entry(row_out, textvariable=self._ho_out_var,
                 bg=C["card"], fg=C["text"],
                 insertbackground=C["text"],
                 font=self._fn, relief="flat",
                 highlightthickness=1,
                 highlightbackground=C["border"],
                 highlightcolor=C["accent"]
                 ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(4)))
        def _ho_browse_out():
            d = filedialog.askdirectory(title="Chọn thư mục lưu báo cáo")
            if d:
                self._ho_out_var.set(d)
        self._btn(row_out, "📁", _ho_browse_out)

        # ── Status bar ───────────────────────────────────────────
        status_bar = tk.Frame(f, bg=C["card"], pady=px(5))
        status_bar.pack(fill=tk.X, padx=px(12), pady=(px(2), px(4)))
        tk.Label(status_bar, textvariable=self._ho_status_var,
                 bg=C["card"], fg=C["accent"],
                 font=self._fn, anchor=tk.W).pack(side=tk.LEFT, padx=px(8))

        # ── Log preview ──────────────────────────────────────────
        self.log_handover = self._log_widget(f, color="#fbbf24", height=10)

        # ── Bottom buttons ───────────────────────────────────────
        self._btn(bot, "🗑 Xóa Log",
                  lambda: self._clear_log(self.log_handover))
        self._btn(bot, "📸 Chụp trước khi sửa", self._health_take_before)
        self._btn(bot, "🔍 Thu thập dữ liệu máy",
                  self._ho_collect_hw, accent=False)
        self._btn(bot, "📄 Tạo Báo cáo HTML",
                  self._ho_generate_report, accent=True, side=tk.RIGHT)
        self._btn(bot, "🖨 Mở báo cáo",
                  self._ho_open_last_report, side=tk.RIGHT)

        # Tự động làm mới tóm tắt khi mở tab
        self.root.after(100, self._ho_refresh_summary)

    def _ho_refresh_summary(self) -> None:
        """Cập nhật tóm tắt phiên làm việc trong UI."""
        events  = SESSION.get_events()
        summary = SESSION.summary
        dur     = SESSION.duration_str
        total   = len(events)

        cats: dict[str, int] = {}
        for ev in events:
            cats[ev["category"]] = cats.get(ev["category"], 0) + 1

        icon_map = SessionLog.ICONS
        cat_text = "  |  ".join(
            f"{icon_map.get(k, '•')} {k.capitalize()}: {v}"
            for k, v in sorted(cats.items(), key=lambda x: -x[1])
        ) or "(Chưa có thao tác nào)"

        text = (
            f"  ⏱ Thời gian làm việc: {dur}    "
            f"📋 Tổng thao tác: {total}\n"
            f"  ✅ Thành công: {summary['success']}   "
            f"⚠ Cảnh báo: {summary['warning']}   "
            f"❌ Lỗi: {summary['failed']}\n"
            f"  {cat_text}"
        )
        if hasattr(self, "_ho_sum_lbl"):
            self._ho_sum_lbl.configure(text=text, fg=C["text"])

    def _ho_collect_hw(self, then=None) -> None:
        """
        Thu thập thông tin phần cứng, S.M.A.R.T, danh sách phần mềm
        bằng PowerShell CIM — lưu vào _ho_hw_cache để dùng khi generate.
        `then` chạy trên luồng chính sau khi thu thập thành công.
        """
        log_w = self.log_handover
        self._ho_status_var.set("⏳ Đang thu thập dữ liệu phần cứng…")

        def task():
            self.log(log_w, "═" * 56)
            self.log(log_w, "🔍 Thu thập thông tin hệ thống…")

            ps_map = {
                "os":    r"""
$os = Get-CimInstance Win32_OperatingSystem
"$($os.Caption) $($os.Version) ($($os.OSArchitecture))"
""",
                "cpu":   r"""
$c = Get-CimInstance Win32_Processor | Select-Object -First 1
"$($c.Name) | $($c.NumberOfCores) cores / $($c.NumberOfLogicalProcessors) threads | $($c.MaxClockSpeed) MHz"
""",
                "ram":   r"""
$total = (Get-CimInstance Win32_PhysicalMemory | Measure-Object Capacity -Sum).Sum / 1GB
$sticks = Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
    "$([math]::Round($_.Capacity/1GB,0))GB $($_.Speed)MHz $($_.Manufacturer)"
}
"Tổng: $([math]::Round($total,1)) GB | " + ($sticks -join " | ")
""",
                "disk":  r"""
Get-CimInstance Win32_DiskDrive | ForEach-Object {
    $gb = [math]::Round($_.Size/1GB,1)
    "$($_.Model)  ${gb}GB  $($_.MediaType)"
}
""",
                "gpu":   PS_VRAM_FN + r"""
Get-CimInstance Win32_VideoController | ForEach-Object {
    $v = Get-Vram $_
    $ram = if($v){ "$([math]::Round($v/1MB,0)) MB" }else{"N/A"}
    "$($_.Name) | VRAM: $ram | Driver: $($_.DriverVersion)"
}
""",
                "mb":    r"""
$b = Get-CimInstance Win32_BaseBoard
"$($b.Manufacturer) $($b.Product) | S/N: $($b.SerialNumber)"
""",
                "sw":    r"""
Get-ItemProperty `
  HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,
  HKLM:\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* `
  -EA SilentlyContinue |
Where-Object { $_.DisplayName -and $_.DisplayName.Trim() -ne '' } |
Select-Object DisplayName, DisplayVersion, Publisher |
Sort-Object DisplayName |
ForEach-Object { "APP|$($_.DisplayName)|$($_.DisplayVersion)|$($_.Publisher)" }
""",
                "net":   r"""
Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | ForEach-Object {
    $ip = (Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -EA SilentlyContinue).IPAddress
    "$($_.Name) | $($_.LinkSpeed) | MAC: $($_.MacAddress) | IP: $ip"
}
""",
                "lic":   r"""
$st = @{0='Chưa kích hoạt';1='Đã kích hoạt';2='Gia hạn OOB';3='Gia hạn OOT';4='Không chính hãng';5='Thông báo (Notification)';6='Gia hạn mở rộng'}
try {
  $prods = @(Get-CimInstance SoftwareLicensingProduct -Filter "PartialProductKey IS NOT NULL" -EA Stop)
} catch {
  "ERR|$($_.Exception.Message.Trim())"
  return
}
if($prods.Count -eq 0){ "ERR|Không tìm thấy sản phẩm nào có key cài đặt"; return }
$prods | ForEach-Object {
    $s = $st[[int]$_.LicenseStatus]; if(-not $s){ $s = "Không rõ ($($_.LicenseStatus))" }
    $ch = ($_.Description -split ',')[1]
    if($ch){ $ch = $ch.Trim() } else { $ch = '' }
    $exp = ''
    if($_.LicenseStatus -eq 1 -and $_.GracePeriodRemaining -gt 0){
        $exp = (Get-Date).AddMinutes($_.GracePeriodRemaining).ToString('dd/MM/yyyy')
    }
    "LIC|$($_.Name)|$($_.LicenseStatus)|$s|$ch|$($_.PartialProductKey)|$exp"
}
""",
                "temp":  r"""
try {
    $zones = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -EA Stop
    $zones | ForEach-Object {
        $c = [math]::Round(($_.CurrentTemperature - 2732) / 10, 1)
        "CPU Zone: ${c}°C"
    }
} catch { "N/A (WMI ACPI không hỗ trợ)" }
""",
            }

            from khanh_tool.services import disk_health, health_score
            # Không đặt UTF-8 thì chữ tiếng Việt do script in ra bị vỡ dấu
            utf8 = "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
            cache: dict[str, list] = {}
            with ThreadPoolExecutor(max_workers=5) as ex:
                futs = {ex.submit(run_ps, utf8 + ps, 25): key
                        for key, ps in ps_map.items()}
                health_fut = ex.submit(health_score.collect)
                for fut, key in futs.items():
                    try:
                        _, out = fut.result()
                        lines = [l.strip() for l in
                                 (out or "").splitlines() if l.strip()]
                        cache[key] = lines
                    except Exception as e:
                        cache[key] = [f"(lỗi: {e})"]
                try:
                    cache["health"] = health_fut.result()
                    cache["smart"] = cache["health"]["disks"]
                except Exception as e:
                    self.log(log_w, f"  ⚠ Không chấm được sức khoẻ máy: {e}")

            self._ho_hw_cache = cache

            # Preview trong log
            for label, key in [
                ("OS",      "os"),
                ("CPU",     "cpu"),
                ("RAM",     "ram"),
                ("Disk",    "disk"),
                ("GPU",     "gpu"),
                ("Network", "net"),
            ]:
                self.log(log_w, f"  {label}:")
                for line in cache.get(key, [])[:3]:
                    self.log(log_w, f"    {line}")

            for line in (health_score.report_lines(cache["health"]) if "health" in cache
                         else disk_health.report_lines([])):
                self.log(log_w, f"  {line}")

            for l in cache.get("lic", []):
                if l.startswith("LIC|"):
                    p = l.split("|")
                    self.log(log_w, f"  🔑 {p[1]}: {p[3] if len(p) > 3 else '?'}")

            n_apps = sum(1 for l in cache.get("sw", [])
                         if l.startswith("APP|"))
            self.log(log_w, f"  📦 Phần mềm đã cài: {n_apps} ứng dụng")
            self.log(log_w, "✅ Thu thập hoàn tất — nhấn 📄 Tạo Báo cáo HTML")
            self.log(log_w, "═" * 56)
            self.root.after(0, lambda: self._ho_status_var.set(
                f"✅ Thu thập xong: {n_apps} app | Sẵn sàng tạo báo cáo"))

        def done(res):
            if not res.success:
                self._ho_status_var.set(f"❌ Lỗi thu thập: {res.error}")
            elif then:
                then()

        self.tq.submit("general", task, on_done=done, on_busy=self._ho_busy)

    def _ho_busy(self) -> None:
        self._ho_status_var.set("⏳ Đang có việc khác chạy — đợi xong rồi bấm lại.")

    def _ho_generate_report(self) -> None:
        """Tổng hợp dữ liệu → render HTML → lưu file → mở browser."""
        customer = self._ho_field(self._ho_customer_var) or "Khách hàng"
        tech     = self._ho_field(self._ho_tech_var)     or "Kỹ thuật viên"
        out_dir  = Path(self._ho_out_var.get().strip())
        log_w    = self.log_handover

        # Chưa có dữ liệu máy → thu thập xong mới quay lại tạo báo cáo
        if not self._ho_hw_cache:
            self.log(log_w, "🔍 Chưa có dữ liệu máy — thu thập trước rồi tự tạo báo cáo…")
            self._ho_collect_hw(then=self._ho_generate_report)
            return

        self._ho_status_var.set("⏳ Đang tạo báo cáo HTML…")

        def task():
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "Lỗi thư mục", str(e)))
                return

            html = self._ho_build_html()
            ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe = re.sub(r'[\\/:*?"<>|]', "_", customer)[:30]
            fname = f"BanGiao_{safe}_{ts}.html"
            fpath = out_dir / fname

            try:
                fpath.write_text(html, encoding="utf-8")
                self._ho_last_report_path = str(fpath)
                self.log(log_w, f"✅ Đã tạo báo cáo: {fpath.name}")
                self.log(log_w, f"   📁 {fpath}")
                session_record("system", "Tạo Báo cáo Bàn giao",
                               "success", str(fpath))
                self.root.after(0, lambda: self._ho_status_var.set(
                    f"✅ {fname} — Nhấn 🖨 Mở báo cáo để xem và in"))
                self.root.after(200, self._ho_open_last_report)
            except Exception as e:
                self.log(log_w, f"❌ Lỗi ghi file: {e}")
                self.root.after(0, lambda: self._ho_status_var.set(
                    f"❌ Lỗi: {e}"))

        self.tq.submit("general", task, on_busy=self._ho_busy)

    def _ho_field(self, var) -> str:
        """Giá trị ô nhập, bỏ qua nếu vẫn là chữ gợi ý (placeholder)."""
        v = var.get().strip()
        return "" if v in getattr(self, "_ho_placeholders", ()) else v

    def _ho_open_last_report(self) -> None:
        """Mở báo cáo HTML vừa tạo trong trình duyệt mặc định."""
        if self._ho_last_report_path and Path(self._ho_last_report_path).exists():
            try:
                open_like_double_click(self._ho_last_report_path)
            except OSError as e:
                messagebox.showerror(
                    "Không mở được báo cáo",
                    f"{e}\n\nMở trực tiếp file này:\n{self._ho_last_report_path}")
        else:
            messagebox.showinfo("Chưa có báo cáo",
                                "Nhấn 📄 Tạo Báo cáo HTML trước.")

    def _ho_build_html(self) -> str:
        """
        Render toàn bộ báo cáo bàn giao thành HTML self-contained.
        Không cần thư viện ngoài — CSS inline, có nút In (Print).
        Các section:
          1. Header thông tin khách hàng / kỹ thuật viên
          2. Cấu hình phần cứng (CPU, RAM, Disk, GPU, Network)
          3. Tình trạng S.M.A.R.T ổ cứng
          4. Phần mềm đã cài (danh sách có thể cuộn)
          5. Thao tác đã thực hiện trong phiên làm việc
          6. Footer ký xác nhận
        """
        now_str  = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        esc      = lambda v: _html.escape(str(v), quote=True)
        customer = esc(self._ho_field(self._ho_customer_var)   or "—")
        phone_c  = esc(self._ho_field(self._ho_phone_var)      or "—")
        device   = esc(self._ho_field(self._ho_device_var)     or "—")
        serial   = esc(self._ho_field(self._ho_serial_var)     or "—")
        tech     = esc(self._ho_field(self._ho_tech_var)       or "—")
        phone_t  = esc(self._ho_field(self._ho_tech_phone_var) or PHONE)
        note     = esc(self._ho_field(self._ho_note_var)       or "")
        dur      = SESSION.duration_str
        cache    = self._ho_hw_cache

        # ── Hardware rows ─────────────────────────────────────
        def hw_rows(key: str, max_items: int = 6) -> str:
            lines = cache.get(key, [])
            if not lines:
                return "<tr><td colspan='2' class='dim'>Không có dữ liệu</td></tr>"
            rows = []
            for i, line in enumerate(lines[:max_items]):
                bg = "#f9fafb" if i % 2 == 0 else "#ffffff"
                rows.append(
                    f"<tr style='background:{bg}'>"
                    f"<td style='width:24px;color:#6b7280'>{i+1}</td>"
                    f"<td>{esc(line)}</td></tr>"
                )
            return "\n".join(rows)

        # ── SMART rows ────────────────────────────────────────
        def smart_rows() -> str:
            disks = cache.get("smart", [])
            if not disks:
                return "<tr><td colspan='3' class='dim'>Không có dữ liệu S.M.A.R.T</td></tr>"
            colors = {"ok": "#166534", "warn": "#92400e", "bad": "#991b1b"}
            rows = []
            for d in disks:
                color = colors.get(d["level"], "#6b7280")
                detail = esc(" · ".join(d["details"]))
                if detail:
                    detail = f"<div style='font-size:11px;font-weight:400;color:#6b7280'>{detail}</div>"
                rows.append(
                    f"<tr>"
                    f"<td><strong>{esc(d['model'])}</strong></td>"
                    f"<td style='color:{color};font-weight:600'>{d['icon']} {esc(d['verdict'])}{detail}</td>"
                    f"<td>{esc(d['size_text'])}</td>"
                    f"</tr>"
                )
            return "\n".join(rows)

        # ── Software table ────────────────────────────────────
        def software_rows() -> str:
            apps = [l for l in cache.get("sw", []) if l.startswith("APP|")]
            if not apps:
                return "<tr><td colspan='3' class='dim'>Không có dữ liệu</td></tr>"
            rows = []
            for i, raw in enumerate(apps[:200]):
                parts = raw.split("|")
                if len(parts) < 4:
                    continue
                name, ver, pub = (esc(x) for x in parts[1:4])
                bg = "#f9fafb" if i % 2 == 0 else "#ffffff"
                rows.append(
                    f"<tr style='background:{bg}'>"
                    f"<td>{i+1}</td>"
                    f"<td><strong>{name}</strong></td>"
                    f"<td style='color:#6b7280'>{ver}</td>"
                    f"<td style='color:#6b7280'>{pub[:40]}</td>"
                    f"</tr>"
                )
            if len(apps) > 200:
                rows.append(
                    f"<tr><td colspan='4' class='dim'>"
                    f"… và {len(apps)-200} ứng dụng khác</td></tr>"
                )
            return "\n".join(rows)

        # ── Session events table ──────────────────────────────
        def event_rows() -> str:
            events = SESSION.get_events()
            if not events:
                return ("<tr><td colspan='4' class='dim'>"
                        "Không có thao tác nào được ghi lại trong phiên này.</td></tr>")
            color_map = {
                "success": ("#166534", "#dcfce7", "✅"),
                "warning": ("#92400e", "#fef3c7", "⚠"),
                "failed":  ("#991b1b", "#fee2e2", "❌"),
                "info":    ("#1e40af", "#dbeafe", "ℹ"),
            }
            icon_map = SessionLog.ICONS
            rows = []
            for i, ev in enumerate(events):
                st     = esc(ev.get("status", "info"))
                fc, bg, badge = color_map.get(st, ("#374151", "#f3f4f6", "•"))
                cat    = esc(ev.get("category", ""))
                icon   = icon_map.get(cat, "•")
                action = esc(ev.get("action", ""))
                detail = esc(ev.get("detail", ""))
                ts     = esc(ev.get("ts", ""))
                row_bg = "#f9fafb" if i % 2 == 0 else "#ffffff"
                _ds    = "color:#6b7280;font-size:11px"
                detail_html = (
                    "<br><span style='" + _ds + "'>" + detail + "</span>"
                    if detail else ""
                )
                rows.append(
                    f"<tr style='background:{row_bg}'>"
                    f"<td style='color:#6b7280;font-size:11px'>{ts}</td>"
                    f"<td>{icon} <span style='color:#6b7280'>{cat}</span></td>"
                    f"<td><strong>{action}</strong></td>"
                    f"<td>"
                    f"<span style='background:{bg};color:{fc};"
                    f"padding:2px 8px;border-radius:4px;font-size:11px'>"
                    f"{badge} {st}</span>"
                    f"{detail_html}"
                    f"</td>"
                    f"</tr>"
                )
            return "\n".join(rows)

        # ── License rows ─────────────────────────────────────
        def license_rows() -> str:
            raw = cache.get("lic", [])
            lines = [l for l in raw if l.startswith("LIC|")]
            if not lines:
                err = next((l[4:] for l in raw if l.startswith("ERR|")), "")
                return ("<tr><td colspan='4' class='dim'>"
                        "Không đọc được thông tin bản quyền"
                        + (f": {esc(err)}" if err else "")
                        + "</td></tr>")
            rows = []
            for i, line in enumerate(lines[:8]):
                parts = (line.split("|") + [""] * 7)[1:7]
                name, code, status, channel, pkey, exp = parts
                ok = code.strip() == "1"
                fc, bg, badge = (("#065f46", "#d1fae5", "✅") if ok
                                 else ("#991b1b", "#fee2e2", "⚠"))
                status_txt = esc(status) + (f"<br><span class='dim'>Hết hạn: {esc(exp)}</span>" if exp else "")
                row_bg = "#f9fafb" if i % 2 == 0 else "#ffffff"
                rows.append(
                    f"<tr style='background:{row_bg}'>"
                    f"<td>{esc(name)}</td>"
                    f"<td><span style='background:{bg};color:{fc};"
                    f"padding:2px 8px;border-radius:4px;font-size:11px'>"
                    f"{badge} {status_txt}</span></td>"
                    f"<td>{esc(channel) or '—'}</td>"
                    f"<td style='font-family:monospace'>"
                    f"{'*****-' + esc(pkey) if pkey else '—'}</td>"
                    f"</tr>"
                )
            return "\n".join(rows)

        # ── OS / net info ────────────────────────────────────
        os_info  = esc(((cache.get("os",  ["N/A"])[:1] or ["N/A"])[0])[:60])
        cpu_info = esc((cache.get("cpu", ["N/A"])[:1] or ["N/A"])[0])
        ram_info = esc((cache.get("ram", ["N/A"])[:1] or ["N/A"])[0])
        temp_info = "<br>".join(esc(t) for t in cache.get("temp", ["N/A"])[:3]) or "N/A"
        n_apps   = sum(1 for l in cache.get("sw", []) if l.startswith("APP|"))

        from khanh_tool.features.health_report import health_section
        from khanh_tool.services import health_score
        health_html = (health_section(cache["health"], health_score.load_before())
                       if cache.get("health") else "")

        summary  = SESSION.summary
        ev_count = len(SESSION.get_events())

        # ── HTML Template ─────────────────────────────────────
        return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Báo cáo Bàn giao — {customer}</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 13px; color: #1f2937;
    background: #f3f4f6; padding: 24px;
  }}
  .page {{ max-width: 960px; margin: 0 auto; background: white;
           border-radius: 12px; box-shadow: 0 4px 24px rgba(0,0,0,.08);
           overflow: hidden; }}

  /* ─── Header ─── */
  .header {{
    background: linear-gradient(135deg, #1e3a8a 0%, #2563eb 100%);
    color: white; padding: 28px 36px;
  }}
  .header h1 {{ font-size: 22px; font-weight: 700; margin-bottom: 4px; }}
  .header .sub {{ font-size: 13px; opacity: .8; margin-bottom: 16px; }}
  .header-grid {{
    display: grid; grid-template-columns: 1fr 1fr;
    gap: 12px; margin-top: 16px;
  }}
  .info-block {{
    background: rgba(255,255,255,.12);
    border-radius: 8px; padding: 12px 16px;
  }}
  .info-block h3 {{
    font-size: 11px; text-transform: uppercase;
    letter-spacing: .08em; opacity: .7; margin-bottom: 6px;
  }}
  .info-block .val {{ font-size: 14px; font-weight: 600; }}
  .info-block .row-item {{ display: flex; gap: 8px;
    font-size: 12px; margin-top: 4px; }}
  .info-block .lbl {{ opacity: .7; min-width: 80px; }}

  /* ─── Summary bar ─── */
  .summary-bar {{
    display: flex; gap: 0; border-bottom: 1px solid #e5e7eb;
  }}
  .sum-cell {{
    flex: 1; padding: 14px 0; text-align: center;
    border-right: 1px solid #e5e7eb;
  }}
  .sum-cell:last-child {{ border-right: none; }}
  .sum-cell .num {{ font-size: 24px; font-weight: 700; }}
  .sum-cell .lbl {{ font-size: 11px; color: #6b7280; margin-top: 2px; }}
  .sum-ok   .num {{ color: #166534; }}
  .sum-warn .num {{ color: #92400e; }}
  .sum-fail .num {{ color: #991b1b; }}
  .sum-dur  .num {{ color: #1e40af; font-size: 18px; }}

  /* ─── Sections ─── */
  .section {{ padding: 24px 36px; border-bottom: 1px solid #e5e7eb; }}
  .section:last-child {{ border-bottom: none; }}
  .section-title {{
    font-size: 15px; font-weight: 700; color: #1e3a8a;
    margin-bottom: 14px; display: flex; align-items: center; gap: 8px;
  }}
  .section-title::after {{
    content: ''; flex: 1; height: 1px; background: #e5e7eb;
  }}

  /* ─── Tables ─── */
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th {{
    background: #f8fafc; color: #374151; font-weight: 600;
    padding: 8px 12px; text-align: left;
    border-bottom: 2px solid #e5e7eb;
    font-size: 11px; text-transform: uppercase; letter-spacing: .05em;
  }}
  td {{ padding: 7px 12px; border-bottom: 1px solid #f3f4f6; }}
  tr:last-child td {{ border-bottom: none; }}
  .dim {{ color: #9ca3af; font-style: italic; }}

  /* ─── SMART badges ─── */
  .badge-ok   {{ background:#dcfce7; color:#166534;
                 padding:2px 10px; border-radius:12px; font-size:11px; }}
  .badge-warn {{ background:#fee2e2; color:#991b1b;
                 padding:2px 10px; border-radius:12px; font-size:11px; }}

  /* ─── Note box ─── */
  .note-box {{
    background: #fef9c3; border: 1px solid #fde68a;
    border-radius: 8px; padding: 12px 16px;
    font-size: 12px; color: #78350f; margin-top: 4px;
  }}

  /* ─── Signature ─── */
  .sign-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 40px;
    margin-top: 16px;
  }}
  .sign-box {{ text-align: center; }}
  .sign-box .title {{ font-weight: 600; margin-bottom: 60px; }}
  .sign-box .name {{
    border-top: 1px solid #374151; padding-top: 6px;
    font-size: 11px; color: #6b7280;
  }}

  /* ─── Footer ─── */
  .footer {{
    background: #1e3a8a; color: rgba(255,255,255,.7);
    text-align: center; font-size: 11px; padding: 12px;
  }}
  .footer strong {{ color: white; }}

  /* ─── Scrollable sw list ─── */
  .sw-wrap {{ max-height: 340px; overflow-y: auto;
              border: 1px solid #e5e7eb; border-radius: 6px; }}

  /* ─── Print ─── */
  .no-print {{ text-align: center; padding: 16px; background: #f0f9ff;
               border-bottom: 1px solid #bae6fd; }}
  .print-btn {{
    background: #2563eb; color: white; border: none;
    padding: 10px 28px; border-radius: 8px; font-size: 14px;
    font-weight: 600; cursor: pointer; margin-right: 8px;
  }}
  .print-btn:hover {{ background: #1d4ed8; }}
  @media print {{
    body {{ background: white; padding: 0; }}
    .page {{ box-shadow: none; border-radius: 0; }}
    .no-print {{ display: none !important; }}
    .sw-wrap {{ max-height: none; overflow: visible; }}
  }}
</style>
</head>
<body>
<div class="page">

  <!-- Print bar -->
  <div class="no-print">
    <button class="print-btn" onclick="window.print()">🖨 In báo cáo (Ctrl+P)</button>
    <span style="color:#6b7280;font-size:12px">
      Chọn "Save as PDF" trong hộp thoại in để lưu PDF
    </span>
  </div>

  <!-- Header -->
  <div class="header">
    <h1>📋 Báo cáo Bàn giao Máy tính</h1>
    <div class="sub">Ngày: {now_str} &nbsp;|&nbsp; Thời gian làm việc: {dur}</div>
    <div class="header-grid">
      <div class="info-block">
        <h3>👤 Khách hàng</h3>
        <div class="val">{customer}</div>
        <div class="row-item"><span class="lbl">SĐT:</span> {phone_c}</div>
        <div class="row-item"><span class="lbl">Thiết bị:</span> {device}</div>
        <div class="row-item"><span class="lbl">Serial:</span> {serial}</div>
      </div>
      <div class="info-block">
        <h3>🔧 Kỹ thuật viên</h3>
        <div class="val">{tech}</div>
        <div class="row-item"><span class="lbl">SĐT:</span> {phone_t}</div>
        <div class="row-item"><span class="lbl">Hệ điều hành:</span> {os_info}</div>
        <div class="row-item"><span class="lbl">Công cụ:</span> KHANHNQ Tool {APP_VERSION}</div>
      </div>
    </div>
  </div>

  <!-- Summary bar -->
  <div class="summary-bar">
    <div class="sum-cell sum-ok">
      <div class="num">{summary['success']}</div>
      <div class="lbl">✅ Thành công</div>
    </div>
    <div class="sum-cell sum-warn">
      <div class="num">{summary['warning']}</div>
      <div class="lbl">⚠ Cảnh báo</div>
    </div>
    <div class="sum-cell sum-fail">
      <div class="num">{summary['failed']}</div>
      <div class="lbl">❌ Lỗi</div>
    </div>
    <div class="sum-cell">
      <div class="num" style="color:#374151">{ev_count}</div>
      <div class="lbl">📋 Tổng thao tác</div>
    </div>
    <div class="sum-cell sum-dur">
      <div class="num">{dur}</div>
      <div class="lbl">⏱ Thời gian làm</div>
    </div>
    <div class="sum-cell">
      <div class="num" style="color:#374151">{n_apps}</div>
      <div class="lbl">📦 App đã cài</div>
    </div>
  </div>

  {health_html}

  <!-- Hardware -->
  <div class="section">
    <div class="section-title">💻 Cấu hình phần cứng</div>
    <table>
      <thead><tr>
        <th>Thành phần</th><th>Thông tin chi tiết</th>
      </tr></thead>
      <tbody>
        <tr><td><strong>CPU</strong></td><td>{cpu_info}</td></tr>
        <tr><td><strong>RAM</strong></td><td>{ram_info}</td></tr>
        <tr style="background:#f9fafb"><td><strong>GPU</strong></td>
          <td>{'<br>'.join(esc(x) for x in cache.get('gpu',['N/A'])[:2])}</td></tr>
        <tr><td><strong>Mainboard</strong></td>
          <td>{esc((cache.get('mb',['N/A'])[:1] or ['N/A'])[0])}</td></tr>
        <tr style="background:#f9fafb"><td><strong>Mạng</strong></td>
          <td>{'<br>'.join(esc(x) for x in cache.get('net',['N/A'])[:3])}</td></tr>
        <tr><td><strong>Nhiệt độ</strong></td><td>{temp_info}</td></tr>
      </tbody>
    </table>
  </div>

  <!-- License -->
  <div class="section">
    <div class="section-title">🔑 Tình trạng bản quyền</div>
    <table>
      <thead><tr>
        <th>Sản phẩm</th>
        <th>Trạng thái</th>
        <th>Kênh cấp phép</th>
        <th>Key (5 ký tự cuối)</th>
      </tr></thead>
      <tbody>
        {license_rows()}
      </tbody>
    </table>
  </div>

  <!-- SMART -->
  <div class="section">
    <div class="section-title">💾 Tình trạng ổ cứng (S.M.A.R.T)</div>
    <table>
      <thead><tr>
        <th>Mẫu ổ cứng</th>
        <th>Tình trạng S.M.A.R.T</th>
        <th>Dung lượng</th>
      </tr></thead>
      <tbody>
        {smart_rows()}
      </tbody>
    </table>
    <p style="font-size:11px;color:#6b7280;margin-top:8px">
      ⚠ S.M.A.R.T chỉ là chỉ số cơ bản — khuyến nghị dùng CrystalDiskInfo
      để kiểm tra chi tiết hơn.
    </p>
  </div>

  <!-- Session events -->
  <div class="section">
    <div class="section-title">⚡ Thao tác đã thực hiện trong phiên</div>
    <table>
      <thead><tr>
        <th style="width:70px">Giờ</th>
        <th style="width:120px">Danh mục</th>
        <th>Thao tác</th>
        <th style="width:180px">Kết quả</th>
      </tr></thead>
      <tbody>
        {event_rows()}
      </tbody>
    </table>
  </div>

  <!-- Software list -->
  <div class="section">
    <div class="section-title">📦 Danh sách phần mềm đã cài ({n_apps} ứng dụng)</div>
    <div class="sw-wrap">
      <table>
        <thead><tr>
          <th style="width:36px">#</th>
          <th>Tên phần mềm</th>
          <th style="width:120px">Phiên bản</th>
          <th>Nhà phát triển</th>
        </tr></thead>
        <tbody>
          {software_rows()}
        </tbody>
      </table>
    </div>
  </div>

  <!-- Note -->
  {"<div class='section'><div class='section-title'>📝 Ghi chú</div>" +
   "<div class='note-box'>" + note + "</div></div>"
   if note else ""}

  <!-- Signature -->
  <div class="section">
    <div class="section-title">✍ Xác nhận bàn giao</div>
    <p style="font-size:12px;color:#6b7280;margin-bottom:16px">
      Khách hàng xác nhận đã nhận lại thiết bị và kiểm tra máy hoạt động
      bình thường sau khi kỹ thuật viên thực hiện các thao tác trên.
    </p>
    <div class="sign-grid">
      <div class="sign-box">
        <div class="title">Kỹ thuật viên</div>
        <div class="name">{tech} &nbsp;|&nbsp; SĐT: {phone_t}</div>
      </div>
      <div class="sign-box">
        <div class="title">Khách hàng</div>
        <div class="name">{customer}</div>
      </div>
    </div>
  </div>

  <!-- Footer -->
  <div class="footer">
    Tạo bởi <strong>KHANHNQ Tool {APP_VERSION}</strong>
    &nbsp;|&nbsp; {now_str}
    &nbsp;|&nbsp; SĐT kỹ thuật: <strong>{phone_t}</strong>
  </div>

</div>
</body>
</html>"""

    # ─────────────────── CONFIG ACTIONS ──────────────────────────

