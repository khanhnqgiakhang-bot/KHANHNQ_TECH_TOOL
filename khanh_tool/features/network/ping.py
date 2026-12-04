"""
khanh_tool.features.network.ping
Ping, ping sweep, latency check.
"""
from __future__ import annotations

import socket
from concurrent.futures import ThreadPoolExecutor, as_completed

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner


class PingFeature(BaseFeature):
    name        = "Ping"
    description = "Kiem tra ket noi mang den mot host"
    version     = "1.0.0"
    category    = "network"
    tags        = ["ping", "network", "latency"]

    def run(self, host: str = "8.8.8.8", count: int = 4, **kwargs) -> dict:
        """
        Ping host va tra ve ket qua.
        Returns: {host, sent, received, lost_pct, avg_ms, output}
        """
        r = runner.net(["ping", "-n", str(count), host], timeout=count * 3 + 5)
        result = self._parse_ping(r.stdout, host, count)
        self.log(f"Ping {host}: {result['received']}/{result['sent']} packets, {result['avg_ms']}ms avg")
        return result

    def _parse_ping(self, output: str, host: str, sent: int) -> dict:
        import re
        received = 0
        avg_ms   = 0
        # Parse "Packets: Sent = 4, Received = 4, Lost = 0"
        m = re.search(r"Received\s*=\s*(\d+)", output, re.IGNORECASE)
        if m:
            received = int(m.group(1))
        # Parse "Average = 12ms"
        m = re.search(r"Average\s*=\s*(\d+)\s*ms", output, re.IGNORECASE)
        if m:
            avg_ms = int(m.group(1))
        lost     = sent - received
        lost_pct = round(lost * 100 / sent) if sent else 0
        return {
            "host":     host,
            "sent":     sent,
            "received": received,
            "lost":     lost,
            "lost_pct": lost_pct,
            "avg_ms":   avg_ms,
            "ok":       received > 0,
            "output":   output,
        }


class PingSweepFeature(BaseFeature):
    name        = "Ping Sweep"
    description = "Quet tat ca IP trong mang noi bo"
    version     = "1.0.0"
    category    = "network"
    tags        = ["ping", "sweep", "scan"]

    def run(self, network: str = "192.168.1", start: int = 1,
            end: int = 254, max_workers: int = 50, **kwargs) -> list[str]:
        """
        Quet danh sach IP va tra ve cac host con song.
        network: phan prefix, vd "192.168.1"
        """
        self.log(f"Quet {network}.{start} - {network}.{end} ({end-start+1} host)...")
        alive: list[str] = []

        def _check(ip: str) -> tuple[str, bool]:
            r = runner.net(["ping", "-n", "1", "-w", "500", ip], timeout=3)
            return ip, r.ok and "TTL=" in r.stdout

        total = end - start + 1
        done  = 0
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            ips     = [f"{network}.{i}" for i in range(start, end + 1)]
            futures = {pool.submit(_check, ip): ip for ip in ips}
            for fut in as_completed(futures):
                done += 1
                ip, is_up = fut.result()
                if is_up:
                    alive.append(ip)
                    self.log(f"  ALIVE: {ip}")
                if done % 50 == 0:
                    self.log(f"  {done}/{total} quet xong ({len(alive)} alive)")

        alive.sort(key=lambda x: [int(p) for p in x.split(".")])
        self.log(f"Ket qua: {len(alive)}/{total} host dang song")
        return alive


class LatencyCheckFeature(BaseFeature):
    name        = "Latency Check"
    description = "Kiem tra do tre mang den nhieu host"
    version     = "1.0.0"
    category    = "network"
    tags        = ["latency", "ping", "monitor"]

    DEFAULT_HOSTS = ["8.8.8.8", "1.1.1.1", "google.com", "facebook.com"]

    def run(self, hosts: list[str] | None = None, count: int = 4, **kwargs) -> list[dict]:
        """
        Kiem tra latency den nhieu host.
        Tra ve list ket qua sap xep theo avg_ms.
        """
        hosts = hosts or self.DEFAULT_HOSTS
        ping  = PingFeature()
        ping.set_log_fn(self._log_fn)

        results = []
        for host in hosts:
            r = ping.run(host=host, count=count)
            results.append(r)
            status = f"OK {r['avg_ms']}ms" if r["ok"] else f"FAIL ({r['lost_pct']}% lost)"
            self.log(f"  {host:<20} {status}")

        results.sort(key=lambda x: x["avg_ms"] if x["ok"] else 9999)
        return results
