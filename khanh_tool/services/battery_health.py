"""
khanh_tool.services.battery_health
Do chai pin = dung luong sac day hien tai / dung luong thiet ke, doc tu
powercfg /batteryreport /xml. Khong import tkinter.
"""
from __future__ import annotations

import ctypes
import os
import tempfile
import xml.etree.ElementTree as ET

from khanh_tool.core.command_runner import runner


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full_life", ctypes.c_ulong)]


def has_battery() -> bool | None:
    """None = Windows khong biet."""
    st = _PowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return None
    except (AttributeError, OSError):
        return None
    return None if st.flag == 255 else not st.flag & 128


def _int(text) -> int:
    try:
        return int(str(text or "").strip())
    except ValueError:
        return 0


def parse(xml_text: str | bytes) -> list[dict]:
    out = []
    for el in ET.fromstring(xml_text).iter():
        if el.tag.rsplit("}", 1)[-1] != "Battery":
            continue
        v = {c.tag.rsplit("}", 1)[-1]: c.text for c in el}
        if "DesignCapacity" not in v:
            continue
        design, full = _int(v["DesignCapacity"]), _int(v.get("FullChargeCapacity"))
        out.append({
            "name": " ".join(x.strip() for x in (v.get("Manufacturer"), v.get("Id")) if x and x.strip()),
            "design": design, "full": full, "cycles": _int(v.get("CycleCount")),
            "health": min(100, round(full * 100 / design)) if design and full else None,
        })
    return out


def collect(timeout: int = 60) -> list[dict] | None:
    """[] = may khong co pin, None = khong doc duoc."""
    if has_battery() is False:
        return []
    with tempfile.TemporaryDirectory(prefix="KhanhTool_") as d:
        path = os.path.join(d, "battery.xml")
        runner.cmd(["powercfg", "/batteryreport", "/xml", "/output", path], timeout=timeout)
        try:
            with open(path, "rb") as f:
                return parse(f.read()) or None
        except (OSError, ET.ParseError):
            return None


def checks(batteries: list[dict] | None) -> list[dict]:
    if batteries is None:
        return [{"key": "battery", "title": "Pin", "level": "unknown",
                 "value": "Không đọc được thông tin pin", "note": ""}]
    if not batteries:
        return [{"key": "battery", "title": "Pin", "level": "info",
                 "value": "Máy không có pin", "note": ""}]
    out = []
    for i, b in enumerate(batteries, 1):
        title = "Pin" if len(batteries) == 1 else f"Pin {i}"
        h = b["health"]
        if h is None:
            level, value, verdict = "unknown", "Pin không báo dung lượng", ""
        else:
            level = "ok" if h >= 80 else "warn" if h >= 60 else "bad"
            verdict = {"ok": "Pin còn tốt", "warn": "Pin đã chai, thời gian dùng giảm",
                       "bad": "Pin chai nặng, nên thay"}[level]
            value = f"Còn {h}% (chai {100 - h}%)"
        parts = [verdict]
        if b["design"] and b["full"]:
            parts.append(f"{b['full']:,} / {b['design']:,} mWh".replace(",", "."))
        if b["cycles"]:
            parts.append(f"{b['cycles']} lần sạc")
        out.append({"key": "battery", "title": title, "level": level, "value": value,
                    "note": " · ".join(p for p in parts if p)})
    return out
