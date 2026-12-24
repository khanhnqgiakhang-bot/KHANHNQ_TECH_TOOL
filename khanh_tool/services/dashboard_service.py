"""
khanh_tool.services.dashboard_service
Số liệu cho tab Tổng quan (Dashboard).

- Số liệu "sống" (CPU %, RAM, dung lượng ổ) đọc qua ctypes/shutil: rất nhanh,
  không tạo process, gọi được mỗi 1-2 giây trên main thread.
- Thông tin tĩnh (máy, OS, GPU, mạng, ổ vật lý) lấy bằng MỘT lệnh PowerShell
  trả JSON — chạy trên worker thread.
Không import tkinter.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import string
from ctypes import wintypes
from urllib.parse import quote_plus

from khanh_tool.core.command_runner import runner


# ── Live: CPU ─────────────────────────────────────────────────────
class _FileTime(ctypes.Structure):
    _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    @property
    def value(self) -> int:
        return (self.hi << 32) | self.lo


def _system_times() -> tuple[int, int, int] | None:
    idle, kernel, user = _FileTime(), _FileTime(), _FileTime()
    try:
        ok = ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    except (AttributeError, OSError):
        return None
    return (idle.value, kernel.value, user.value) if ok else None


class CpuMeter:
    """CPU % giữa 2 lần gọi sample() (kernel time đã bao gồm idle)."""

    def __init__(self) -> None:
        self._last = _system_times()

    def sample(self) -> float | None:
        cur = _system_times()
        if cur is None or self._last is None:
            self._last = cur
            return None
        return self.update(cur)

    def update(self, cur: tuple[int, int, int]) -> float | None:
        prev, self._last = self._last, cur
        if prev is None:
            return None
        d_idle = cur[0] - prev[0]
        d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])
        if d_total <= 0:
            return None
        return max(0.0, min(100.0, (d_total - d_idle) * 100.0 / d_total))


# ── Live: RAM ─────────────────────────────────────────────────────
class _MemStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def memory_usage() -> tuple[int, int] | None:
    """(used_bytes, total_bytes) RAM vật lý."""
    st = _MemStatus()
    st.dwLength = ctypes.sizeof(_MemStatus)
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return None
    except (AttributeError, OSError):
        return None
    return st.ullTotalPhys - st.ullAvailPhys, st.ullTotalPhys


# ── Live: ổ đĩa logic ─────────────────────────────────────────────
_DRIVE_FIXED = 3


def fixed_volumes() -> list[tuple[str, int, int]]:
    """[(\"C:\\\\\", used, total)] cho các ổ cứng cố định (bỏ USB/CD/mạng)."""
    out: list[tuple[str, int, int]] = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        get_type = ctypes.windll.kernel32.GetDriveTypeW
    except (AttributeError, OSError):
        return out
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        if get_type(root) != _DRIVE_FIXED:
            continue
        try:
            du = shutil.disk_usage(root)
        except OSError:
            continue
        out.append((root, du.used, du.total))
    return out


# ── Static: 1 lệnh PowerShell → JSON ─────────────────────────────
# AdapterRAM la so 32-bit nen card tren 4 GB bi bao sai; driver ghi so dung vao registry.
PS_VRAM_FN = r"""
function Get-Vram($gpu) {
    $k = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*'
    $m = Get-ItemProperty $k -EA SilentlyContinue | Where-Object { $_.DriverDesc -eq $gpu.Name } |
        ForEach-Object { $_.'HardwareInformation.qwMemorySize' } |
        Where-Object { $_ -is [long] -or $_ -is [uint64] } | Sort-Object -Descending | Select-Object -First 1
    if ($m) { [uint64]$m } else { [uint64]$gpu.AdapterRAM }
}
"""

_PS_STATIC = PS_VRAM_FN + r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$cs  = Get-CimInstance Win32_ComputerSystem
$os  = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$bb  = Get-CimInstance Win32_BaseBoard
$bio = Get-CimInstance Win32_BIOS
$mem = @(Get-CimInstance Win32_PhysicalMemory)
$arr = @(Get-CimInstance Win32_PhysicalMemoryArray)
$cv  = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object {
    [pscustomobject]@{ name = $_.Name; vram = Get-Vram $_; driver = $_.DriverVersion }
})
$net = @(Get-NetIPConfiguration | Where-Object { $_.NetAdapter.Status -eq 'Up' -and $_.IPv4Address } | ForEach-Object {
    [pscustomobject]@{
        alias = $_.InterfaceAlias; desc = $_.InterfaceDescription
        ipv4 = ($_.IPv4Address | Select-Object -First 1).IPAddress
        gateway = ($_.IPv4DefaultGateway | Select-Object -First 1).NextHop
        dns = @($_.DNSServer | Where-Object AddressFamily -eq 2 | ForEach-Object ServerAddresses)
        speed = $_.NetAdapter.LinkSpeed
    }
})
$disks = @(Get-PhysicalDisk | Sort-Object DeviceId | ForEach-Object {
    [pscustomobject]@{ id = $_.DeviceId; model = $_.FriendlyName; size = [uint64]$_.Size
                       media = [string]$_.MediaType; bus = [string]$_.BusType; health = [string]$_.HealthStatus }
})
[pscustomobject]@{
    host = $env:COMPUTERNAME; user = $env:USERNAME
    vendor = $cs.Manufacturer; model = $cs.Model
    board = ("{0} {1}" -f $bb.Manufacturer, $bb.Product).Trim()
    serial = $bio.SerialNumber; bios = $bio.SMBIOSBIOSVersion
    cpu = ($cpu.Name -replace '\s+', ' ').Trim(); cores = $cpu.NumberOfCores; threads = $cpu.NumberOfLogicalProcessors
    os = $os.Caption; display_version = $cv.DisplayVersion; build = ("{0}.{1}" -f $cv.CurrentBuild, $cv.UBR)
    arch = $os.OSArchitecture; install_date = $os.InstallDate.ToString('dd/MM/yyyy')
    boot_time = $os.LastBootUpTime.ToString('dd/MM/yyyy HH:mm')
    ram_modules = @($mem | ForEach-Object { [pscustomobject]@{ size = [uint64]$_.Capacity; speed = $_.Speed; type = [int]$_.SMBIOSMemoryType } })
    ram_slots = ($arr | Measure-Object MemoryDevices -Sum).Sum
    gpus = $gpu; net = $net; disks = $disks
} | ConvertTo-Json -Depth 4 -Compress
"""

_MEM_TYPES = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 34: "DDR5", 35: "LPDDR5"}


def collect_static(timeout: int = 45) -> dict:
    """Chạy trên worker thread. Trả về dict (rỗng nếu lỗi)."""
    r = runner.ps(_PS_STATIC, timeout=timeout)
    text = (r.stdout or r.output or "").strip()
    start = text.find("{")
    if start < 0:
        return {}
    try:
        data = json.loads(text[start:])
    except ValueError:
        return {}
    return normalize(data)


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def normalize(data: dict) -> dict:
    """Chuẩn hoá JSON PowerShell (object đơn ↔ mảng, kiểu RAM…)."""
    d = dict(data or {})
    for k in ("gpus", "net", "disks", "ram_modules"):
        d[k] = _as_list(d.get(k))
    for n in d["net"]:
        n["dns"] = _as_list(n.get("dns"))
    mods = d["ram_modules"]
    types = {_MEM_TYPES.get(int(m.get("type") or 0), "") for m in mods} - {""}
    speeds = [int(m.get("speed") or 0) for m in mods if m.get("speed")]
    d["ram_type"] = "/".join(sorted(types))
    d["ram_speed"] = max(speeds) if speeds else 0
    d["ram_used_slots"] = len(mods)
    for k, v in list(d.items()):
        if isinstance(v, str):
            d[k] = v.strip()
    return d


# ── Tìm driver theo hãng ──────────────────────────────────────────
_BAD_SERIALS = {"", "to be filled by o.e.m.", "default string", "system serial number",
                "none", "0", "n/a", "not applicable", "123456789"}


def driver_url(vendor: str, model: str, serial: str) -> str:
    """URL trang driver của hãng (theo serial nếu có), fallback tìm kiếm Google."""
    v = (vendor or "").lower()
    s = (serial or "").strip()
    good_serial = s.lower() not in _BAD_SERIALS and len(s) >= 5
    if "dell" in v and good_serial:
        return f"https://www.dell.com/support/home/vi-vn/product-support/servicetag/{quote_plus(s)}/drivers"
    if ("hp" in v.split() or "hewlett" in v) and good_serial:
        return f"https://support.hp.com/vn-en/drivers/selfservice/swdetails?serialnumber={quote_plus(s)}"
    if "lenovo" in v and good_serial:
        return f"https://pcsupport.lenovo.com/search?query={quote_plus(s)}"
    if ("asus" in v) and model:
        return f"https://www.asus.com/supportonly/{quote_plus(model)}/helpdesk_download/"
    q = f"{vendor} {model} driver download".strip()
    return f"https://www.google.com/search?q={quote_plus(q)}"


def fmt_bytes(n: float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"
