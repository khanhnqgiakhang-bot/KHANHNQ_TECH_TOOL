"""
khanh_tool.services.startup_service
Bat/tat chuong trinh khoi dong cung Windows (khoa Run cua HKCU/HKLM).

Trang thai ghi vao StartupApproved\\Run giong Task Manager: lenh trong khoa Run
duoc giu nguyen, nen tat bao nhieu muc cung bat lai duoc.

Ban cu chuyen lenh sang khoa RunDisabled; cac muc con nam o do van duoc
liet ke va bat lai duoc (legacy=True).
Khong import tkinter.
"""
from __future__ import annotations

import struct
import time
import winreg
from dataclasses import dataclass

_CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
RUN_KEY = _CV + r"\Run"
LEGACY_KEY = _CV + r"\RunDisabled"
APPROVED_KEY = _CV + r"\Explorer\StartupApproved\Run"

_HIVES = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
_VIEW = winreg.KEY_WOW64_64KEY


@dataclass
class StartupEntry:
    hive: str            # "HKCU" | "HKLM"
    name: str
    command: str
    enabled: bool
    legacy: bool = False  # lenh con nam trong RunDisabled cua ban cu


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


def list_entries() -> list[StartupEntry]:
    items: list[StartupEntry] = []
    for hive in _HIVES:
        run = _values(hive, RUN_KEY)
        # Ten gia tri registry khong phan biet hoa/thuong
        approved = {n.lower(): v for n, (v, _) in _values(hive, APPROVED_KEY).items()}
        for name, (value, _) in run.items():
            if name:
                items.append(StartupEntry(hive, name, str(value),
                                          is_approved(approved.get(name.lower()))))
        active = {n.lower() for n in run}
        for name, (value, _) in _values(hive, LEGACY_KEY).items():
            if name and name.lower() not in active:
                items.append(StartupEntry(hive, name, str(value), False, legacy=True))
    return items


def set_enabled(item: StartupEntry, enabled: bool) -> None:
    """Bat/tat 1 muc va cap nhat `item`. Loi quyen -> PermissionError."""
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
        _set_value(item.hive, APPROVED_KEY, item.name,
                   _approved_data(enabled), winreg.REG_BINARY)
    item.enabled = enabled
