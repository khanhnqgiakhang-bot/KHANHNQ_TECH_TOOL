"""
Vi du plugin: Ping Sweep
Drop file nay vao thu muc plugins/ -> tu dong load.
Chay: plugin.run(network="192.168.1.0/24")
"""
from __future__ import annotations

import socket
from concurrent.futures import ThreadPoolExecutor, as_completed

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.command_runner import runner


class PingSweepPlugin(BaseFeature):
    name        = "Ping Sweep"
    description = "Quet dia chi IP trong mang noi bo"
    version     = "1.0.0"
    category    = "network"
    tags        = ["ping", "scan", "network"]

    def run(self, network: str = "192.168.1", count: int = 254,
            max_workers: int = 50, **kwargs) -> list[str]:
        """
        Quet mang va tra ve danh sach IP con song.
        network: prefix vi du "192.168.1"
        count: so host can quet (1..count)
        """
        ok, reason = self.validate()
        if not ok:
            self.log(f"Khong the chay: {reason}", "WARNING")
            return []

        self.log(f"Bat dau quet {network}.1 - {network}.{count}")
        alive: list[str] = []

        def _ping(ip: str) -> tuple[str, bool]:
            r = runner.net(["ping", "-n", "1", "-w", "500", ip], timeout=3)
            is_up = r.ok and "TTL=" in r.stdout
            return ip, is_up

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            ips = [f"{network}.{i}" for i in range(1, count + 1)]
            futures = {pool.submit(_ping, ip): ip for ip in ips}
            done = 0
            for fut in as_completed(futures):
                done += 1
                ip, is_up = fut.result()
                if is_up:
                    alive.append(ip)
                    self.log(f"  ALIVE: {ip}")
                if done % 50 == 0:
                    self.log(f"  Tien do: {done}/{count} ({len(alive)} alive)")

        alive.sort(key=lambda x: list(map(int, x.split("."))))
        self.log(f"Xong: {len(alive)}/{count} host dang song")
        return alive
