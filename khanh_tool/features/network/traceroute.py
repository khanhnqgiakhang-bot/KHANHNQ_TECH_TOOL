"""
khanh_tool.features.network.traceroute
Traceroute + MTU discovery.
"""
from __future__ import annotations

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner
from khanh_tool.services.network_service import NetworkService


class TracerouteFeature(BaseFeature):
    name        = "Traceroute"
    description = "Theo doi duong di goi tin tren mang"
    version     = "1.0.0"
    category    = "network"
    tags        = ["traceroute", "network", "diagnostic"]

    def run(self, host: str = "8.8.8.8", max_hops: int = 20, **kwargs) -> str:
        self.log(f"Traceroute den {host} (toi da {max_hops} hop)...")
        r = runner.net(["tracert", "-d", "-h", str(max_hops), host], timeout=90)
        self.log("Traceroute hoan thanh")
        return r.output


class MtuDiscoveryFeature(BaseFeature):
    name        = "MTU Discovery"
    description = "Tim kich thuoc MTU toi uu bang binary search (CCNA)"
    version     = "1.0.0"
    category    = "network"
    tags        = ["mtu", "network", "ccna"]

    def run(self, host: str = "8.8.8.8", **kwargs) -> int:
        """
        Tim MTU toi uu bang binary search.
        Tra ve MTU tim duoc (bytes), hoac 0 neu that bai.
        """
        self.log(f"MTU discovery den {host}...")
        svc = NetworkService()
        mtu = svc.discover_mtu(host)
        if mtu:
            self.log(f"MTU toi uu: {mtu} bytes")
        else:
            self.log("Khong tim duoc MTU", "WARNING")
        return mtu
