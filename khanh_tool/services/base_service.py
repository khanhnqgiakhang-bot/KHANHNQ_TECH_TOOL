"""
khanh_tool.services.base_service
Base class cho tat ca Service.
Service = tang trung gian giua UI va Core.
UI -> Service.method() -> runner.cmd([...]) -> CmdResult
"""
from __future__ import annotations

from khanh_tool.core.command_runner import runner, CmdResult, CommandRunner
from khanh_tool.core.system import is_admin
from khanh_tool.core.logger import log_event


class BaseService:
    """
    Tat ca service ke thua class nay.
    Cung cap:
      - self.runner  : CommandRunner singleton
      - self.log()   : ghi log
      - self._require_admin() : kiem tra quyen
    """

    def __init__(self) -> None:
        self.runner: CommandRunner = runner

    def log(self, msg: str, level: str = "INFO") -> None:
        log_event(f"[{self.__class__.__name__}] {msg}", level)

    def _require_admin(self) -> bool:
        if not is_admin():
            self.log("Yeu cau quyen Administrator", "WARNING")
            return False
        return True

    def _ok(self, r: CmdResult, action: str) -> bool:
        """Log ket qua va tra ve bool."""
        if r.ok:
            self.log(f"{action}: thanh cong")
        else:
            self.log(f"{action}: that bai rc={r.returncode} | {r.stderr[:120]}", "WARNING")
        return r.ok
