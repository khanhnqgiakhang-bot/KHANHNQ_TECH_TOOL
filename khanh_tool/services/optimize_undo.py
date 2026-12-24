"""
khanh_tool.services.optimize_undo
Luu gia tri cu cua may truoc khi chay tung muc toi uu, va hoan tac ve dung
gia tri do (thay cho lenh mac dinh viet san trong optimize_catalog).

Moi muc co danh sach dich (TARGETS). Ban ghi nam trong hoan_tac_toi_uu.json
canh config.json: {key: {machine, taken, before: [...], after: [...]}}.
Phan tu None trong before/after = khong doc duoc dich do.
Khong import tkinter. Chay tren worker thread.
"""
from __future__ import annotations

import json
import os
import re
import winreg
from datetime import datetime
from pathlib import Path
from typing import Callable

from khanh_tool.core.command_runner import runner
from khanh_tool.core.config import _config_path

_HIVES = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
_VIEW = winreg.KEY_WOW64_64KEY
_CONTROL = r"SYSTEM\CurrentControlSet\Control"
_SERVICES = r"SYSTEM\CurrentControlSet\Services"
_CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
_POLICY = r"SOFTWARE\Policies\Microsoft\Windows"
_GUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")

# key trong optimize_catalog -> cac gia tri ma muc do thay doi
TARGETS: dict[str, list[tuple]] = {
    "ultimate_perf": [("plans",)],
    "set_high_perf": [("active_plan",)],
    "disable_hibernate": [("hibernate",)],
    "disable_fast_startup": [("reg", "HKLM", _CONTROL + r"\Session Manager\Power", "HiberbootEnabled")],
    "ntfs_last_access": [("reg", "HKLM", _CONTROL + r"\FileSystem", "NtfsDisableLastAccessUpdate")],
    "visual_best_perf": [
        ("reg", "HKCU", _CV + r"\Explorer\VisualEffects", "VisualFXSetting"),
        ("reg", "HKCU", r"Control Panel\Desktop", "DragFullWindows"),
        ("reg", "HKCU", r"Control Panel\Desktop", "MenuShowDelay"),
    ],
    "timer_resolution": [("bcd",)],
    "disable_search_indexing": [("svc", "WSearch")],
    # Gom ca kich thuoc Page File dat tay; "tu dong quan ly" cung nam o day
    "page_file_auto": [("reg", "HKLM", _CONTROL + r"\Session Manager\Memory Management", "PagingFiles")],
    "disable_telemetry": [("reg", "HKLM", _POLICY + r"\DataCollection", "AllowTelemetry")],
    "disable_diagtrack_svc": [("svc", "DiagTrack")],
    "disable_adid": [("reg", "HKCU", _CV + r"\AdvertisingInfo", "Enabled")],
    "disable_bing_search": [("reg", "HKCU", _CV + r"\Search", "BingSearchEnabled")],
    "disable_recall_ai": [
        ("recall",),
        ("reg", "HKCU", _POLICY + r"\WindowsAI", "DisableAIDataAnalysis"),
    ],
    "disable_activity_history": [("reg", "HKLM", _POLICY + r"\System", "EnableActivityFeed")],
    "disable_xbox_services": [("svc", s) for s in
                              ("XblGameSave", "XblAuthManager", "XboxNetApiSvc", "XboxGipSvc")],
    "disable_fax": [("svc", "Fax")],
    "disable_sysmain": [("svc", "SysMain")],
    "disable_print_spooler": [("svc", "Spooler")],
    "disable_cortana": [
        ("reg", "HKLM", _POLICY + r"\Windows Search", "AllowCortana"),
        ("reg", "HKCU", _CV + r"\Search", "CortanaEnabled"),
    ],
    "tcp_autotuning": [("tcp",)],
    "disable_nagle": [("reg", "HKLM", _SERVICES + r"\Tcpip\Parameters", "TCPNoDelay")],
    "disable_ipv6": [
        ("ipv6",),
        ("reg", "HKLM", _SERVICES + r"\Tcpip6\Parameters", "DisabledComponents"),
    ],
}

_Log = Callable[[str], None]


# ── Registry ──────────────────────────────────────────────────────
def _reg_value(hive: str, path: str, name: str) -> tuple[object, int] | None:
    """None = khong ton tai. Loi quyen -> OSError."""
    try:
        with winreg.OpenKey(_HIVES[hive], path, 0, winreg.KEY_READ | _VIEW) as k:
            return winreg.QueryValueEx(k, name)
    except FileNotFoundError:
        return None


def _reg_read(hive: str, path: str, name: str) -> dict:
    got = _reg_value(hive, path, name)
    if got is None:
        return {"exists": False}
    value, kind = got
    if isinstance(value, bytes):
        return {"exists": True, "kind": kind, "hex": value.hex()}
    return {"exists": True, "kind": kind, "value": value}


def _reg_write(state: dict, hive: str, path: str, name: str) -> None:
    if state["exists"]:
        value = bytes.fromhex(state["hex"]) if "hex" in state else state["value"]
        with winreg.CreateKeyEx(_HIVES[hive], path, 0, winreg.KEY_SET_VALUE | _VIEW) as k:
            winreg.SetValueEx(k, name, 0, state["kind"], value)
        return
    try:
        with winreg.OpenKey(_HIVES[hive], path, 0, winreg.KEY_SET_VALUE | _VIEW) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


# ── Dich vu ───────────────────────────────────────────────────────
_START = {2: "auto", 3: "demand", 4: "disabled"}


def _svc_read(name: str) -> dict | None:
    path = f"{_SERVICES}\\{name}"
    start = _reg_value("HKLM", path, "Start")
    if start is None:
        return {"exists": False}
    if start[0] not in _START:
        return None
    mode = _START[start[0]]
    delayed = _reg_value("HKLM", path, "DelayedAutostart")
    if mode == "auto" and delayed and delayed[0]:
        mode = "delayed-auto"
    out = runner.cmd(["sc", "query", name], timeout=15).stdout
    return {"exists": True, "start": mode, "running": bool(re.search(r":\s*[24]\s+(RUNNING|START_PENDING)", out))}


def _svc_write(state: dict, name: str) -> None:
    if not state["exists"]:
        return
    runner.cmd(["sc", "config", name, "start=", state["start"]], timeout=30)
    if state["running"]:
        runner.cmd(["sc", "start", name], timeout=30)


# ── Nguon dien ────────────────────────────────────────────────────
def _active_plan() -> str | None:
    m = _GUID.search(runner.cmd(["powercfg", "/getactivescheme"], timeout=15).stdout)
    return m.group(0).lower() if m else None


def _active_plan_read() -> dict | None:
    guid = _active_plan()
    return {"guid": guid} if guid else None


def _active_plan_write(state: dict) -> None:
    runner.cmd(["powercfg", "/setactive", state["guid"]], timeout=15)


def _plans_read() -> dict | None:
    active = _active_plan()
    found = {g.lower() for g in _GUID.findall(runner.cmd(["powercfg", "/L"], timeout=15).stdout)}
    return {"schemes": sorted(found), "active": active} if active and found else None


def _hibernate_read() -> dict | None:
    got = _reg_value("HKLM", _CONTROL + r"\Power", "HibernateEnabled")
    return None if got is None else {"on": bool(got[0])}


def _hibernate_write(state: dict) -> None:
    runner.cmd(["powercfg", "-h", "on" if state["on"] else "off"], timeout=30)


# ── Boot (bcdedit) ────────────────────────────────────────────────
_BCD_NAMES = ("useplatformtick", "disabledynamictick")


def _bcd_read() -> dict | None:
    r = runner.cmd(["bcdedit", "/enum", "{current}"], timeout=15)
    if not r.ok:
        return None
    state: dict = {}
    for name in _BCD_NAMES:
        m = re.search(rf"^{name}\s+(\S+)", r.stdout, re.M | re.I)
        value = m.group(1).lower() if m else None
        if value not in (None, "yes", "no"):
            return None
        state[name] = value
    return state


def _bcd_write(state: dict) -> None:
    now = _bcd_read() or {}
    for name in _BCD_NAMES:
        if state[name] is not None:
            runner.cmd(["bcdedit", "/set", name, state[name]], timeout=15)
        elif now.get(name) is not None:
            runner.cmd(["bcdedit", "/deletevalue", name], timeout=15)


# ── Mang ──────────────────────────────────────────────────────────
def _tcp_read() -> dict | None:
    return runner.ps_json(r"""
$ErrorActionPreference = 'Stop'
$t = Get-NetTCPSetting -SettingName Internet
@{ autotuning = "$($t.AutoTuningLevelLocal)".ToLower(); heuristics = "$($t.ScalingHeuristics)".ToLower()
   rss = "$((Get-NetOffloadGlobalSetting).ReceiveSideScaling)".ToLower() } | ConvertTo-Json -Compress
""", timeout=60)


def _tcp_write(state: dict) -> None:
    base = ["netsh", "int", "tcp", "set"]
    runner.cmd(base + ["global", f"autotuninglevel={state['autotuning']}"], timeout=20)
    runner.cmd(base + ["global", f"rss={state['rss']}"], timeout=20)
    runner.cmd(base + ["heuristics", state["heuristics"]], timeout=20)


def _ipv6_read() -> dict | None:
    d = runner.ps_json(r"""
$ErrorActionPreference = 'Stop'
$on = @(Get-NetAdapterBinding -ComponentID ms_tcpip6 | Where-Object Enabled | ForEach-Object { "$($_.InstanceID)" })
@{ enabled = $on } | ConvertTo-Json -Compress
""", timeout=60)
    if d is None:
        return None
    return {"enabled": sorted(m.group(0).lower() for m in map(_GUID.search, d["enabled"]) if m)}


def _ipv6_write(state: dict) -> None:
    # Chi bat lai card truoc do dang bat; card khach da tat san thi giu nguyen
    ids = ",".join(f"'{g}'" for g in state["enabled"] if _GUID.fullmatch(g))
    if ids:
        runner.ps(f"""
$ids = @({ids})
Get-NetAdapterBinding -ComponentID ms_tcpip6 |
    Where-Object {{ $ids -contains "$($_.InstanceID)".Split('}}')[0].Trim('{{') }} |
    Enable-NetAdapterBinding
""", timeout=60)


# ── Recall ────────────────────────────────────────────────────────
def _recall_read() -> dict | None:
    return runner.ps_json(r"""
$ErrorActionPreference = 'Stop'
$f = Get-WindowsOptionalFeature -Online | Where-Object FeatureName -eq 'Recall'
@{ on = ("$($f.State)" -like 'Enable*') } | ConvertTo-Json -Compress
""", timeout=120)


def _recall_write(state: dict) -> None:
    if state["on"]:
        runner.ps("Enable-WindowsOptionalFeature -Online -FeatureName Recall -NoRestart", timeout=300)


_READ = {"reg": _reg_read, "svc": _svc_read, "active_plan": _active_plan_read,
         "plans": _plans_read, "hibernate": _hibernate_read, "bcd": _bcd_read,
         "tcp": _tcp_read, "ipv6": _ipv6_read, "recall": _recall_read}
_WRITE = {"reg": _reg_write, "svc": _svc_write, "active_plan": _active_plan_write,
          "hibernate": _hibernate_write, "bcd": _bcd_write,
          "tcp": _tcp_write, "ipv6": _ipv6_write, "recall": _recall_write}
_VOLATILE = {"svc": "running", "plans": "active"}  # doi tu nhien, khong dung de so sanh
_NAMES = {"active_plan": "Gói nguồn điện", "plans": "Gói nguồn điện do tool tạo",
          "hibernate": "Hibernate", "bcd": "Timer (bcdedit)", "tcp": "TCP AutoTuning",
          "ipv6": "IPv6 trên card mạng", "recall": "Recall"}


def _title(target: tuple) -> str:
    kind = target[0]
    if kind == "reg":
        return target[3]
    return f"Dịch vụ {target[1]}" if kind == "svc" else _NAMES[kind]


def _capture(key: str) -> list[dict | None]:
    out: list[dict | None] = []
    for kind, *args in TARGETS[key]:
        try:
            out.append(_READ[kind](*args))
        except (OSError, KeyError, TypeError):
            out.append(None)
    return out


def _same(kind: str, a: dict | None, b: dict | None) -> bool:
    if a is None or b is None:
        return a is b
    skip = _VOLATILE.get(kind)
    return {k: v for k, v in a.items() if k != skip} == {k: v for k, v in b.items() if k != skip}


# ── File luu ──────────────────────────────────────────────────────
def store_path() -> Path:
    return _config_path().with_name("hoan_tac_toi_uu.json")


def _load() -> dict:
    try:
        data = json.loads(store_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def get_record(key: str) -> dict | None:
    """Ban ghi dung duoc cua chinh may nay, hoac None."""
    rec = _load().get(key)
    if (key not in TARGETS or not isinstance(rec, dict)
            or rec.get("machine") != os.environ.get("COMPUTERNAME", "")
            or not isinstance(rec.get("before"), list)
            or len(rec["before"]) != len(TARGETS[key])):
        return None
    return rec


def before_run(key: str) -> bool:
    """Luu gia tri hien tai truoc khi chay muc. False = co phan khong doc duoc.

    Chay lai muc khi may van nhu lan truoc tool de lai thi GIU gia tri goc;
    neu ai do da chinh khac di thi gia tri hien tai la goc moi.
    """
    if key not in TARGETS:
        return True
    now = _capture(key)
    old = get_record(key)
    if old is not None:
        after = old.get("after")
        if after is None or all(_same(t[0], a, b) for t, a, b in zip(TARGETS[key], after, now)):
            return None not in old["before"]
    data = _load()
    data[key] = {"machine": os.environ.get("COMPUTERNAME", ""),
                 "taken": datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "before": now, "after": None}
    _save(data)
    return None not in now


def after_run(key: str) -> None:
    if get_record(key) is None:
        return
    data = _load()
    data[key]["after"] = _capture(key)
    _save(data)


# ── Hoan tac ──────────────────────────────────────────────────────
def _restore_plans(before: dict, after: dict | None) -> bool:
    """Chi xoa cac goi nguon sinh ra khi chay muc nay."""
    if after is None:
        return False
    created = set(after["schemes"]) - set(before["schemes"])
    if _active_plan() in created:
        _active_plan_write({"guid": before["active"]})
    for guid in sorted(created):
        runner.cmd(["powercfg", "/delete", guid], timeout=15)
    now = _plans_read()
    return now is not None and not created & set(now["schemes"])


def restore(key: str, default_undo: Callable[[_Log], bool], log: _Log) -> bool:
    """Tra ve gia tri da luu va doc lai de kiem chung. True = da dung het.

    Chua co ban ghi -> chay `default_undo` (lenh mac dinh Windows). Co phan
    khong doc duoc luc luu -> chay default_undo truoc, roi ghi de phan da biet.
    """
    rec = get_record(key)
    if rec is None:
        if key in TARGETS:
            log("  ⚠ Chưa lưu giá trị cũ của máy — đặt về mặc định Windows")
        return default_undo(log)

    log(f"  Khôi phục giá trị đã lưu lúc {rec['taken']}")
    ok = True
    if None in rec["before"]:
        log("  ⚠ Có phần không đọc được lúc lưu — phần đó đặt về mặc định Windows")
        ok = default_undo(log)
    after = rec.get("after") or [None] * len(rec["before"])
    for target, want, left in zip(TARGETS[key], rec["before"], after):
        if want is None:
            continue
        kind, *args = target
        try:
            if kind == "plans":
                good = _restore_plans(want, left)
            else:
                _WRITE[kind](want, *args)
                now = _READ[kind](*args)
                good = _same(kind, want, now)
                if good and want.get("running") and not now["running"]:
                    good = False
        except (OSError, KeyError, TypeError) as e:
            log(f"  {e}")
            good = False
        log(f"  {'✅' if good else '❌'} {_title(target)}: "
            + ("đã về giá trị cũ" if good else "chưa về được giá trị cũ"))
        ok = ok and good
    if ok:
        data = _load()
        data.pop(key, None)
        _save(data)
    return ok
