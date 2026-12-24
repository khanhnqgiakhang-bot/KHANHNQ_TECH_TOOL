"""
khanh_tool.services.disk_health
Doc suc khoe o cung: trang thai Windows + bo dem SMART (hao mon, gio chay,
nhiet do, loi doc/ghi) + co du doan hong cua firmware.

Nguyen tac: khong doc duoc SMART thi tra ve "unknown", KHONG bao tot.
Bo dem SMART can quyen Admin; o USB/RAID/may ao thuong khong ho tro.
Khong import tkinter.
"""
from __future__ import annotations

import json

from khanh_tool.core.command_runner import runner

ICONS = {"ok": "✅", "warn": "⚠", "bad": "❌", "unknown": "❔"}

WEAR_WARN = 80      # % tuoi tho SSD da dung
TEMP_WARN = 70      # do C

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$wmi  = @(Get-CimInstance Win32_DiskDrive)
$pred = @{}
Get-CimInstance -Namespace root/wmi MSStorageDriver_FailurePredictStatus | ForEach-Object {
    $pred[($_.InstanceName -replace '_\d+$', '').ToUpper()] = [bool]$_.PredictFailure
}
function Get-Predict($id) {
    $w = $wmi | Where-Object { "$($_.Index)" -eq "$id" } | Select-Object -First 1
    if ($w) { $pred["$($w.PNPDeviceID)".ToUpper()] }
}
$phys = @(Get-PhysicalDisk | Sort-Object { [int]$_.DeviceId })
if ($phys.Count) {
    $rows = @($phys | ForEach-Object {
        $r = $_ | Get-StorageReliabilityCounter
        [pscustomobject]@{
            id = "$($_.DeviceId)"; model = "$($_.FriendlyName)"; size = [uint64]$_.Size
            media = "$($_.MediaType)"; bus = "$($_.BusType)"; health = "$($_.HealthStatus)"
            predict = Get-Predict $_.DeviceId
            wear = $r.Wear; hours = $r.PowerOnHours; temp = $r.Temperature
            read_bad = $r.ReadErrorsUncorrected; write_bad = $r.WriteErrorsUncorrected
        }
    })
} else {
    $rows = @($wmi | Sort-Object Index | ForEach-Object {
        [pscustomobject]@{
            id = "$($_.Index)"; model = "$($_.Model)"; size = [uint64]$_.Size
            media = ''; bus = "$($_.InterfaceType)"; health = "$($_.Status)"
            predict = Get-Predict $_.Index
        }
    })
}
ConvertTo-Json -InputObject @($rows) -Depth 3 -Compress
"""

_HEALTH_BAD = {"unhealthy", "pred fail", "error", "nonrecover"}
_HEALTH_WARN = {"warning", "degraded", "stressed"}


def _num(v) -> int | None:
    try:
        return None if v is None or isinstance(v, bool) else int(v)
    except (TypeError, ValueError):
        return None


def evaluate(disk: dict) -> dict:
    """Bo sung level / verdict / details vao thong so tho cua 1 o."""
    d = dict(disk)
    health = str(d.get("health") or "").strip()
    wear, hours, temp = (_num(d.get(k)) for k in ("wear", "hours", "temp"))
    errors = [_num(d.get(k)) for k in ("read_bad", "write_bad")]
    bad_total = sum(e or 0 for e in errors)

    details: list[str] = []
    if wear is not None and (wear > 0 or hours is not None):
        details.append(f"Hao mòn {wear}%")
    if hours is not None:
        details.append(f"Đã chạy {hours:,} giờ".replace(",", "."))
    if temp:
        details.append(f"{temp}°C")
    if any(e is not None for e in errors):
        details.append(f"Lỗi không sửa được: {bad_total}")

    # Mot so o chi tra wear=0/temp=0 va bo trong phan con lai: khong tinh la da doc duoc
    has_smart = bool(details) or isinstance(d.get("predict"), bool)

    warnings: list[str] = []
    if health.lower() in _HEALTH_WARN:
        warnings.append(f"Windows báo {health}")
    if bad_total:
        warnings.append(f"có {bad_total} lỗi đọc/ghi không sửa được")
    if wear is not None and wear >= WEAR_WARN:
        warnings.append(f"SSD đã dùng {wear}% tuổi thọ")
    if temp and temp >= TEMP_WARN:
        warnings.append(f"ổ quá nóng ({temp}°C)")

    if d.get("predict") is True or health.lower() in _HEALTH_BAD:
        level, verdict = "bad", "Ổ sắp hỏng hoặc đã hỏng — sao lưu dữ liệu ngay"
    elif warnings:
        text = "; ".join(warnings)
        level, verdict = "warn", f"{text[0].upper()}{text[1:]} — nên sao lưu dữ liệu"
    elif has_smart:
        level, verdict = "ok", "Tốt"
    else:
        level = "unknown"
        verdict = "Chưa đọc được S.M.A.R.T" + (f" (Windows báo {health})" if health else "")

    gb = (_num(d.get("size")) or 0) / 1e9
    d.update(level=level, verdict=verdict, details=details, icon=ICONS[level],
             model=str(d.get("model") or "Không rõ").strip(),
             size_text=f"{gb / 1000:.1f} TB" if gb >= 1000 else f"{gb:.0f} GB")
    return d


def parse(text: str) -> list[dict]:
    start = (text or "").find("[")
    if start < 0:
        return []
    try:
        data = json.loads(text[start:])
    except ValueError:
        return []
    return [evaluate(x) for x in data if isinstance(x, dict)]


def collect(timeout: int = 60) -> list[dict]:
    """Chay tren worker thread. Rong = khong doc duoc o nao."""
    return parse(runner.ps(_PS, timeout=timeout).stdout)


def report_lines(disks: list[dict]) -> list[str]:
    """Cac dong ghi log cho nguoi dung."""
    if not disks:
        return ["❌ Không đọc được thông tin ổ cứng — chưa thể kết luận tình trạng."]
    out: list[str] = []
    for d in disks:
        kind = " ".join(x for x in (d.get("media"), d.get("bus")) if x and x != "Unspecified")
        out.append(f"{d['icon']} Ổ {d.get('id', '?')}: {d['model']}  {d['size_text']}  {kind}".rstrip())
        out.append(f"    {d['verdict']}")
        if d["details"]:
            out.append("    " + " · ".join(d["details"]))
    if any(d["level"] == "unknown" for d in disks):
        out.append("💡 Cần chạy bằng quyền Admin; ổ USB, RAID hoặc máy ảo có thể không hỗ trợ "
                   "S.M.A.R.T. Kiểm tra thêm bằng CrystalDiskInfo.")
    return out
