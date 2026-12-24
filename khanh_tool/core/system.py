"""
khanh_tool.core.system
Ham tien ich he thong: is_admin, sys_drive, fmt_size, get_dir_size...
Khong import tkinter - co the dung tu bat ky dau.
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from pathlib import Path

from khanh_tool.core.logger import log_event


# ── Kiem tra quyen ───────────────────────────────────────────────
def is_admin() -> bool:
    """Tra ve True neu process dang chay voi quyen Administrator."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_winpe() -> bool:
    """Tra ve True neu dang chay trong moi truong WinPE (USB boot)."""
    sd = (os.environ.get("SystemDrive") or "").upper()
    wd = (os.environ.get("WINDIR") or "").upper()
    return sd.startswith("X:") or wd.startswith("X:\\")


def sys_drive() -> Path:
    """Tra ve Path cua o cai Windows (thuong la C:\\)."""
    sd = os.environ.get("SystemDrive") or "C:"
    return Path(sd if sd.endswith("\\") else sd + "\\")


# ── Format ───────────────────────────────────────────────────────
def fmt_size(size: int) -> str:
    """Dinh dang bytes thanh chuoi de doc: 1.5 GB."""
    s = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if s < 1024.0:
            return f"{s:.1f} {unit}"
        s /= 1024.0
    return f"{s:.1f} PB"


# ── Thu muc size voi cache ────────────────────────────────────────
_DIRSIZE_CACHE: dict[str, tuple[int, float]] = {}
_DIRSIZE_TTL   = 5.0  # giay


def get_dir_size(p: Path, use_cache: bool = True) -> int:
    """
    Tinh tong kich thuoc thu muc bang os.scandir() (nhanh hon rglob ~3x).
    Cache TTL 5 giay tranh lap nhieu lan trong 1 session.
    """
    key = str(Path(p).resolve())
    if use_cache:
        cached = _DIRSIZE_CACHE.get(key)
        if cached and (time.monotonic() - cached[1]) < _DIRSIZE_TTL:
            return cached[0]
    total = 0
    stack = [str(p)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                        elif e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                    except OSError:
                        pass
        except OSError:
            pass
    if use_cache:
        _DIRSIZE_CACHE[key] = (total, time.monotonic())
    return total


# ── Long-path safe copy ───────────────────────────────────────────
def safe_path(p: Path | str) -> Path:
    """Prefix \\\\?\\ de bypass MAX_PATH 260 chars tren Windows."""
    p = Path(p)
    if os.name != "nt":
        return p
    s = str(p.resolve())
    if s.startswith("\\\\"):
        return Path(s)
    return Path("\\\\?\\" + s)


def safe_copy2(src: Path | str, dst: Path | str) -> None:
    """shutil.copy2 voi long-path support."""
    import shutil
    src, dst = Path(src), Path(dst)
    if len(str(src)) > 200 or len(str(dst)) > 200:
        src, dst = safe_path(src), safe_path(dst)
    shutil.copy2(src, dst)


# ── Error classifier ─────────────────────────────────────────────
def classify_error(exc: Exception | None) -> str:
    """
    Chuyen exception thanh thong bao loi tieng Viet ro rang cho log.
    Dung winerror code khi co the.
    """
    if exc is None:
        return "Loi khong xac dinh"
    winerr = getattr(exc, "winerror", None)
    errno_ = getattr(exc, "errno",    None)

    WIN_MAP = {
        2:   "File khong ton tai (ERROR_FILE_NOT_FOUND)",
        3:   "Duong dan khong ton tai (ERROR_PATH_NOT_FOUND)",
        5:   "Tu choi truy cap (ERROR_ACCESS_DENIED)",
        32:  "File dang duoc dung (ERROR_SHARING_VIOLATION)",
        33:  "File bi khoa (ERROR_LOCK_VIOLATION)",
        80:  "File dich da ton tai (ERROR_FILE_EXISTS)",
        87:  "Tham so khong hop le (ERROR_INVALID_PARAMETER)",
        112: "O dia khong du dung luong (ERROR_DISK_FULL)",
        145: "Thu muc khong trong (ERROR_DIR_NOT_EMPTY)",
        183: "File/thu muc da ton tai (ERROR_ALREADY_EXISTS)",
        206: "Ten file qua dai (ERROR_FILENAME_EXCED_RANGE)",
        1307: "Khong du quyen ACL (ERROR_INVALID_OWNER)",
        1314: "Dac quyen khong du (ERROR_PRIVILEGE_NOT_HELD)",
        1920: "Khong doc duoc file: ma hoa hoac hong (ERROR_CANT_ACCESS_FILE)",
    }
    POSIX_MAP = {
        13: "Tu choi truy cap (EACCES)",
        22: "Ten file khong hop le (EINVAL)",
        28: "Khong du dung luong (ENOSPC)",
        36: "Ten file qua dai (ENAMETOOLONG)",
    }
    if winerr and winerr in WIN_MAP:
        return WIN_MAP[winerr]
    if errno_ and errno_ in POSIX_MAP:
        return POSIX_MAP[errno_]
    msg     = str(exc)
    msg_low = msg.lower()
    if "access" in msg_low or "denied" in msg_low:
        return f"Tu choi truy cap - {msg[:120]}"
    if "disk full" in msg_low or "space" in msg_low:
        return f"Het dung luong o dia - {msg[:120]}"
    if "used by another" in msg_low or "sharing" in msg_low:
        return f"File bi khoa boi tien trinh khac - {msg[:120]}"
    if "not found" in msg_low or "no such" in msg_low:
        return f"Khong tim thay file/thu muc - {msg[:120]}"
    return f"{type(exc).__name__}: {msg[:200]}"


def shorten_path(p: str, max_len: int = 70) -> str:
    """Rut gon duong dan dai de log de doc: C:\\Users\\...\\file.txt"""
    if len(p) <= max_len:
        return p
    parts = p.replace("\\", "/").split("/")
    if len(parts) <= 4:
        return p[:max_len - 3] + "..."
    head = "/".join(parts[:3])
    tail = "/".join(parts[-2:])
    combined = f"{head}/.../{tail}".replace("/", "\\")
    return combined if len(combined) <= max_len else p[:max_len - 3] + "..."


def open_like_double_click(path: str | Path) -> None:
    """
    Mo file bang ung dung mac dinh, giong bam dup trong Explorer.

    Tool chay quyen Admin; os.startfile/webbrowser mo trinh duyet cung quyen
    Admin va co may khong hien gi. Dua qua explorer.exe thi Explorer dang chay
    (quyen thuong) mo file. Khong mo duoc -> OSError.
    """
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file: {path}")
    _explorer(str(path))


def open_url(url: str) -> bool:
    """Mo trang web bang trinh duyet mac dinh voi quyen thuong. False = khong mo duoc."""
    if not re.match(r"https?://[^\s\"]+$", url or "", re.I):
        log_event(f"open_url: bo qua dia chi khong hop le: {url!r}", "WARNING")
        return False
    try:
        _explorer(url)
        return True
    except OSError as e:
        log_event(f"open_url: {e}", "ERROR")
        return False


def _explorer(target: str) -> None:
    explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
    # Luon dat trong ngoac kep: explorer coi dau phay la ngan cach tham so
    subprocess.Popen(f'"{explorer}" "{target}"')
