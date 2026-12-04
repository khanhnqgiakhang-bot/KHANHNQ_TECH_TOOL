"""
khanh_tool.features.windows.service
Quan ly Windows Services: query, start, stop, set startup.
Dung PowerShell/CIM thay vi parse text "sc query".
"""
from __future__ import annotations

from dataclasses import dataclass

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.services.system_service import SystemService, ServiceStatus


@dataclass
class ServiceInfo:
    name:        str
    display_name: str = ""
    state:       str = "UNKNOWN"   # Running | Stopped | Paused
    start_type:  str = "unknown"   # Automatic | Manual | Disabled
    pid:         int = 0
    description: str = ""


class ServiceManagerFeature(BaseFeature):
    name        = "Service Manager"
    description = "Quan ly dich vu Windows: xem, bat, tat, doi startup"
    version     = "1.0.0"
    category    = "windows"
    requires_admin = True
    tags        = ["service", "windows", "admin"]

    def __init__(self):
        super().__init__()
        self._svc = SystemService()

    def run(self, action: str = "list", **kwargs) -> any:
        actions = {
            "list":    self.list_services,
            "query":   self.query,
            "start":   self.start,
            "stop":    self.stop,
            "restart": self.restart,
            "enable":  self.enable,
            "disable": self.disable,
        }
        fn = actions.get(action)
        if not fn:
            self.log(f"Action khong hop le: {action}", "WARNING")
            return None
        return fn(**kwargs)

    def list_services(self, filter_state: str = "", **kwargs) -> list[ServiceInfo]:
        """
        Lay danh sach tat ca service (hoac filter theo state).
        filter_state: "" | "Running" | "Stopped"
        """
        filter_clause = ""
        if filter_state:
            filter_clause = f"| Where-Object {{ $_.Status -eq '{filter_state}' }}"

        script = f"""
Get-Service {filter_clause} | Select-Object Name, DisplayName, Status, StartType |
  ForEach-Object {{
    "$($_.Name)|$($_.DisplayName)|$($_.Status)|$($_.StartType)"
  }}
"""
        from khanh_tool.core.command_runner import runner
        r = runner.ps(script, timeout=20)
        services = []
        for line in r.stdout.splitlines():
            parts = line.split("|")
            if len(parts) >= 4:
                services.append(ServiceInfo(
                    name         = parts[0],
                    display_name = parts[1],
                    state        = parts[2],
                    start_type   = parts[3],
                ))
        self.log(f"Tim thay {len(services)} service" + (f" ({filter_state})" if filter_state else ""))
        return services

    def query(self, name: str, **kwargs) -> ServiceStatus:
        status = self._svc.query_service(name)
        self.log(f"Service {name}: state={status.state} start={status.start}")
        return status

    def start(self, name: str, **kwargs) -> bool:
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False
        result = self._svc.start_service(name)
        self.log(f"Start {name}: {'OK' if result else 'FAIL'}")
        return result

    def stop(self, name: str, **kwargs) -> bool:
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False
        result = self._svc.stop_service(name)
        self.log(f"Stop {name}: {'OK' if result else 'FAIL'}")
        return result

    def restart(self, name: str, **kwargs) -> bool:
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False
        self.stop(name=name)
        import time; time.sleep(1)
        return self.start(name=name)

    def enable(self, name: str, startup: str = "Automatic", **kwargs) -> bool:
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False
        result = self._svc.set_service_startup(name, startup)
        self.log(f"Enable {name} ({startup}): {'OK' if result else 'FAIL'}")
        return result

    def disable(self, name: str, **kwargs) -> bool:
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING"); return False
        self.stop(name=name)
        result = self._svc.set_service_startup(name, "Disabled")
        self.log(f"Disable {name}: {'OK' if result else 'FAIL'}")
        return result
