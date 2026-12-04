"""
khanh_tool.features.windows.registry
Doc/ghi Windows Registry an toan.
Dung winreg (built-in) - khong goi reg.exe truc tiep.
"""
from __future__ import annotations

from khanh_tool.core.base_feature import BaseFeature


class RegistryFeature(BaseFeature):
    name        = "Registry Tool"
    description = "Doc va ghi Windows Registry an toan"
    version     = "1.0.0"
    category    = "windows"
    requires_admin = False
    tags        = ["registry", "windows"]

    def run(self, action: str = "read", **kwargs) -> any:
        actions = {
            "read":   self.read_value,
            "write":  self.write_value,
            "delete": self.delete_value,
            "exists": self.key_exists,
        }
        fn = actions.get(action)
        if fn:
            return fn(**kwargs)
        self.log(f"Action khong hop le: {action}", "WARNING")
        return None

    # ── Helpers ──────────────────────────────────────────────────
    @staticmethod
    def _parse_hive(path: str):
        """Tach HIVE tu duong dan day du."""
        import winreg
        hive_map = {
            "HKLM": winreg.HKEY_LOCAL_MACHINE,
            "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
            "HKCU": winreg.HKEY_CURRENT_USER,
            "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
            "HKCR": winreg.HKEY_CLASSES_ROOT,
            "HKCC": winreg.HKEY_CURRENT_CONFIG,
            "HKU":  winreg.HKEY_USERS,
        }
        parts = path.replace("/", "\\").split("\\", 1)
        hive  = hive_map.get(parts[0].upper())
        subkey = parts[1] if len(parts) > 1 else ""
        return hive, subkey

    # ── Read ─────────────────────────────────────────────────────
    def read_value(self, path: str, value_name: str = "", **kwargs):
        """
        Doc gia tri registry.
        path: vd "HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion"
        """
        import winreg
        hive, subkey = self._parse_hive(path)
        if hive is None:
            self.log(f"Hive khong hop le: {path}", "WARNING")
            return None
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, value_name)
                self.log(f"Read registry: {path}\\{value_name} = {str(val)[:80]}")
                return val
        except Exception as e:
            self.log(f"Read registry failed: {e}", "WARNING")
            return None

    # ── Write ────────────────────────────────────────────────────
    def write_value(self, path: str, value_name: str,
                    value: any, reg_type: int | None = None, **kwargs) -> bool:
        """Ghi gia tri registry. Yeu cau Admin cho HKLM."""
        import winreg
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False

        hive, subkey = self._parse_hive(path)
        if hive is None:
            return False
        if reg_type is None:
            reg_type = winreg.REG_SZ if isinstance(value, str) else winreg.REG_DWORD
        try:
            with winreg.OpenKey(hive, subkey, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, value_name, 0, reg_type, value)
            self.log(f"Write registry: {path}\\{value_name} = {value}")
            return True
        except Exception as e:
            self.log(f"Write registry failed: {e}", "ERROR")
            return False

    # ── Delete ───────────────────────────────────────────────────
    def delete_value(self, path: str, value_name: str, **kwargs) -> bool:
        import winreg
        hive, subkey = self._parse_hive(path)
        if hive is None:
            return False
        try:
            with winreg.OpenKey(hive, subkey, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as k:
                winreg.DeleteValue(k, value_name)
            self.log(f"Delete registry: {path}\\{value_name}")
            return True
        except FileNotFoundError:
            self.log(f"Registry value khong ton tai: {value_name}", "WARNING")
            return False
        except Exception as e:
            self.log(f"Delete registry failed: {e}", "ERROR")
            return False

    # ── Exists ───────────────────────────────────────────────────
    def key_exists(self, path: str, **kwargs) -> bool:
        import winreg
        hive, subkey = self._parse_hive(path)
        if hive is None:
            return False
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ):
                return True
        except FileNotFoundError:
            return False
        except Exception:
            return False
