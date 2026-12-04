"""
khanh_tool.features.network.scan
Port scan, service detection, network info.
"""
from __future__ import annotations

import socket
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner


# Common ports voi ten dich vu
COMMON_PORTS: dict[int, str] = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP",
    53: "DNS", 80: "HTTP", 110: "POP3", 135: "RPC",
    139: "NetBIOS", 143: "IMAP", 443: "HTTPS", 445: "SMB",
    3306: "MySQL", 3389: "RDP", 5900: "VNC", 8080: "HTTP-Alt",
    8443: "HTTPS-Alt", 27017: "MongoDB",
}


@dataclass
class PortResult:
    port:    int
    service: str
    open:    bool
    banner:  str = ""


class PortScanFeature(BaseFeature):
    name        = "Port Scanner"
    description = "Quet port tren host hoac mang noi bo"
    version     = "1.0.0"
    category    = "network"
    tags        = ["port", "scan", "security"]

    def run(self, host: str = "127.0.0.1",
            ports: list[int] | None = None,
            timeout: float = 1.0,
            max_workers: int = 100,
            **kwargs) -> list[PortResult]:
        """
        Quet cac port tren host.
        ports: None = quet common ports
        """
        ports = ports or sorted(COMMON_PORTS.keys())
        self.log(f"Quet {len(ports)} ports tren {host}...")
        results: list[PortResult] = []

        def _check(port: int) -> PortResult:
            svc = COMMON_PORTS.get(port, f"port/{port}")
            try:
                with socket.create_connection((host, port), timeout=timeout) as s:
                    banner = ""
                    try:
                        s.settimeout(0.5)
                        banner = s.recv(256).decode("utf-8", errors="ignore").strip()[:80]
                    except Exception:
                        pass
                    return PortResult(port=port, service=svc, open=True, banner=banner)
            except OSError:
                return PortResult(port=port, service=svc, open=False)

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_check, p): p for p in ports}
            for fut in as_completed(futures):
                r = fut.result()
                results.append(r)

        open_ports = [r for r in results if r.open]
        open_ports.sort(key=lambda x: x.port)
        self.log(f"Tim thay {len(open_ports)}/{len(ports)} port mo:")
        for p in open_ports:
            banner_str = f" [{p.banner}]" if p.banner else ""
            self.log(f"  {p.port:5} {p.service:<12}{banner_str}")
        return open_ports


class NetworkInfoFeature(BaseFeature):
    name        = "Network Info"
    description = "Thong tin mang: IP, MAC, gateway, ARP..."
    version     = "1.0.0"
    category    = "network"
    tags        = ["info", "network", "ip"]

    def run(self, **kwargs) -> str:
        """Lay thong tin mang day du."""
        from khanh_tool.services.network_service import NetworkService
        svc  = NetworkService()
        info = svc.get_config_wmi()
        self.log("Da lay thong tin mang")
        return info

    def get_adapters(self) -> list:
        from khanh_tool.services.network_service import NetworkService
        return NetworkService().list_adapters()

    def arp_table(self) -> str:
        r = runner.net(["arp", "-a"], timeout=10)
        return r.output

    def netstat(self, listening_only: bool = False) -> str:
        args = ["netstat", "-ano"]
        if listening_only:
            # Filter sau
            r = runner.net(args, timeout=20)
            lines = [l for l in r.output.splitlines()
                     if "LISTENING" in l or l.startswith("Proto")]
            return "\n".join(lines)
        r = runner.net(args, timeout=20)
        return r.output
