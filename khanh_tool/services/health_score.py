"""
khanh_tool.services.health_score
Gom moi ket qua kiem tra thanh mot "anh chup" suc khoe: diem /100 kem ly do tru,
luu anh chup truoc khi sua de so sanh trong bao cao ban giao.

Muc khong doc duoc thi KHONG tinh diem va duoc liet ke ro, khong coi la tot.
Khong import tkinter.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from khanh_tool.core.config import _config_path
from khanh_tool.core.logger import log_event
from khanh_tool.services import (
    battery_health, dashboard_service, disk_health, event_history, security_status, startup_service,
)

EVENT_DAYS = 30
BEFORE_MAX_AGE = timedelta(days=7)

# Diem tru theo muc; nhieu o/pin cung loai chi tru muc nang nhat
POINTS = {
    "disk":        {"bad": 40, "warn": 15},
    "disk_events": {"bad": 15, "warn": 5},
    "whea":        {"bad": 15, "warn": 5},
    "bsod":        {"bad": 15, "warn": 7},
    "power":       {"bad": 8,  "warn": 4},
    "apps":        {"warn": 3},
    "battery":     {"bad": 15, "warn": 7},
    "antivirus":   {"bad": 15, "warn": 5},
    "firewall":    {"warn": 5},
    "devices":     {"warn": 5},
    "free_space":  {"bad": 10, "warn": 5},
}
_RANK = {"bad": 0, "warn": 1, "info": 2, "ok": 2}


def disk_checks(disks: list[dict]) -> list[dict]:
    if not disks:
        return [{"key": "disk", "title": "Ổ cứng", "level": "unknown",
                 "value": "Không đọc được thông tin ổ cứng", "note": ""}]
    return [{"key": "disk", "title": f"Ổ cứng {d['model']}", "level": d["level"],
             "value": d["verdict"], "note": " · ".join(d["details"])} for d in disks]


def space_check(volumes: list[tuple[str, int, int]], system: str) -> tuple[dict, int | None]:
    title = f"Dung lượng trống ổ {system[:1]}"
    for root, used, total in volumes:
        if root[:2].upper() == system.upper() and total:
            free = total - used
            pct = free * 100 / total
            level = "bad" if pct < 5 else "warn" if pct < 10 else "ok"
            return {"key": "free_space", "title": title, "level": level,
                    "value": f"{dashboard_service.fmt_bytes(free)} ({pct:.0f}%)",
                    "note": "Ổ hệ thống sắp đầy, nên dọn bớt" if level != "ok" else ""}, free
    return {"key": "free_space", "title": title, "level": "unknown",
            "value": "Không đọc được", "note": ""}, None


def score(checks: list[dict]) -> dict:
    worst: dict[str, dict] = {}
    skipped, counted = [], 0
    for c in checks:
        table = POINTS.get(c["key"])
        if table is None:
            continue
        if c["level"] == "unknown":
            skipped.append(c["title"])
            continue
        counted += 1
        pts = table.get(c["level"], 0)
        if pts and pts > worst.get(c["key"], {"points": 0})["points"]:
            worst[c["key"]] = {"points": pts, "title": c["title"], "level": c["level"],
                               "reason": c["value"]}
    minus = sorted(worst.values(), key=lambda x: -x["points"])
    if counted < 4:
        return {"value": None, "grade": "Không đủ dữ liệu để chấm điểm", "minus": minus, "skipped": skipped}
    value = max(0, 100 - sum(m["points"] for m in minus))
    if worst.get("disk", {}).get("level") == "bad":
        value = min(value, 45)      # o sap hong thi may khong the "kha"
    grade = ("Tốt" if value >= 90 else "Khá" if value >= 75 else
             "Cần chú ý" if value >= 50 else "Kém")
    return {"value": value, "grade": grade, "minus": minus, "skipped": skipped}


def collect() -> dict:
    """Chup toan bo tinh trang may. Chay tren worker thread (khoang 10-40 giay)."""
    jobs = {"disks": disk_health.collect, "battery": battery_health.collect,
            "events": lambda: event_history.collect(EVENT_DAYS), "security": security_status.collect,
            "startup": startup_service.list_entries, "boot": startup_service.boot_time,
            "volumes": dashboard_service.fixed_volumes}
    raw: dict = {}
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futures = {k: ex.submit(fn) for k, fn in jobs.items()}
        for k, fut in futures.items():
            try:
                raw[k] = fut.result()
            except Exception as e:
                log_event(f"health_score {k}: {e}", "ERROR")
                raw[k] = None
    space, free = space_check(raw["volumes"] or [], os.environ.get("SystemDrive", "C:"))
    checks = (disk_checks(raw["disks"] or []) + [space] + battery_health.checks(raw["battery"])
              + event_history.checks(raw["events"]) + security_status.checks(raw["security"])
              + [startup_service.boot_check(raw["boot"])])
    startup, devices = raw["startup"], (raw["security"] or {}).get("devices")
    return {
        "taken": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "checks": checks, "score": score(checks), "disks": raw["disks"] or [],
        "coverage": event_history.coverage_note(raw["events"]) if raw["events"] else "",
        "metrics": {
            "free": free,
            # Ten khac "startup" cua ban cu: nay dem ca Run 32-bit va thu muc Startup,
            # nen khong so voi anh chup cu duoc
            "startup_apps": None if startup is None else sum(e.enabled for e in startup),
            "devices": None if devices is None else len(devices),
        },
    }


# ── Anh chup truoc khi sua ────────────────────────────────────────
def before_path() -> Path:
    return _config_path().with_name("truoc_khi_sua.json")


def save_before(snap: dict) -> None:
    path = before_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_before() -> dict | None:
    """None neu chua chup, file hong, hoac anh chup qua cu (cua lan sua truoc)."""
    try:
        snap = json.loads(before_path().read_text(encoding="utf-8"))
        age = datetime.now() - datetime.strptime(snap["taken"], "%Y-%m-%d %H:%M")
        snap["score"]["skipped"], snap["checks"], snap["metrics"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return snap if age <= BEFORE_MAX_AGE else None


def compare(before: dict, after: dict) -> list[dict]:
    """[{label, before, after, trend}] — trend: better | worse | same."""
    rows = []

    def add(label, b, a, delta):
        rows.append({"label": label, "before": b, "after": a,
                     "trend": "better" if delta > 0 else "worse" if delta < 0 else "same"})

    sb, sa = before["score"], after["score"]
    # Hai lan do khac so muc thi diem khong so sanh duoc
    if None not in (sb["value"], sa["value"]) and set(sb["skipped"]) == set(sa["skipped"]):
        add("Điểm sức khoẻ", f"{sb['value']}/100", f"{sa['value']}/100", sa["value"] - sb["value"])
    mb, ma = before["metrics"], after["metrics"]
    fmt = dashboard_service.fmt_bytes
    for key, label, show, sign in (("free", "Dung lượng trống ổ hệ thống", fmt, 1),
                                   ("startup_apps", "App khởi động cùng Windows", str, -1),
                                   ("devices", "Thiết bị lỗi driver", str, -1)):
        b, a = mb.get(key), ma.get(key)
        if b is None or a is None:
            continue
        same = show(b) == show(a)
        add(label, show(b), show(a), 0 if same else (a - b) * sign)
    cb = {c["key"]: c for c in before["checks"]}
    for c in after["checks"]:
        if c["key"] in ("antivirus", "firewall") and c["key"] in cb:
            b = cb[c["key"]]
            if "unknown" not in (b["level"], c["level"]):
                add(c["title"], b["value"], c["value"], _RANK[c["level"]] - _RANK[b["level"]])
    return rows


def report_lines(snap: dict) -> list[str]:
    s = snap["score"]
    head = f"{s['value']}/100 — {s['grade']}" if s["value"] is not None else s["grade"]
    out = [f"💯 Điểm sức khoẻ: {head}"]
    out += [f"    −{m['points']}  {m['title']}: {m['reason']}" for m in s["minus"]]
    if s["skipped"]:
        out.append(f"    Không tính (chưa đọc được): {', '.join(s['skipped'])}")
    return out + check_lines(snap["checks"])


def check_lines(checks: list[dict]) -> list[str]:
    icons = {**disk_health.ICONS, "info": "ℹ"}
    out = []
    for c in checks:
        out.append(f"{icons[c['level']]} {c['title']}: {c['value']}")
        if c["note"]:
            out.append(f"    {c['note']}")
    return out
