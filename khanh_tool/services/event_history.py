"""
khanh_tool.services.event_history
Lich su loi tu nhat ky Windows trong N ngay: man hinh xanh, tat may dot ngot,
loi phan cung (WHEA), loi o dia, ung dung hay loi/treo. Chi doc.
Khong import tkinter.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from khanh_tool.core.command_runner import runner

# Ma loi -> (ten, huong xu ly)
BUGCHECKS = {
    "0x0000001A": ("MEMORY_MANAGEMENT",         "Kiểm tra RAM: [🔋 mdsched]"),
    "0x0000000A": ("IRQL_NOT_LESS_OR_EQUAL",    "Driver lỗi: [📋 Driver bên thứ 3]"),
    "0x0000003B": ("SYSTEM_SERVICE_EXCEPTION",  "Driver/phần mềm: [⚠ Driver chưa ký số]"),
    "0x00000050": ("PAGE_FAULT_IN_NONPAGED_AREA", "RAM hoặc driver: chạy mdsched + kiểm tra driver"),
    "0x0000007E": ("SYSTEM_THREAD_EXCEPTION",   "Driver: cập nhật hoặc gỡ driver nghi vấn"),
    "0x000000EF": ("CRITICAL_PROCESS_DIED",     "File hệ thống: [🔺 Tam Giác Vàng]"),
    "0x0000007F": ("UNEXPECTED_KERNEL_MODE_TRAP", "RAM/CPU: kiểm tra RAM + nhiệt độ"),
    "0x000000D1": ("DRIVER_IRQL_NOT_LESS_OR_EQUAL", "Driver: [📋 Driver bên thứ 3]"),
    "0x000000C5": ("DRIVER_CORRUPTED_EXPOOL",   "Driver lỗi: [🔍 Driver Integrity Check]"),
    "0x0000009F": ("DRIVER_POWER_STATE_FAILURE", "Driver nguồn: cập nhật driver"),
    "0x00000133": ("DPC_WATCHDOG_VIOLATION",    "Driver hoặc SSD firmware: cập nhật driver"),
    "0x0000001E": ("KMODE_EXCEPTION_NOT_HANDLED", "Driver hoặc phần mềm lỗi"),
    "0xC000021A": ("STATUS_SYSTEM_PROCESS_TERMINATED", "File hệ thống: [🔺 Tam Giác Vàng]"),
    "0xC0000034": ("STATUS_OBJECT_NAME_NOT_FOUND", "File boot bị thiếu: sửa bootloader"),
}

_DISK_EVENTS = {
    7: "Khối hỏng (bad block)", 11: "Lỗi bộ điều khiển ổ", 51: "Lỗi khi ghi bộ nhớ ảo ra ổ",
    55: "Hỏng cấu trúc hệ thống tập tin", 129: "Ổ không phản hồi, phải reset", 153: "Phải đọc/ghi lại nhiều lần",
}
_DISK_SEVERE = {7, 55}

_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$since = (Get-Date).AddDays(-__DAYS__)
$errors = @{}
$fmt = 'yyyy-MM-dd HH:mm'
function Read-Events($section, $log, $providers, $ids, $levels) {
    foreach ($p in $providers) {
        $f = @{ LogName = $log; ProviderName = $p; StartTime = $since }
        if ($ids)    { $f.Id = $ids }
        if ($levels) { $f.Level = $levels }
        try { Get-WinEvent -FilterHashtable $f -MaxEvents 1000 }
        catch {
            if ($_.FullyQualifiedErrorId -notmatch '^NoMatching(Events|Providers)Found') {
                $script:errors[$section] = $_.Exception.Message
            }
        }
    }
}
function Get-Prop($e) { if ($e.Properties.Count) { "$($e.Properties[0].Value)" } else { '' } }

$bsod = @(Read-Events 'bsod' 'System' @('Microsoft-Windows-WER-SystemErrorReporting', 'BugCheck') 1001 |
    ForEach-Object { @{ time = $_.TimeCreated.ToString($fmt); code = Get-Prop $_ } })
$power = @(Read-Events 'power' 'System' @('Microsoft-Windows-Kernel-Power') 41 |
    ForEach-Object { @{ time = $_.TimeCreated.ToString($fmt); code = Get-Prop $_ } })
$whea = @(Read-Events 'whea' 'System' @('Microsoft-Windows-WHEA-Logger') $null @(1, 2, 3) |
    Group-Object Level | ForEach-Object {
        @{ level = [int]$_.Name; count = $_.Count; last = $_.Group[0].TimeCreated.ToString($fmt) } })
$disk = @(Read-Events 'disk' 'System' @('disk', 'Ntfs', 'Microsoft-Windows-Ntfs', 'storahci', 'stornvme') @(7, 11, 51, 55, 129, 153) @(1, 2, 3) |
    ForEach-Object { [pscustomobject]@{ id = $_.Id; dev = Get-Prop $_; time = $_.TimeCreated } } |
    Group-Object id, dev | ForEach-Object {
        @{ id = [int]$_.Group[0].id; dev = $_.Group[0].dev; count = $_.Count
           last = $_.Group[0].time.ToString($fmt) } })
$internal = $null
try {
    $nums = @(Get-CimInstance Win32_DiskDrive | Where-Object {
        $_.InterfaceType -ne 'USB' -and $_.PNPDeviceID -notlike 'USB*' -and $_.MediaType -notlike 'Removable*'
    } | ForEach-Object { [int]$_.Index })
    $letters = @(Get-Partition | Where-Object { $nums -contains $_.DiskNumber -and $_.DriveLetter } |
        ForEach-Object { "$($_.DriveLetter):" })
    if ($nums.Count -and $letters.Count) { $internal = @{ disks = $nums; letters = $letters } }
} catch { }
$apps = @(Read-Events 'apps' 'Application' @('Application Error', 'Application Hang') @(1000, 1002) |
    ForEach-Object { [pscustomobject]@{ name = Get-Prop $_; hang = ($_.Id -eq 1002); time = $_.TimeCreated } } |
    Group-Object name | Sort-Object Count -Descending | ForEach-Object {
        @{ name = $_.Name; count = $_.Count; hang = @($_.Group | Where-Object hang).Count
           last = ($_.Group | Sort-Object time -Descending)[0].time.ToString($fmt) } })
$oldest = @{}
foreach ($l in 'System', 'Application') {
    try { $oldest[$l] = (Get-WinEvent -LogName $l -Oldest -MaxEvents 1).TimeCreated.ToString($fmt) } catch { }
}
@{ bsod = $bsod; power = $power; whea = $whea; disk = $disk; apps = $apps
   internal = $internal; oldest = $oldest; errors = $errors } | ConvertTo-Json -Depth 4 -Compress
"""

SECTIONS = {"bsod": "Màn hình xanh", "power": "Tắt máy đột ngột", "whea": "Lỗi phần cứng (WHEA)",
            "disk_events": "Lỗi đọc/ghi ổ đĩa", "apps": "Ứng dụng lỗi/treo"}


def _time(s) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def normalize_code(raw) -> str:
    """'0x0000009f (0x..)' hoac '159' -> '0x0000009F'; khong co ma -> ''."""
    text = str(raw or "")
    m = re.search(r"0x([0-9a-fA-F]+)", text)
    if m:
        value = int(m.group(1), 16)
    elif text.strip().isdigit():
        value = int(text)
    else:
        return ""
    return f"0x{value:08X}" if value else ""


def is_external(dev, internal: dict | None) -> bool:
    """True khi biet chac loi thuoc USB/o roi; khong ro thi coi la o trong may."""
    if not internal:
        return False
    text = str(dev or "")
    m = re.search(r"\\Harddisk(\d+)\\", text, re.I)
    if m:
        return int(m.group(1)) not in internal["disks"]
    m = re.match(r"([A-Za-z]:)", text)
    return bool(m) and m.group(1).upper() not in internal["letters"]


def normalize(data: dict, days: int) -> dict:
    d = {k: [x for x in (data.get(k) or []) if isinstance(x, dict)]
         for k in ("bsod", "power", "whea", "disk", "apps")}
    for x in d["bsod"] + d["power"]:
        x["code"] = normalize_code(x.get("code"))
    # Kernel-Power 41 co ma loi = man hinh xanh; chi them neu su kien 1001 chua ghi lan do
    plain = []
    for p in d["power"]:
        if not p["code"]:
            plain.append(p)
            continue
        t = _time(p["time"])
        same = any(t and (u := _time(b["time"])) and abs(t - u) <= timedelta(minutes=10)
                   for b in d["bsod"])
        if not same:
            d["bsod"].append(p)
    d["power"] = plain
    for k in ("bsod", "power"):
        d[k].sort(key=lambda x: x["time"], reverse=True)
    for e in d["disk"]:
        e["external"] = is_external(e.get("dev"), data.get("internal"))
    d["errors"] = data.get("errors") or {}
    d["oldest"] = data.get("oldest") or {}
    d["days"] = days
    return d


def collect(days: int = 30, timeout: int = 90) -> dict | None:
    """Chay tren worker thread. None = khong doc duoc nhat ky."""
    data = runner.ps_json(_PS.replace("__DAYS__", str(int(days))), timeout=timeout)
    return normalize(data, days) if data else None


def _check(key, level, value, note=""):
    return {"key": key, "title": SECTIONS[key], "level": level, "value": value, "note": note}


def checks(d: dict | None) -> list[dict]:
    if d is None:
        return [_check(k, "unknown", "Không đọc được nhật ký Windows") for k in SECTIONS]
    out = []

    def add(key, source, level, value, note=""):
        # Doc loi mot phan: van bao loi da thay, nhung khong ket luan "khong co loi"
        if source in d["errors"] and level == "ok":
            level, value, note = "unknown", "Không đọc được nhật ký Windows", d["errors"][source]
        out.append(_check(key, level, value, note))

    n = len(d["bsod"])
    codes = list(dict.fromkeys(b["code"] for b in d["bsod"] if b["code"]))[:3]
    names = ", ".join(f"{c} {BUGCHECKS[c][0]}" if c in BUGCHECKS else c for c in codes)
    add("bsod", "bsod", "ok" if not n else "warn" if n < 3 else "bad",
        f"{n} lần" if n else "Không có", names)

    n = len(d["power"])
    add("power", "power", "ok" if not n else "warn" if n < 5 else "bad",
        f"{n} lần" if n else "Không có",
        "Kiểm tra nguồn, pin, nhiệt độ; cũng có thể do mất điện hoặc giữ nút nguồn" if n else "")

    severe = sum(w["count"] for w in d["whea"] if w["level"] <= 2)
    fixed = sum(w["count"] for w in d["whea"] if w["level"] == 3)
    if severe:
        add("whea", "whea", "bad", f"{severe} lỗi nghiêm trọng", "Kiểm tra CPU, RAM, nguồn, nhiệt độ")
    else:
        add("whea", "whea", "warn" if fixed else "ok",
            f"{fixed} lỗi đã tự sửa" if fixed else "Không có", "Theo dõi thêm" if fixed else "")

    inside = [e for e in d["disk"] if not e["external"]]
    n = sum(e["count"] for e in inside)
    ext = sum(e["count"] for e in d["disk"]) - n
    notes = ["Nên sao lưu dữ liệu và kiểm tra ổ, cáp"] if n else []
    if ext:
        notes.append(f"Thêm {ext} lỗi của USB/ổ rời từng cắm (không tính vào máy)")
    bad = any(e["id"] in _DISK_SEVERE for e in inside)
    add("disk_events", "disk", "bad" if bad else "warn" if n else "ok",
        f"{n} lần" if n else "Không có", ". ".join(notes))

    n = sum(a["count"] for a in d["apps"])
    top = ", ".join(f"{a['name']} ({a['count']})" for a in d["apps"][:3])
    add("apps", "apps", "warn" if n >= 10 else "ok", f"{n} lần" if n else "Không có", top)
    return out


def coverage_note(d: dict) -> str:
    """Canh bao khi nhat ky ngan hon khoang thoi gian duoc hoi."""
    since = datetime.now() - timedelta(days=d["days"])
    short = [f"{log} từ {t}" for log, t in d["oldest"].items()
             if (o := _time(t)) and o > since + timedelta(days=1)]
    return ("Nhật ký không đủ " + f"{d['days']} ngày ({'; '.join(short)}) — "
            "đã bị xoá, bị ghi đè hoặc Windows mới cài.") if short else ""


def report_lines(d: dict | None) -> list[str]:
    from khanh_tool.services.disk_health import ICONS
    summary = {c["key"]: c for c in checks(d)}

    def head(key):
        c = summary[key]
        return f"{ICONS[c['level']]} {c['title']}: {c['value']}"

    if d is None:
        return [head(k) for k in SECTIONS]
    out = [head("bsod")]
    for b in d["bsod"][:10]:
        name, action = BUGCHECKS.get(b["code"], ("", ""))
        out.append(f"    {b['time']}  {b['code'] or '(không có mã)'}  {name}".rstrip())
        if action:
            out.append(f"        → {action}")
    out.append(head("power"))
    out += [f"    {p['time']}" for p in d["power"][:10]]
    if d["power"]:
        out.append(f"    → {summary['power']['note']}")
    out.append(head("whea"))
    for w in d["whea"]:
        kind = "Nghiêm trọng" if w["level"] <= 2 else "Đã tự sửa"
        out.append(f"    {kind}: {w['count']} lần, gần nhất {w['last']}")
    out.append(head("disk_events"))
    groups: dict[tuple, list] = {}
    for e in d["disk"]:
        groups.setdefault((e["external"], e["id"]), []).append(e)
    for (external, eid), items in sorted(groups.items()):
        where = "USB/ổ rời" if external else "Ổ trong máy"
        out.append(f"    {where} · {_DISK_EVENTS.get(eid, 'Lỗi khác')} (ID {eid}): "
                   f"{sum(e['count'] for e in items)} lần, gần nhất {max(e['last'] for e in items)}")
    if d["disk"]:
        out.append(f"    → {summary['disk_events']['note']}")
    out.append(head("apps"))
    for a in d["apps"][:8]:
        out.append(f"    {a['name']}: {a['count'] - a['hang']} lần lỗi, {a['hang']} lần treo, "
                   f"gần nhất {a['last']}")
    out += [f"⚠ Không đọc được mục {k}: {v}" for k, v in d["errors"].items()]
    note = coverage_note(d)
    if note:
        out.append(f"💡 {note}")
    return out
