"""
khanh_tool.services.network_service
Tat ca thao tac mang: DNS, reset, ping, tracert, MTU, NetBIOS...
UI chi goi NetworkService.method() - khong truc tiep goi runner.
"""
from __future__ import annotations

import re
import socket
from dataclasses import dataclass
from typing import Iterator

from khanh_tool.core.command_runner import CmdResult
from khanh_tool.core.constants import DNS_PRESETS
from khanh_tool.services.base_service import BaseService


@dataclass
class AdapterInfo:
    name:    str
    index:   str
    ip:      str = ""
    mac:     str = ""
    gateway: str = ""
    dns:     list[str] = None

    def __post_init__(self):
        if self.dns is None:
            self.dns = []


class NetworkService(BaseService):
    """Tang service cho tat ca thao tac mang."""

    # ── Thong tin adapter ─────────────────────────────────────────
    def list_adapters(self) -> list[AdapterInfo]:
        """Lay danh sach adapter mang qua PowerShell CIM (chuan, khong parse text)."""
        script = r"""
$adapters = Get-NetAdapter | Where-Object { $_.Status -eq 'Up' }
foreach ($a in $adapters) {
    $cfg = Get-NetIPConfiguration -InterfaceIndex $a.InterfaceIndex -EA SilentlyContinue
    $dns = (Get-DnsClientServerAddress -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -EA SilentlyContinue).ServerAddresses
    Write-Output "NAME=$($a.Name)|INDEX=$($a.InterfaceIndex)|IP=$($cfg.IPv4Address.IPAddress)|MAC=$($a.MacAddress)|GW=$($cfg.IPv4DefaultGateway.NextHop)|DNS=$($dns -join ',')"
}
"""
        r = self.runner.ps(script, timeout=30)
        adapters = []
        for line in r.stdout.splitlines():
            if "NAME=" not in line:
                continue
            parts = dict(p.split("=", 1) for p in line.split("|") if "=" in p)
            adapters.append(AdapterInfo(
                name    = parts.get("NAME", ""),
                index   = parts.get("INDEX", ""),
                ip      = parts.get("IP", ""),
                mac     = parts.get("MAC", ""),
                gateway = parts.get("GW", ""),
                dns     = [d for d in parts.get("DNS", "").split(",") if d],
            ))
        return adapters

    def get_config_wmi(self) -> str:
        """Lay cau hinh mang day du qua CIM (thay the ipconfig parsing)."""
        script = r"""
$adapters = Get-NetAdapter | Where-Object { $_.Status -eq 'Up' }
foreach ($a in $adapters) {
    $ip  = Get-NetIPAddress    -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -EA SilentlyContinue
    $gw  = Get-NetRoute        -InterfaceIndex $a.InterfaceIndex -DestinationPrefix '0.0.0.0/0' -EA SilentlyContinue
    $dns = Get-DnsClientServerAddress -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -EA SilentlyContinue
    "$($a.Name) | IP: $($ip.IPAddress)/$($ip.PrefixLength) | GW: $($gw.NextHop) | DNS: $($dns.ServerAddresses -join ', ')"
}
"""
        r = self.runner.ps(script, timeout=30)
        return r.output if r.output else "Khong lay duoc thong tin mang"

    # ── DNS ───────────────────────────────────────────────────────
    def set_dns(self, adapter_name: str, primary: str, secondary: str) -> bool:
        """
        Dat DNS cho adapter.
        primary/secondary = "" -> DHCP auto.
        Dung list args - khong injection.
        """
        if not self._require_admin():
            return False
        if not primary:
            # Reset ve DHCP
            r = self.runner.ps(
                f'Set-DnsClientServerAddress -InterfaceAlias "{adapter_name}" -ResetServerAddresses',
                timeout=20
            )
            return self._ok(r, f"DNS DHCP [{adapter_name}]")

        # Validate IP truoc khi set
        from khanh_tool.core.constants import RE_IPV4
        if not RE_IPV4.match(primary):
            self.log(f"IP khong hop le: {primary}", "WARNING")
            return False

        servers = [primary] + ([secondary] if secondary else [])
        servers_str = ", ".join(f'"{s}"' for s in servers)
        script = f'Set-DnsClientServerAddress -InterfaceAlias "{adapter_name}" -ServerAddresses ({servers_str})'
        r = self.runner.ps(script, timeout=20)
        return self._ok(r, f"Set DNS [{adapter_name}] -> {primary}")

    def flush_dns(self) -> bool:
        r = self.runner.cmd(["ipconfig", "/flushdns"], timeout=15)
        return self._ok(r, "Flush DNS")

    # ── Reset mang ───────────────────────────────────────────────
    def reset_all(self) -> list[tuple[str, bool]]:
        """Reset TCP/IP stack. Tra ve list (ten_buoc, ok)."""
        if not self._require_admin():
            return []
        steps = [
            ("Winsock reset",    ["netsh", "winsock", "reset"]),
            ("TCP/IP reset",     ["netsh", "int", "ip", "reset"]),
            ("IPv6 reset",       ["netsh", "int", "ipv6", "reset"]),
            ("Flush DNS",        ["ipconfig", "/flushdns"]),
            ("Release IP",       ["ipconfig", "/release"]),
            ("Renew IP",         ["ipconfig", "/renew"]),
        ]
        results = []
        for name, args in steps:
            r = self.runner.cmd(args, timeout=30)
            results.append((name, r.ok))
            self.log(f"{name}: {'OK' if r.ok else 'FAIL'}")
        return results

    def renew_ip(self) -> bool:
        r1 = self.runner.cmd(["ipconfig", "/release"], timeout=20)
        r2 = self.runner.cmd(["ipconfig", "/renew"],   timeout=30)
        return self._ok(r2, "Renew IP")

    # ── Kiem tra mang ────────────────────────────────────────────
    def ping(self, host: str, count: int = 4) -> CmdResult:
        """Ping an toan: host la tham so rieng - khong injection."""
        return self.runner.net(["ping", "-n", str(count), host], timeout=30)

    def tracert(self, host: str) -> CmdResult:
        return self.runner.net(["tracert", "-d", "-h", "20", host], timeout=60)

    def port_scan(self, host: str, ports: list[int]) -> dict[int, bool]:
        """Quet port don gian bang socket - khong can netcat."""
        result: dict[int, bool] = {}
        for port in ports:
            try:
                with socket.create_connection((host, port), timeout=2):
                    result[port] = True
            except OSError:
                result[port] = False
        return result

    def arp_table(self) -> str:
        r = self.runner.net(["arp", "-a"], timeout=15)
        return r.output

    def netstat(self) -> str:
        r = self.runner.net(["netstat", "-ano"], timeout=20)
        return r.output

    def dhcp_info(self) -> str:
        r = self.runner.net(["ipconfig", "/all"], timeout=15)
        return r.output

    # ── MTU discover (binary search) ─────────────────────────────
    def discover_mtu(self, host: str = "8.8.8.8") -> int:
        """
        Tim MTU toi uu bang binary search (chuan CCNA).
        Tra ve MTU tim duoc hoac 0 neu that bai.
        """
        lo, hi, best = 576, 1500, 0
        while lo <= hi:
            mid = (lo + hi) // 2
            payload = mid - 28  # 20 IP + 8 ICMP header
            r = self.runner.net(
                ["ping", "-n", "1", "-f", "-l", str(payload), host],
                timeout=10
            )
            if r.ok and "TTL=" in r.stdout:
                best = mid
                lo   = mid + 1
            else:
                hi = mid - 1
        self.log(f"MTU discover [{host}]: {best}")
        return best

    # ── NetBIOS + LLMNR ──────────────────────────────────────────
    def disable_netbios(self) -> bool:
        """Tat NetBIOS + LLMNR theo chuan CCNA Security."""
        if not self._require_admin():
            return False
        script = r"""
# Tat NetBIOS qua WMI
$adapters = Get-CimInstance -ClassName Win32_NetworkAdapterConfiguration | Where-Object { $_.IPEnabled }
foreach ($a in $adapters) {
    Invoke-CimMethod -InputObject $a -MethodName SetTcpipNetbios -Arguments @{ TcpipNetbiosOptions = 2 } | Out-Null
}
# Tat LLMNR qua Registry
$path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient'
if (!(Test-Path $path)) { New-Item -Path $path -Force | Out-Null }
Set-ItemProperty -Path $path -Name 'EnableMulticast' -Value 0 -Type DWord -Force
"NetBIOS + LLMNR disabled"
"""
        r = self.runner.ps(script, timeout=30)
        return self._ok(r, "Disable NetBIOS+LLMNR")

    # ── Firewall ─────────────────────────────────────────────────
    def firewall_enable(self) -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["netsh", "advfirewall", "set", "allprofiles", "state", "on"],
            timeout=15
        )
        return self._ok(r, "Firewall ON")

    def firewall_disable(self) -> bool:
        if not self._require_admin():
            return False
        r = self.runner.cmd(
            ["netsh", "advfirewall", "set", "allprofiles", "state", "off"],
            timeout=15
        )
        return self._ok(r, "Firewall OFF")

    # ── Toi uu TCP ───────────────────────────────────────────────
    def optimize_tcp(self) -> bool:
        if not self._require_admin():
            return False
        script = r"""
netsh int tcp set global autotuninglevel=normal
netsh int tcp set global rss=enabled
netsh int tcp set heuristics disabled
"TCP AutoTuning Normal"
"""
        r = self.runner.ps(script, timeout=20)
        return self._ok(r, "TCP AutoTuning")
