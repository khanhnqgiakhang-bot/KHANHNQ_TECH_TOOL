"""
khanh_tool.core.base_feature
Interface chuan cho moi Feature / Plugin.
Moi feature ke thua BaseFeature va implement run().
"""
from __future__ import annotations

from typing import Any, Callable
from khanh_tool.core.logger import log_event


class BaseFeature:
    """
    Interface chuan cho moi feature.

    Moi plugin/feature phai:
    1. Ke thua BaseFeature
    2. Khai bao: name, description, version, category
    3. Implement: run()

    Tuy chon:
    - setup()   : chay 1 lan khi load
    - teardown(): chay khi unload
    - validate(): kiem tra dieu kien truoc khi chay
    """

    # ── Metadata (override trong subclass) ───────────────────────
    name:        str = "Base Feature"
    description: str = ""
    version:     str = "1.0.0"
    category:    str = "general"       # network | windows | repair | tools
    requires_admin: bool = False
    tags:        list[str] = []

    def __init__(self) -> None:
        self._enabled  = True
        self._log_fn:  Callable[[str], None] | None = None

    # ── Lifecycle ─────────────────────────────────────────────────
    def setup(self) -> None:
        """Chay 1 lan khi feature duoc load. Override neu can."""
        pass

    def teardown(self) -> None:
        """Chay khi feature bi unload. Override de don dep."""
        pass

    def validate(self) -> tuple[bool, str]:
        """
        Kiem tra dieu kien truoc khi chay.
        Tra ve (ok: bool, reason: str).
        Override de them dieu kien rieng.
        """
        if self.requires_admin:
            from khanh_tool.core.system import is_admin
            if not is_admin():
                return False, "Yeu cau quyen Administrator"
        return True, ""

    # ── Main entrypoint ───────────────────────────────────────────
    def run(self, **kwargs: Any) -> Any:
        """
        Chay feature. PHAI override trong subclass.
        kwargs: tham so tuy theo feature.
        """
        raise NotImplementedError(f"{self.__class__.__name__}.run() chua duoc implement")

    # ── Logging ──────────────────────────────────────────────────
    def set_log_fn(self, fn: Callable[[str], None]) -> None:
        """Dat callback log de feature gui message ra UI."""
        self._log_fn = fn

    def log(self, msg: str, level: str = "INFO") -> None:
        """Ghi log ra file VA gui den UI neu co log_fn."""
        log_event(f"[{self.name}] {msg}", level)
        if self._log_fn:
            self._log_fn(msg)

    # ── Enable/disable ────────────────────────────────────────────
    @property
    def enabled(self) -> bool:
        return self._enabled

    def enable(self)  -> None: self._enabled = True
    def disable(self) -> None: self._enabled = False

    # ── Repr ─────────────────────────────────────────────────────
    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name!r} v{self.version}>"
