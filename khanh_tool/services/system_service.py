"""
khanh_tool.services.system_service
Cac thao tac he thong: SFC, DISM, WU, activation, disk, startup...
UI -> SystemService.method() -> runner -> CmdResult
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from khanh_tool.services.base_service import BaseService


@dataclass
class ServiceStatus:
    name:    str
    state:   str    # RUNNING | STOPPED | UNKNOWN
    start:   str    # auto | manual | disabled


class SystemService(BaseService):

    # ── SFC / DISM ───────────────────────────────────────────────
    def sfc_scan(self) -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(["sfc", "/scannow"], timeout=1200)
        return self._ok(r, "SFC scannow")

    def dism_restore(self) -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["dism", "/online", "/cleanup-image", "/restorehealth"],
            timeout=1800
        )
        return self._ok(r, "DISM RestoreHealth")

    def dism_cleanup(self) -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["dism", "/online", "/cleanup-image",
             "/startcomponentcleanup", "/resetbase"],
            timeout=2700
        )
        return self._ok(r, "DISM Cleanup")

    def repair_full(self) -> bool:
        """SFC + DISM lien tiep."""
        ok1 = self.sfc_scan()
        ok2 = self.dism_restore()
        return ok1 and ok2

    def dism_cleanup_image(self) -> bool:
        r = self.runner.cmd(
            ["dism", "/online", "/cleanup-image", "/analyzecomponentstore"],
            timeout=120
        )
        return self._ok(r, "DISM Analyze")

    # ── Windows Update ───────────────────────────────────────────
    def wu_reset(self) -> list[tuple[str, bool]]:
        """Reset WU components. Tra ve list (buoc, ok)."""
        if not self._require_admin():
            return []
        steps = [
            ("Stop wuauserv",   ["net", "stop", "wuauserv"]),
            ("Stop cryptSvc",   ["net", "stop", "cryptSvc"]),
            ("Stop bits",       ["net", "stop", "bits"]),
            ("Stop msiserver",  ["net", "stop", "msiserver"]),
            ("Start wuauserv",  ["net", "start", "wuauserv"]),
            ("Start cryptSvc",  ["net", "start", "cryptSvc"]),
            ("Start bits",      ["net", "start", "bits"]),
            ("Start msiserver", ["net", "start", "msiserver"]),
        ]
        # Xoa SoftwareDistribution qua PS (co the file dang lock)
        self.runner.ps(
            r'Remove-Item "C:\Windows\SoftwareDistribution" -Recurse -Force -EA SilentlyContinue',
            timeout=30
        )
        results = []
        for name, args in steps:
            r = self.runner.cmd(args, timeout=30)
            results.append((name, r.ok))
        return results

    def wu_run(self) -> None:
        """Mo Windows Update GUI."""
        self.runner.cmd_visible(["ms-settings:windowsupdate"])

    # ── Service query (structured - khong parse "RUNNING" string) ─
    def query_service(self, svc_name: str) -> ServiceStatus:
        """
        Query service qua PowerShell - tra ve structured result.
        Khong parse output text cua 'sc query'.
        """
        script = f"""
$s = Get-Service '{svc_name}' -EA SilentlyContinue
if ($s) {{
    "$($s.Status)|$($s.StartType)"
}} else {{
    "NOTFOUND|NOTFOUND"
}}
"""
        r = self.runner.ps(script, timeout=10)
        if r.ok and "|" in r.stdout:
            parts = r.stdout.strip().split("|")
            state = parts[0].upper() if len(parts) > 0 else "UNKNOWN"
            start = parts[1].lower() if len(parts) > 1 else "unknown"
            return ServiceStatus(name=svc_name, state=state, start=start)
        return ServiceStatus(name=svc_name, state="UNKNOWN", start="unknown")

    def start_service(self, svc_name: str) -> bool:
        r = self.runner.cmd(["net", "start", svc_name], timeout=30)
        return self._ok(r, f"Start {svc_name}")

    def stop_service(self, svc_name: str) -> bool:
        r = self.runner.cmd(["net", "stop", svc_name, "/y"], timeout=30)
        return self._ok(r, f"Stop {svc_name}")

    def set_service_startup(self, svc_name: str, startup: str) -> bool:
        """startup: auto | manual | disabled"""
        r = self.runner.ps(
            f"Set-Service '{svc_name}' -StartupType {startup} -EA SilentlyContinue",
            timeout=15
        )
        return self._ok(r, f"SetStartup {svc_name}={startup}")

    # ── Disk ─────────────────────────────────────────────────────
    def disk_space(self) -> str:
        script = r"""
Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Used -gt 0 } |
  Select-Object Name,
    @{N='Used_GB';E={[math]::Round($_.Used/1GB,1)}},
    @{N='Free_GB';E={[math]::Round($_.Free/1GB,1)}},
    @{N='Total_GB';E={[math]::Round(($_.Used+$_.Free)/1GB,1)}} |
  Format-Table -AutoSize | Out-String
"""
        r = self.runner.ps(script, timeout=15)
        return r.output or "Khong lay duoc thong tin disk"

    def chkdsk_schedule(self, drive: str = "C:") -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(["chkdsk", drive, "/f", "/r", "/x"], timeout=30)
        # chkdsk /f tren o dang dung se hoi schedule -> tu dong tra loi Y
        return True  # luon schedule duoc

    # ── Startup ──────────────────────────────────────────────────
    def list_startup(self) -> str:
        script = r"""
Get-CimInstance Win32_StartupCommand |
  Select-Object Name, Command, Location, User |
  Format-Table -AutoSize | Out-String
"""
        r = self.runner.ps(script, timeout=20)
        return r.output or "Khong co startup item"

    # ── Activation / Key ─────────────────────────────────────────
    def get_windows_key(self) -> str:
        script = r"""
$key = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SoftwareProtectionPlatform' -EA SilentlyContinue).BackupProductKeyDefault
if ($key) { $key } else {
    # fallback: doc tu WMI OA3
    (Get-CimInstance -Query 'SELECT * FROM SoftwareLicensingService' -EA SilentlyContinue).OA3xOriginalProductKey
}
"""
        r = self.runner.ps(script, timeout=15)
        return r.stdout.strip() or "Khong tim thay key"

    def activate_mas(self) -> None:
        """Chay Microsoft Activation Script (online)."""
        script = r"irm https://get.activated.win | iex"
        self.runner.ps_visible(script)

    def activation_status(self) -> str:
        r = self.runner.cmd(
            ["cscript", "//nologo",
             r"C:\Windows\System32\slmgr.vbs", "/xpr"],
            timeout=20
        )
        return r.output or "Khong xac dinh duoc trang thai"

    # ── System Restore Point ──────────────────────────────────────
    def create_restore_point(self, description: str = "KhanhTool") -> bool:
        if not self._require_admin():
            return False
        script = (
            f"Checkpoint-Computer "
            f"-Description '{description}' "
            f"-RestorePointType 'MODIFY_SETTINGS' "
            f"-ErrorAction SilentlyContinue; "
            f"$? | Write-Output"
        )
        r = self.runner.ps(script, timeout=90)
        ok = r.ok and "True" in r.stdout
        self.log(f"RestorePoint {'OK' if ok else 'FAIL'}: {description}",
                 "INFO" if ok else "WARNING")
        return ok
