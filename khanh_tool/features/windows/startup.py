"""
khanh_tool.features.windows.startup
Quan ly chuong trinh khoi dong Windows.
Dung WMI/Registry - khong parse text.
"""
from __future__ import annotations

from dataclasses import dataclass

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner


@dataclass
class StartupItem:
    name:     str
    command:  str
    location: str   # Registry key or folder
    user:     str = ""
    enabled:  bool = True


class StartupManagerFeature(BaseFeature):
    name        = "Startup Manager"
    description = "Xem va quan ly chuong trinh tu dong khoi dong"
    version     = "1.0.0"
    category    = "windows"
    requires_admin = True
    tags        = ["startup", "windows", "performance"]

    def run(self, action: str = "list", **kwargs) -> any:
        actions = {
            "list":    self.list_startup,
            "disable": self.disable_item,
            "enable":  self.enable_item,
        }
        fn = actions.get(action)
        if fn:
            return fn(**kwargs)
        self.log(f"Action khong hop le: {action}", "WARNING")
        return None

    def list_startup(self, **kwargs) -> list[StartupItem]:
        """Lay danh sach startup items qua WMI (khong parse text)."""
        script = r"""
Get-CimInstance Win32_StartupCommand |
  Select-Object Name, Command, Location, User |
  ForEach-Object {
    "$($_.Name)|$($_.Command)|$($_.Location)|$($_.User)"
  }
"""
        r = runner.ps(script, timeout=20)
        items = []
        for line in r.stdout.splitlines():
            if "|" not in line:
                continue
            parts = line.split("|")
            if len(parts) >= 3:
                items.append(StartupItem(
                    name     = parts[0].strip(),
                    command  = parts[1].strip(),
                    location = parts[2].strip(),
                    user     = parts[3].strip() if len(parts) > 3 else "",
                ))
        self.log(f"Tim thay {len(items)} startup items")
        return items

    def disable_item(self, name: str, **kwargs) -> bool:
        """Tat startup item bang Registry."""
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False

        script = f"""
$key = 'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run'
if (!(Test-Path $key)) {{ New-Item -Path $key -Force | Out-Null }}
# Gia tri 03 00 00 00... = disabled trong StartupApproved
$val = [byte[]](0x03,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00)
Set-ItemProperty -Path $key -Name '{name}' -Value $val -Type Binary -Force
"Disabled: {name}"
"""
        r = runner.ps(script, timeout=10)
        ok = r.ok
        self.log(f"Disable startup '{name}': {'OK' if ok else 'FAIL'}")
        return ok

    def enable_item(self, name: str, **kwargs) -> bool:
        """Bat lai startup item."""
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False

        script = f"""
$key = 'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run'
if (Test-Path $key) {{
    Remove-ItemProperty -Path $key -Name '{name}' -EA SilentlyContinue
    "Enabled: {name}"
}} else {{
    "Key khong ton tai - item co the da enabled"
}}
"""
        r = runner.ps(script, timeout=10)
        ok = r.ok
        self.log(f"Enable startup '{name}': {'OK' if ok else 'FAIL'}")
        return ok

    def open_task_manager(self) -> None:
        """Mo Task Manager tab Startup."""
        runner.cmd_visible(["taskmgr.exe"])

    def open_msconfig(self) -> None:
        """Mo msconfig."""
        runner.cmd_visible(["msconfig.exe"])
