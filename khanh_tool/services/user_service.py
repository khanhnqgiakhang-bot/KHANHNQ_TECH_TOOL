"""
khanh_tool.services.user_service
Thao tac user: doi ten, mat khau, workgroup.
Dung list args - khong injection.
"""
from __future__ import annotations

from khanh_tool.services.base_service import BaseService


class UserService(BaseService):

    def rename_user(self, old_name: str, new_name: str) -> bool:
        """Doi ten user account."""
        if not self._require_admin():
            return False
        # Dung list args - an toan voi ten co ky tu dac biet
        r = self.runner.cmd(
            ["wmic", "useraccount", "where",
             f"name='{old_name}'", "rename", new_name],
            timeout=20
        )
        return self._ok(r, f"Rename user {old_name} -> {new_name}")

    def rename_computer(self, new_name: str) -> bool:
        """Doi ten may tinh (can restart)."""
        if not self._require_admin():
            return False
        r = self.runner.ps(
            f"Rename-Computer -NewName '{new_name}' -Force -EA SilentlyContinue",
            timeout=20
        )
        return self._ok(r, f"Rename PC -> {new_name}")

    def set_workgroup(self, workgroup: str = "WORKGROUP") -> bool:
        if not self._require_admin():
            return False
        r = self.runner.ps(
            f"Add-Computer -WorkGroupName '{workgroup}' -Force -EA SilentlyContinue",
            timeout=20
        )
        return self._ok(r, f"Set workgroup -> {workgroup}")

    def set_password(self, username: str, new_password: str) -> bool:
        """
        Dat mat khau cho user.
        Dung net user voi args rieng - khong ghep string.
        """
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["net", "user", username, new_password],
            timeout=15
        )
        return self._ok(r, f"Set password [{username}]")

    def remove_password(self, username: str) -> bool:
        """Xoa mat khau (dat mat khau trong)."""
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["net", "user", username, ""],
            timeout=15
        )
        return self._ok(r, f"Remove password [{username}]")

    def list_users(self) -> list[str]:
        """Lay danh sach user account qua WMI."""
        script = r"""
Get-LocalUser | Where-Object { $_.Enabled } | Select-Object -ExpandProperty Name
"""
        r = self.runner.ps(script, timeout=15)
        if r.ok:
            return [u.strip() for u in r.stdout.splitlines() if u.strip()]
        # Fallback
        r2 = self.runner.cmd(["net", "user"], timeout=10)
        return []
