"""
khanh_tool.features.network.dns
DNS lookup, flush, set, check.
"""
from __future__ import annotations

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner
from khanh_tool.core.constants import DNS_PRESETS, RE_IPV4
from khanh_tool.services.network_service import NetworkService


class DnsFeature(BaseFeature):
    name        = "DNS Manager"
    description = "Quan ly DNS: xem, doi, flush, kiem tra"
    version     = "1.0.0"
    category    = "network"
    requires_admin = True
    tags        = ["dns", "network"]

    def __init__(self):
        super().__init__()
        self._svc = NetworkService()

    def run(self, action: str = "flush", **kwargs) -> bool:
        """
        action: flush | set | reset | check
        kwargs cho set: adapter, primary, secondary
        """
        actions = {
            "flush": self.flush,
            "set":   self.set_dns,
            "reset": self.reset_dns,
            "check": self.check_dns,
        }
        fn = actions.get(action)
        if not fn:
            self.log(f"Action khong hop le: {action}", "WARNING")
            return False
        return fn(**kwargs)

    def flush(self, **kwargs) -> bool:
        self.log("Flush DNS cache...")
        ok = self._svc.flush_dns()
        self.log("Flush DNS: OK" if ok else "Flush DNS: FAIL")
        return ok

    def set_dns(self, adapter: str = "", primary: str = "",
                secondary: str = "", preset: str = "", **kwargs) -> bool:
        """
        Set DNS cho adapter.
        preset: ten preset trong DNS_PRESETS (vd 'Google (8.8.8.8)')
        hoac truyen primary/secondary truc tiep.
        """
        ok, reason = self.validate()
        if not ok:
            self.log(reason, "WARNING")
            return False

        if preset and preset in DNS_PRESETS:
            primary, secondary = DNS_PRESETS[preset]

        if not adapter:
            self.log("Can cung cap ten adapter", "WARNING")
            return False

        result = self._svc.set_dns(adapter, primary, secondary)
        self.log(f"Set DNS [{adapter}] -> {primary or 'DHCP'}: {'OK' if result else 'FAIL'}")
        return result

    def reset_dns(self, adapter: str = "", **kwargs) -> bool:
        """Reset DNS ve DHCP."""
        return self.set_dns(adapter=adapter, primary="", secondary="")

    def check_dns(self, host: str = "google.com", **kwargs) -> dict:
        """Kiem tra DNS resolution."""
        import socket
        try:
            ip = socket.gethostbyname(host)
            self.log(f"DNS OK: {host} -> {ip}")
            return {"ok": True, "host": host, "ip": ip}
        except socket.gaierror as e:
            self.log(f"DNS FAIL: {host} -> {e}", "WARNING")
            return {"ok": False, "host": host, "error": str(e)}

    def list_presets(self) -> dict:
        return dict(DNS_PRESETS)
