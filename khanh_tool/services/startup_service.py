"""
khanh_tool.services.startup_service
Bat/tat chuong trinh khoi dong cung Windows: khoa Run (64/32-bit), thu muc
Startup va tac vu Task Scheduler chay luc dang nhap/khoi dong.

Trang thai Run/Startup ghi vao StartupApproved giong Task Manager: lenh va loi
tat duoc giu nguyen, nen tat bao nhieu muc cung bat lai duoc.

Ban cu chuyen lenh sang khoa RunDisabled; cac muc con nam o do van duoc
liet ke va bat lai duoc (legacy=True).
Khong import tkinter.
"""
from __future__ import annotations

import os
import re
import shutil
import struct
import time
import winreg
from dataclasses import dataclass
from pathlib import Path

from khanh_tool.core.command_runner import runner

_CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
RUN_KEY = _CV + r"\Run"
LEGACY_KEY = _CV + r"\RunDisabled"
RUN32_KEY = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = _CV + r"\Explorer\StartupApproved\Run"
APPROVED32_KEY = _CV + r"\Explorer\StartupApproved\Run32"
APPROVED_FOLDER_KEY = _CV + r"\Explorer\StartupApproved\StartupFolder"

_HIVES = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
_VIEW = winreg.KEY_WOW64_64KEY


@dataclass
class StartupEntry:
    hive: str            # "HKCU" | "HKLM"
    name: str
    command: str
    enabled: bool
    legacy: bool = False  # lenh con nam trong RunDisabled cua ban cu
    kind: str = "run"     # "run" | "run32" | "folder" | "task"
    path: str = ""        # file chay that, "" = khong xac dinh duoc
    publisher: str = ""   # do inspect() dien
    trusted: bool | None = None  # True = chu ky hop le, None = chua ro

    @property
    def source(self) -> str:
        if self.kind == "task":
            return "Tác vụ hẹn giờ"
        who = "người dùng" if self.hive == "HKCU" else "toàn máy"
        name = {"run32": "Registry 32-bit", "folder": "Thư mục Startup"}.get(self.kind, "Registry")
        return f"{name} ({who})"


def _values(hive: str, key: str) -> dict[str, tuple[object, int]]:
    """{ten: (gia tri, kieu)}; khoa khong ton tai -> rong."""
    out: dict[str, tuple[object, int]] = {}
    try:
        with winreg.OpenKey(_HIVES[hive], key, 0, winreg.KEY_READ | _VIEW) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, value, kind = winreg.EnumValue(k, i)
                out[name] = (value, kind)
    except FileNotFoundError:
        pass
    return out


def _set_value(hive: str, key: str, name: str, value, kind: int) -> None:
    # CreateKeyEx mo khoa neu da co, KHONG xoa gia tri ben trong
    # (khac voi New-Item -Force cua PowerShell).
    with winreg.CreateKeyEx(_HIVES[hive], key, 0, winreg.KEY_SET_VALUE | _VIEW) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def _delete_value(hive: str, key: str, name: str) -> None:
    try:
        with winreg.OpenKey(_HIVES[hive], key, 0, winreg.KEY_SET_VALUE | _VIEW) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def is_approved(data) -> bool:
    """Byte dau chan = bat, le = tat; khong co gia tri = bat."""
    return not isinstance(data, bytes) or not data or data[0] % 2 == 0


def _approved_data(enabled: bool) -> bytes:
    if enabled:
        return b"\x02" + b"\x00" * 11
    filetime = int((time.time() + 11644473600) * 10_000_000)
    return struct.pack("<IQ", 3, filetime)


def _approved_key(kind: str) -> str:
    return {"run32": APPROVED32_KEY, "folder": APPROVED_FOLDER_KEY}.get(kind, APPROVED_KEY)


def _startup_folder(hive: str) -> Path | None:
    name = "Startup" if hive == "HKCU" else "Common Startup"
    got = _values(hive, _CV + r"\Explorer\Shell Folders").get(name)
    return Path(str(got[0])) if got and got[0] else None


def list_entries() -> list[StartupEntry]:
    """Khoa Run va thu muc Startup (nhanh). Tac vu hen gio: list_tasks()."""
    items: list[StartupEntry] = []
    for hive in _HIVES:
        # Ten gia tri registry khong phan biet hoa/thuong
        def approved(kind: str) -> dict:
            return {n.lower(): v for n, (v, _) in _values(hive, _approved_key(kind)).items()}

        run = _values(hive, RUN_KEY)
        sources = [("run", run)]
        if hive == "HKLM":      # HKCU dung chung mot khoa cho 32/64-bit
            sources.append(("run32", _values(hive, RUN32_KEY)))
        for kind, values in sources:
            state = approved(kind)
            for name, (value, _) in values.items():
                if name:
                    items.append(StartupEntry(hive, name, str(value),
                                              is_approved(state.get(name.lower())), kind=kind))
        active = {n.lower() for n in run}
        for name, (value, _) in _values(hive, LEGACY_KEY).items():
            if name and name.lower() not in active:
                items.append(StartupEntry(hive, name, str(value), False, legacy=True))
        folder = _startup_folder(hive)
        if folder and folder.is_dir():
            state = approved("folder")
            for f in sorted(folder.iterdir()):
                if f.is_file() and f.name.lower() != "desktop.ini":
                    items.append(StartupEntry(hive, f.name, str(f),
                                              is_approved(state.get(f.name.lower())), kind="folder"))
    return items


_PS_TASKS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$tasks = @(Get-ScheduledTask | Where-Object {
    $_.TaskPath -notlike '\Microsoft\*' -and
    @($_.Triggers | Where-Object { $_ -and $_.CimClass.CimClassName -in 'MSFT_TaskLogonTrigger', 'MSFT_TaskBootTrigger' }).Count
} | ForEach-Object {
    $a = @($_.Actions)[0]
    @{ path = $_.TaskPath; name = $_.TaskName; on = [bool]$_.Settings.Enabled
       exe = "$($a.Execute)"; args = "$($a.Arguments)" }
})
@{ tasks = $tasks } | ConvertTo-Json -Depth 3 -Compress
"""


def list_tasks() -> list[StartupEntry] | None:
    """Tac vu khong thuoc Windows, chay luc dang nhap/khoi dong. None = khong doc duoc."""
    d = runner.ps_json(_PS_TASKS, timeout=60)
    if d is None:
        return None
    out = []
    for t in d.get("tasks") or []:
        exe = t["exe"].strip('"')
        out.append(StartupEntry("", t["path"] + t["name"], f'"{exe}" {t["args"]}'.strip() if exe else "",
                                t["on"], kind="task"))
    return out


# ── Nha phat hanh / chu ky so ─────────────────────────────────────
# Cac chuong trinh cua Windows chi dung de chay thu khac: chu ky cua chung
# khong noi len dieu gi ve file that su duoc chay.
_HOSTS = {"rundll32.exe", "regsvr32.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe",
          "cscript.exe", "mshta.exe", "msiexec.exe", "conhost.exe", "schtasks.exe"}


def exe_path(command: str) -> str:
    """Duong dan file chay trong mot lenh khoi dong; "" neu khong tach duoc."""
    text = os.path.expandvars(command.strip())
    if not text:
        return ""
    if text[0] == '"':
        found = text[1:].split('"', 1)[0]
    else:
        # Duong dan co khoang trang nhung thieu ngoac kep: ghep dan den khi thay file
        words = text.split(" ")
        found = ""
        for i in range(1, len(words) + 1):
            part = " ".join(words[:i])
            hit = next((p for p in (part, part + ".exe") if os.path.isfile(p)), None)
            if hit:
                found = hit
                break
        if not found:
            m = re.match(r"(.+?\.(?:exe|com|bat|cmd|vbs|js|ps1|lnk))(?=\s|$)", text, re.I)
            found = m.group(1) if m else words[0]
    if found and not os.path.dirname(found):
        found = shutil.which(found) or found
    return found


def _ps_list(paths: list[str]) -> str:
    return ",".join("'" + p.replace("'", "''") + "'" for p in paths)


_PS_LINKS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sh = New-Object -ComObject WScript.Shell
$r = @{}
foreach ($p in @(__PATHS__)) { try { $r[$p] = "$($sh.CreateShortcut($p).TargetPath)" } catch { } }
$r | ConvertTo-Json -Compress
"""

_PS_SIGN = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$r = @{}
foreach ($p in @(__PATHS__)) {
    try {
        if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { $r[$p] = @{ status = 'Missing' }; continue }
        $s = Get-AuthenticodeSignature -LiteralPath $p
        $c = $s.SignerCertificate
        $r[$p] = @{ status = "$($s.Status)"; signer = $(if ($c) { $c.GetNameInfo('SimpleName', $false) } else { '' })
                    company = "$((Get-Item -LiteralPath $p).VersionInfo.CompanyName)".Trim() }
    } catch { }
}
$r | ConvertTo-Json -Depth 3 -Compress
"""


def publisher_of(path: str, info: dict | None) -> tuple[str, bool | None]:
    """(chu hien thi, chu ky hop le?) — None = chua ro."""
    if not path or not info:
        return "Chưa rõ", None
    status, company = info.get("status"), info.get("company") or ""
    if status == "Missing":
        return "⚠ Không thấy file", False
    if status == "Valid":
        name = os.path.basename(path).lower()
        if name in _HOSTS:
            return f"Chạy qua {name}, cần xem lệnh", None
        signer = info.get("signer") or ""
        if company and signer.startswith("Microsoft Windows Hardware Compatibility"):
            return f"{company} (driver được Microsoft chứng nhận)", True
        return signer or company or "Đã ký số", True
    if status == "NotSigned":
        return "⚠ Chưa ký số" + (f" (tự ghi: {company})" if company else ""), False
    if status == "UnknownError":
        return "Chưa rõ", None
    return "⚠ Chữ ký không hợp lệ", False


def inspect(items: list[StartupEntry]) -> None:
    """Dien path, publisher, trusted cho tung muc."""
    links = [i.command for i in items if i.kind == "folder" and i.command.lower().endswith(".lnk")]
    targets = (runner.ps_json(_PS_LINKS.replace("__PATHS__", _ps_list(links)), timeout=30) or {}) if links else {}
    for i in items:
        i.path = (targets.get(i.command) or i.command) if i.kind == "folder" else exe_path(i.command)
    paths = sorted({i.path for i in items if i.path})
    signs: dict = {}
    for n in range(0, len(paths), 40):      # chia nho de khong vuot do dai dong lenh
        signs.update(runner.ps_json(_PS_SIGN.replace("__PATHS__", _ps_list(paths[n:n + 40])), timeout=90) or {})
    for i in items:
        i.publisher, i.trusted = publisher_of(i.path, signs.get(i.path))


def list_all() -> tuple[list[StartupEntry], bool]:
    """(moi muc kem nha phat hanh, da doc duoc tac vu hen gio?). Chay tren worker thread."""
    items = list_entries()
    tasks = list_tasks()
    items += tasks or []
    inspect(items)
    return items, tasks is not None


# ── Thoi gian khoi dong may ───────────────────────────────────────
_PS_BOOT = r"""
$ErrorActionPreference = 'Stop'
$r = @{ found = $false }
try {
    $e = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Diagnostics-Performance/Operational'; Id = 100 } -MaxEvents 1
    $x = @{}; ([xml]$e.ToXml()).Event.EventData.Data | ForEach-Object { $x[$_.Name] = $_.'#text' }
    $r = @{ found = $true; time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm')
            total = [int]$x.BootTime; main = [int]$x.MainPathBootTime }
} catch { if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw } }
$r | ConvertTo-Json -Compress
"""


def boot_time() -> dict | None:
    """Lan khoi dong gan nhat Windows ghi lai (mili giay). None = khong doc duoc."""
    return runner.ps_json(_PS_BOOT, timeout=30)


def boot_check(d: dict | None) -> dict:
    out = {"key": "boot", "title": "Thời gian khởi động", "level": "unknown",
           "value": "Không đọc được", "note": ""}
    if d is None:
        return out
    if not d.get("found"):
        return {**out, "level": "info", "value": "Windows chưa ghi lại lần nào"}
    total, main = round(d["total"] / 1000), round(d["main"] / 1000)
    return {**out, "level": "info", "value": f"{total} giây",
            "note": f"Vào màn hình nền sau {main} giây, còn lại là chờ app chạy nền tải xong. "
                    f"Đo lúc {d['time']}"}


def _set_task_enabled(full_name: str, enabled: bool) -> None:
    folder, name = full_name.rsplit("\\", 1)
    verb = "Enable" if enabled else "Disable"
    r = runner.ps(f"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$t = @{{ TaskPath = {_ps_list([folder + chr(92)])}; TaskName = {_ps_list([name])} }}
try {{
    {verb}-ScheduledTask @t | Out-Null
    "enabled=$((Get-ScheduledTask @t).Settings.Enabled)"
}} catch {{ $_.Exception.Message; exit 1 }}
""", timeout=60)
    if f"enabled={enabled}" not in r.stdout:
        raise OSError(r.output or "Task Scheduler không phản hồi")


def set_enabled(item: StartupEntry, enabled: bool) -> None:
    """Bat/tat 1 muc va cap nhat `item`. Loi quyen -> PermissionError."""
    if item.kind == "task":
        _set_task_enabled(item.name, enabled)
        item.enabled = enabled
        return
    if item.legacy:
        if not enabled:
            return
        saved = _values(item.hive, LEGACY_KEY).get(item.name)
        if saved is None:
            raise FileNotFoundError(f"Không còn lệnh đã lưu của '{item.name}'")
        # Ghi lai vao Run truoc, chi xoa ban luu khi da ghi xong
        _set_value(item.hive, RUN_KEY, item.name, *saved)
        _set_value(item.hive, APPROVED_KEY, item.name,
                   _approved_data(True), winreg.REG_BINARY)
        _delete_value(item.hive, LEGACY_KEY, item.name)
        item.legacy = False
    else:
        _set_value(item.hive, _approved_key(item.kind), item.name,
                   _approved_data(enabled), winreg.REG_BINARY)
    item.enabled = enabled
