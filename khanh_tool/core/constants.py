"""
khanh_tool.core.constants
Tat ca hang so toan cuc - khong import gi tu noi bo.
"""
from __future__ import annotations
import re

APP_TITLE   = "KHANHNQ - WINDOWS TECHNICIAN TOOL"
APP_VERSION = "v5.17.7-stable"
PHONE       = "0362102648"

# GitHub update
GITHUB_REPO = "khanhnqgiakhang-bot/KHANHNQ_TECH_TOOL"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"

# Win32 flag: khong hien cua so CMD khi goi subprocess
CREATE_NO_WINDOW: int = 0x08000000

IGNORE_USERS: frozenset[str] = frozenset({
    "Default", "Default User", "All Users", "Public",
    "defaultuser0", "Administrator",
})

ITEM_KEYS: list[str] = [
    "Desktop", "Documents", "Downloads", "Pictures",
    "VGCA_Signer", "Chrome_Profile", "Edge_Profile", "CocCoc_Profile",
    "Fonts",
]

# Mau sac giao dien - GitHub Dark theme
C: dict[str, str] = {
    "bg":       "#0d1117",
    "sidebar":  "#161b22",
    "panel":    "#1c2128",
    "card":     "#2d333b",
    "card2":    "#373e47",
    "accent":   "#4d8ef0",
    "accent2":  "#388bfd",
    "accentbg": "#1f2d45",
    "success":  "#3fb950",
    "warning":  "#d29922",
    "danger":   "#f85149",
    "text":     "#cdd9e5",
    "text_dim": "#768390",
    "border":   "#444c56",
    "log_bg":   "#0d1117",
    "log_fg":   "#3fb950",
}

CHECKLIST_ITEMS: list[tuple[str, list[str]]] = [
    ("TRUOC KHI CAI", [
        "Kiem tra bao hanh may",
        "Hoi yeu cau: Win 10 hay Win 11",
        "Backup data user (tab SAO LUU)",
        "Backup Driver",
        "Luu Key Windows / Office (tab HE THONG)",
        "Backup WiFi profiles",
        "Xuat danh sach phan mem",
        "Chup anh man hinh Desktop truoc",
        "Ghi nho: may co UEFI hay Legacy",
        "Neu khach giu mat khau trinh duyet: bat Sync truoc",
    ]),
    ("TRONG KHI CAI", [
        "Tao USB boot (Rufus/Ventoy)",
        "Vao BIOS chinh boot USB",
        "Format dung phan vung C:",
        "Chon dung phien ban Windows",
        "Nhap key (neu co)",
        "Ket noi mang sau khi cai xong",
        "Cai Windows Update",
        "Cai driver (tu backup hoac web)",
    ]),
    ("SAU KHI CAI", [
        "Restore data user (tab KHOI PHUC)",
        "Restore WiFi profiles",
        "Cai phan mem co ban (tab CAI PHAN MEM)",
        "Cai Office / phan mem dac thu",
        "Cai phan mem bao mat",
        "Chay SFC + DISM (tab SUA WINDOWS)",
        "Kiem tra am thanh, webcam, mang",
        "Kiem tra pin (laptop)",
        "Tối ưu Windows (tab TỐI ƯU)",
        "Bàn giao máy + hướng dẫn khách",
    ]),
]

DNS_PRESETS: dict[str, tuple[str, str]] = {
    "Google (8.8.8.8)":      ("8.8.8.8",         "8.8.4.4"),
    "Cloudflare (1.1.1.1)":  ("1.1.1.1",         "1.0.0.1"),
    "OpenDNS":               ("208.67.222.222",   "208.67.220.220"),
    "VNPT (203.113.131.1)":  ("203.113.131.1",    "203.113.131.2"),
    "Tu dong (DHCP)":        ("",                 ""),
}

RE_IPV4 = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)$"
)

# Log widget gioi han so dong tranh memory leak
LOG_MAX_LINES: int = 5_000

# Compat alias for old code
_RE_IPV4 = RE_IPV4
