"""
khanh_tool.core.config
Luu va doc cai dat nguoi dung.
- Luu vao %APPDATA%/KhanhTool/config.json (Windows)
- Thread-safe read/write
- Default values an toan
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any


# ── Config file location ──────────────────────────────────────────
def _config_path() -> Path:
    """
    Windows: %APPDATA%/KhanhTool/config.json
    Fallback: thu muc ben canh run.py
    """
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        d = Path(appdata) / "KhanhTool"
    else:
        d = Path(__file__).parent.parent.parent  # thu muc chua khanh_tool/
    d.mkdir(parents=True, exist_ok=True)
    return d / "config.json"


# ── Default settings ─────────────────────────────────────────────
DEFAULTS: dict[str, Any] = {
    # AI / BSOD Analyzer
    "gemini_api_key":     "",
    "gemini_model":       "gemini-1.5-flash",
    "gemini_timeout":     30,

    # Backup
    "default_backup_path": "",
    "backup_verify":       True,        # CRC32 spot-check sau backup
    "backup_use_vss":      True,        # Volume Shadow Copy

    # Network
    "default_dns_preset":  "Google (8.8.8.8)",
    "ping_count":          4,
    "ping_timeout":        2,           # giay moi hop

    # UI / UX
    "theme":               "dark",
    "log_max_lines":       5000,
    "confirm_dangerous":   True,        # hoi xac nhan truoc khi chay lenh nguy hiem

    # Technician info (dung trong bao cao ban giao)
    "tech_name":           "",
    "tech_phone":          "",
    "report_output_dir":   "",

    # Winget / install
    "winget_accept_source": True,
    "install_log_verbose":  False,

    # System
    "auto_restore_point":  True,        # tao restore point truoc khi toi uu
    "log_level":           "INFO",      # DEBUG | INFO | WARNING | ERROR

    # App lock
    "app_password_hash":   "",          # SHA-256 hex; empty = no lock
}


# ── Config class ──────────────────────────────────────────────────
class Config:
    """
    Quan ly settings toan cuc.
    Dung:
        from khanh_tool.core.config import config
        config.get("gemini_api_key")
        config.set("gemini_api_key", "AIza...")
        config.save()
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._path = _config_path()
        self._load()

    # ── Read ─────────────────────────────────────────────────────
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._data:
                return self._data[key]
            if key in DEFAULTS:
                return DEFAULTS[key]
            return default

    def get_all(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    # ── Write ────────────────────────────────────────────────────
    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value

    def update(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._data.update(data)

    def reset(self, key: str | None = None) -> None:
        """Reset 1 key hoac toan bo ve default."""
        with self._lock:
            if key:
                self._data[key] = DEFAULTS.get(key)
            else:
                self._data = dict(DEFAULTS)

    # ── Persistence ──────────────────────────────────────────────
    def save(self) -> bool:
        """Ghi config ra file JSON. Tra ve True neu thanh cong."""
        with self._lock:
            try:
                tmp = self._path.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(self._data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                tmp.replace(self._path)   # atomic rename
                return True
            except Exception as e:
                from khanh_tool.core.logger import log_event
                log_event(f"Config save failed: {e}", "ERROR")
                return False

    def _load(self) -> None:
        """Doc config tu file. Im lang neu file chua ton tai."""
        try:
            if self._path.exists():
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                # Merge: giu default cho key chua co trong file
                merged = dict(DEFAULTS)
                merged.update(raw)
                with self._lock:
                    self._data = merged
        except Exception as e:
            from khanh_tool.core.logger import log_event
            log_event(f"Config load failed (dung default): {e}", "WARNING")

    def reload(self) -> None:
        self._load()

    @property
    def path(self) -> Path:
        return self._path


# ── Singleton ─────────────────────────────────────────────────────
config = Config()
