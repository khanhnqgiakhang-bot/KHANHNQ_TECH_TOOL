from __future__ import annotations
# ruff: noqa
# fmt: off
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, os, re, time, hashlib, shutil, tempfile, zlib, webbrowser, json, random, socket, urllib.request, ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable

from khanh_tool.core.constants import C, ITEM_KEYS, IGNORE_USERS, DNS_PRESETS, _RE_IPV4, CHECKLIST_ITEMS, APP_TITLE, APP_VERSION, PHONE
from khanh_tool.core.models import Item, build_items, SESSION, session_record, OptAction
from khanh_tool.core.system import (
    is_admin, is_winpe, sys_drive, fmt_size, get_dir_size,
    safe_path, safe_copy2, classify_error, shorten_path,
)
from khanh_tool.core.command_runner import runner, CmdResult
from khanh_tool.core.system import is_admin as _check_admin

# Compatibility shims for old code
def run_cmd(cmd, timeout=180, _silent=False):
    r = runner.cmd_str(cmd, timeout=timeout)
    return r.returncode, r.output

def run_cmd_safe(args, timeout=60):
    r = runner.cmd(args, timeout=timeout)
    return r.returncode, r.output

def run_cmd_net(cmd, timeout=60):
    args = cmd.split()
    r = runner.net(args, timeout=timeout)
    return r.returncode, r.output

def run_ps(script, timeout=180):
    r = runner.ps(script, timeout=timeout)
    return r.returncode, r.output

def run_ps_or_cmd(ps_script, cmd_fallback, timeout=60):
    r = runner.ps_or_cmd(ps_script, cmd_fallback, timeout=timeout)
    return r.returncode, r.output

def run_cmd_visible(cmd):
    runner.cmd_visible(cmd.split() if isinstance(cmd, str) else cmd)

def run_ps_visible(script):
    runner.ps_visible(script)

def has_winget(refresh=False):
    """Check winget availability using full path resolution."""
    if refresh:
        from khanh_tool.core.command_runner import _WingetLocator
        _WingetLocator.reset()
    return runner.has_winget()

def _get_ps():
    from khanh_tool.core.command_runner import _PsLocator
    return _PsLocator.get()

def with_restore_point(description="KhanhTool"):
    import functools
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if is_admin():
                from khanh_tool.services import system_svc
                system_svc.create_restore_point(description)
            return func(*args, **kwargs)
        return wrapper
    return decorator

def _create_restore_point(description="KhanhTool"):
    from khanh_tool.services import system_svc
    return system_svc.create_restore_point(description)

# Legacy aliases
_classify_error = classify_error  # compat alias
_shorten_path   = shorten_path    # compat alias
safe_copy2      = safe_copy2

from khanh_tool.core.logger import log_event



class NetworkMixin:
    """Mixin — methods được inject vào TechTool."""
    def _net_ipconfig(self):
        def task():
            self.log(self.log_net, "📄 ipconfig /all …")
            _, out = run_cmd("ipconfig /all", timeout=30)
            for line in out.splitlines(): self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_reset(self):
        def task():
            self.log(self.log_net, "🔄 Reset TCP/IP & Winsock …")
            if not is_admin(): self.log(self.log_net, "⚠ Cần Admin!")
            code, out = run_cmd("netsh winsock reset & netsh int ip reset", timeout=120)
            for line in out.splitlines(): self.log(self.log_net, line)
            self.log(self.log_net, "⚠ KHỞI ĐỘNG LẠI máy để có hiệu lực!")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_flush_dns(self):
        def task():
            _, out = run_cmd("ipconfig /flushdns", timeout=30)
            for line in out.splitlines(): self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_arp(self):
        def task():
            self.log(self.log_net, "🗺 ARP Table:")
            _, out = run_cmd_net("arp -a", timeout=30)
            for line in out.splitlines(): self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_netstat(self):
        def task():
            self.log(self.log_net, "🔌 TCP connections:")
            _, out = run_cmd('netstat -ano -p TCP | findstr "ESTABLISHED LISTENING"', timeout=30)
            for line in out.splitlines()[:80]: self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_ping_multi(self):
        hosts_raw = self.net_ping_hosts_var.get().strip()
        if not hosts_raw:
            messagebox.showwarning("Lỗi", "Chưa nhập host!"); return
        hosts = [h.strip() for h in hosts_raw.replace(";", ",").split(",") if h.strip()]

        def ping_one(host: str) -> str:
            """
            [MAINT] Regex locale-independent: tìm số liệu ping trực tiếp
            thay vì phụ thuộc ngôn ngữ hệ thống (EN/VI).
            """
            code, out = run_cmd_net(f"ping {host} -n 2 -w 1500", timeout=15)
            # Tìm packet loss (e.g. "100%" hoặc "0%")
            # chcp 437 → output chuẩn Anh: "(X% loss)", "Average = Xms"
            m_loss = re.search(r"\((\d+)%\s*loss\)", out, re.IGNORECASE)
            m_avg  = re.search(r"Average\s*=\s*(\d+)ms", out, re.IGNORECASE)
            if not m_avg:  # fallback: any trailing "= Xms"
                m_avg = re.search(r"=\s*(\d+)ms", out.splitlines()[-1] if out.splitlines() else "")
            loss   = (m_loss.group(1) + "%") if m_loss else "N/A"
            avg    = (m_avg.group(1)  + "ms") if m_avg  else "N/A"
            ok = "✅" if code == 0 and loss == "0%" else "❌"
            return f"{ok} {host:<28} loss={loss:<6} avg={avg}"

        def task():
            self.log(self.log_net, f"📡 Ping {len(hosts)} host song song …")
            self.log(self.log_net, "─" * 60)
            with ThreadPoolExecutor(max_workers=min(len(hosts), 10)) as ex:
                futs = {ex.submit(ping_one, h): h for h in hosts}
                for fut in as_completed(futs):
                    try:
                        self.log(self.log_net, fut.result())
                    except Exception as e:
                        self.log(self.log_net, f"❌ {futs[fut]}: {e}")
            self.log(self.log_net, "─" * 60)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_tracert(self):
        host = self.tracert_host_var.get().strip()
        if not host:
            messagebox.showwarning("Lỗi", "Chưa nhập host!"); return
        def task():
            self.log(self.log_net, f"🗺 Tracert → {host} …")
            _, out = run_cmd_net(f"tracert -d -h 20 {host}", timeout=60)
            for line in out.splitlines(): self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_refresh_adapters(self):
        def task():
            code, out = run_ps_or_cmd(
                "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name",
                r'powershell -NoProfile -Command "Get-NetAdapter | Where Status -eq Up | Select -Expand Name"',
                timeout=30)
            adapters = [l.strip() for l in out.splitlines() if l.strip()] if code == 0 else []
            def up():
                self.dns_adapter_combo["values"] = adapters
                if adapters and not self.dns_adapter_var.get():
                    self.dns_adapter_var.set(adapters[0])
                self.log(self.log_net, f"✅ {len(adapters)} adapter: {', '.join(adapters)}")
            self.root.after(0, up)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_set_dns(self):
        """
        [SEC/MAINT] Validate IP format trước khi truyền vào netsh/PS.
        Ngăn injection từ IP address giả mạo.
        """
        preset  = self.dns_preset_var.get()
        adapter = self.dns_adapter_var.get().strip()
        if not adapter:
            messagebox.showwarning("Lỗi", "Chưa chọn adapter!"); return
        dns1, dns2 = DNS_PRESETS.get(preset, ("", ""))

        # Validate IP nếu không phải DHCP
        if dns1 and not _RE_IPV4.match(dns1):
            messagebox.showerror("Lỗi", f"IP không hợp lệ: {dns1}"); return
        if dns2 and not _RE_IPV4.match(dns2):
            messagebox.showerror("Lỗi", f"IP không hợp lệ: {dns2}"); return

        if not messagebox.askyesno("Xác nhận",
            f"Đổi DNS [{adapter}] → {preset}?\n"
            f"Primary: {dns1 or 'DHCP'}\nSecondary: {dns2 or 'DHCP'}"): return

        def task():
            if not is_admin(): self.log(self.log_net, "⚠ Cần Admin!")
            if dns1:
                ps     = (f'Set-DnsClientServerAddress -InterfaceAlias "{adapter}" '
                          f'-ServerAddresses ("{dns1}","{dns2}")')
                cmd_fb = (f'netsh interface ip set dns "{adapter}" static {dns1} & '
                          f'netsh interface ip add dns "{adapter}" {dns2} index=2')
            else:
                ps     = f'Set-DnsClientServerAddress -InterfaceAlias "{adapter}" -ResetServerAddresses'
                cmd_fb = f'netsh interface ip set dns "{adapter}" dhcp'
            code, out = run_ps_or_cmd(ps, cmd_fb, timeout=30)
            self.log(self.log_net, out or "(no output)")
            self.log(self.log_net, f"rc={code} | {'✅ Xong' if code == 0 else '❌ Lỗi'}")
            if code == 0:
                run_cmd("ipconfig /flushdns", timeout=30)
                self.log(self.log_net, "⚡ Đã flush DNS sau khi đổi")
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_list_adapters(self):
        def task():
            self.log(self.log_net, "📋 Network Adapters + IP:")
            code, out = run_ps_or_cmd(
                "Get-NetAdapter | Select-Object Name,Status,MacAddress,LinkSpeed | Format-Table -AutoSize | Out-String",
                r'ipconfig /all | findstr /R "adapter Description Physical IPv4"',
                timeout=30)
            for line in out.splitlines():
                if line.strip(): self.log(self.log_net, line)
        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_port_scan(self):
        """
        Port Scanner — kiểm tra các cổng phổ biến trên 1 host mục tiêu.
        Dùng socket.connect_ex với timeout ngắn → không cần quyền Admin.
        Cổng mặc định kiểm tra: 21,22,23,25,53,80,110,135,139,143,
                                  443,445,3306,3389,5900,8080,8443
        """
        host = getattr(self, "_portscan_host_var", tk.StringVar(value="")).get().strip()
        if not host:
            messagebox.showwarning("Port Scanner", "Nhập IP hoặc hostname cần quét!")
            return

        COMMON_PORTS = {
            21:   "FTP",      22:   "SSH",      23:   "Telnet",
            25:   "SMTP",     53:   "DNS",      80:   "HTTP",
            110:  "POP3",     135:  "RPC",      139:  "NetBIOS",
            143:  "IMAP",     443:  "HTTPS",    445:  "SMB",
            3306: "MySQL",    3389: "RDP",      5900: "VNC",
            8080: "HTTP-Alt", 8443: "HTTPS-Alt",
        }

        log_w = self.log_net

        def task():
            import socket
            self.log(log_w, "═" * 52)
            self.log(log_w, f"🔍 Port Scanner → {host}")
            self.log(log_w, f"   Kiểm tra {len(COMMON_PORTS)} cổng phổ biến…")
            log_event(f"Port scan: {host}")

            open_ports  = []
            closed_ports = []

            def check_port(port, svc):
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(1.0)
                    rc = s.connect_ex((host, port))
                    s.close()
                    return rc == 0
                except Exception:
                    return False

            threads_list = []
            results = {}
            import threading as _th

            def _check(p, svc):
                results[p] = check_port(p, svc)

            for port, svc in COMMON_PORTS.items():
                t = _th.Thread(target=_check, args=(port, svc), daemon=True)
                t.start()
                threads_list.append(t)
            for t in threads_list:
                t.join(timeout=3)

            for port, svc in sorted(COMMON_PORTS.items()):
                is_open = results.get(port, False)
                icon = "✅ OPEN  " if is_open else "❌ closed"
                self.log(log_w, f"  {icon}  {port:>5}  {svc}")
                if is_open:
                    open_ports.append(port)
                    log_event(f"Port OPEN: {host}:{port} ({svc})")

            self.log(log_w, "─" * 52)
            self.log(log_w,
                     f"  Kết quả: {len(open_ports)} OPEN | {len(COMMON_PORTS)-len(open_ports)} closed")
            if 3389 in open_ports:
                self.log(log_w, "  💡 RDP (3389) OPEN → có thể kết nối Remote Desktop")
            if 445 in open_ports:
                self.log(log_w, "  💡 SMB (445) OPEN → có thể dùng file share")
            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_dhcp_info(self):
        """
        Hiển thị chi tiết DHCP Lease: IP, Subnet, Gateway, DNS,
        Lease Obtained, Lease Expires — dùng PowerShell Get-NetIPConfiguration.
        """
        log_w = self.log_net

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "📡 DHCP Lease Info — chi tiết thời gian thuê IP")
            ps = r"""
$adapters = Get-NetAdapter | Where-Object {$_.Status -eq 'Up'}
foreach ($a in $adapters) {
    $cfg = Get-NetIPConfiguration -InterfaceIndex $a.InterfaceIndex -EA SilentlyContinue
    $dhcp = Get-NetIPAddress -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -EA SilentlyContinue |
            Where-Object {$_.PrefixOrigin -eq 'Dhcp'}

    Write-Host "─── $($a.Name) ($($a.InterfaceDescription)) ───"
    Write-Host "  Status       : $($a.Status)"
    Write-Host "  MAC          : $($a.MacAddress)"
    if ($cfg.IPv4Address) {
        Write-Host "  IP Address   : $($cfg.IPv4Address.IPAddress)"
        Write-Host "  Prefix Len   : /$($cfg.IPv4Address.PrefixLength)"
    }
    if ($cfg.IPv4DefaultGateway) {
        Write-Host "  Gateway      : $($cfg.IPv4DefaultGateway.NextHop)"
    }
    $dns = ($cfg.DNSServer | Where-Object {$_.AddressFamily -eq 2}).ServerAddresses
    if ($dns) { Write-Host "  DNS Servers  : $($dns -join ', ')" }

    # DHCP lease times from WMI
    $wmi = Get-CimInstance -ClassName Win32_NetworkAdapterConfiguration |
           Where-Object { $_.Description -eq $a.InterfaceDescription -and $_.DHCPEnabled }
    if ($wmi) {
        Write-Host "  DHCP Server  : $($wmi.DHCPServer)"
        if ($wmi.DHCPLeaseObtained) {
            Write-Host "  Lease Obtained: $($wmi.DHCPLeaseObtained)"
        }
        if ($wmi.DHCPLeaseExpires) {
            $exp = $wmi.DHCPLeaseExpires
            $now = Get-Date
            $rem = $exp - $now
            $remStr = if ($rem.TotalHours -gt 0) {
                "{0}h {1}m còn lại" -f [int]$rem.TotalHours, $rem.Minutes
            } else { "ĐÃ HẾT HẠN" }
            Write-Host "  Lease Expires : $exp  ($remStr)"
        }
    } else {
        Write-Host "  DHCP         : Static hoặc không kết nối"
    }
    Write-Host ""
}
"""
            rc, out = run_ps(ps, timeout=30)
            if rc == 127:
                # Fallback: ipconfig /all
                self.log(log_w, "  ⚠ Không có PS → dùng ipconfig /all")
                _, out = run_cmd("ipconfig /all", timeout=15)
            for line in (out or "").splitlines():
                self.log(log_w, f"  {line}" if line.strip() else "")
            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_get_config_wmi(self):
        """
        [NET v5.17] Lấy cấu hình mạng đầy đủ qua WMI/CIM (JSON chuẩn).
        Thay thế parse ipconfig /all — không bị ảnh hưởng bởi locale Windows.
        Hiển thị: IP, Subnet, Gateway, DNS, DHCP Server, MAC, Lease time.
        """
        log_w = self.log_net

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🌐 Cấu hình mạng (WMI/CIM — JSON chuẩn) …")
            ps = r"""
Get-CimInstance -ClassName Win32_NetworkAdapterConfiguration |
  Where-Object { $_.IPEnabled -eq $true } |
  Select-Object Description, MACAddress,
    @{N='IP';        E={ ($_.IPAddress       | Where-Object {$_ -notmatch ':'}) -join ',' }},
    @{N='Subnet';    E={ ($_.IPSubnet         | Select-Object -First 1) }},
    @{N='Gateway';   E={ ($_.DefaultIPGateway | Select-Object -First 1) }},
    @{N='DNS';       E={ ($_.DNSServerSearchOrder -join ', ') }},
    DHCPEnabled, DHCPServer, DHCPLeaseObtained, DHCPLeaseExpires |
  ConvertTo-Json -Depth 2
"""
            rc, out = run_ps(ps, timeout=20)
            if rc == 127 or not (out or "").strip():
                self.log(log_w, "  ⚠ WMI không khả dụng → fallback ipconfig /all")
                _, out2 = run_cmd("ipconfig /all", timeout=15)
                for line in (out2 or "").splitlines():
                    self.log(log_w, f"  {line}")
                self.log(log_w, "═" * 52)
                return

            try:
                import json as _json
                raw = (out or "").strip()
                # CIM trả về object đơn hoặc list
                data = _json.loads(raw)
                if isinstance(data, dict):
                    data = [data]
                for adapter in data:
                    desc = adapter.get("Description", "?")
                    self.log(log_w, f"  ── {desc}")
                    self.log(log_w, f"     MAC     : {adapter.get('MACAddress','?')}")
                    self.log(log_w, f"     IP      : {adapter.get('IP','?')}")
                    self.log(log_w, f"     Subnet  : {adapter.get('Subnet','?')}")
                    self.log(log_w, f"     Gateway : {adapter.get('Gateway','?')}")
                    self.log(log_w, f"     DNS     : {adapter.get('DNS','?')}")
                    dhcp_en = adapter.get("DHCPEnabled", False)
                    self.log(log_w, f"     DHCP    : {'Bật' if dhcp_en else 'Tắt (Static)'}")
                    if dhcp_en:
                        self.log(log_w,
                            f"     DHCP Srv: {adapter.get('DHCPServer','?')}")
                        self.log(log_w,
                            f"     Obtained: {adapter.get('DHCPLeaseObtained','?')}")
                        self.log(log_w,
                            f"     Expires : {adapter.get('DHCPLeaseExpires','?')}")
                    self.log(log_w, "")
            except Exception as e:
                self.log(log_w, f"  ⚠ Parse JSON lỗi: {e} — raw output:")
                for line in (out or "").splitlines():
                    self.log(log_w, f"  {line}")
            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_mtu_discover(self):
        """
        [NET v5.17] Binary search tìm MTU tối ưu theo chuẩn CCNA/PMTUD.
        Ping với DF bit set (-f) và payload tăng dần → tìm MTU path thực tế.
        MTU sai gây: kết nối VPN lỗi, web chậm, TCP RST bất thường.
        """
        log_w = self.log_net
        target = "8.8.8.8"  # Google DNS — luôn phản hồi

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, f"🔍 MTU Path Discovery → {target} …")
            self.log(log_w, "  (Ping với DF bit, binary search 576–1500 bytes)")

            low, high = 576, 1500
            best_mtu  = low

            while low <= high:
                mid     = (low + high) // 2
                payload = mid - 28  # IP header(20) + ICMP header(8) = 28 bytes

                # ping -f: Don't Fragment, -l: payload size, -n 2: 2 lần
                rc, out = run_cmd_net(
                    f"ping -f -l {payload} -n 2 -w 1000 {target}",
                    timeout=8)
                # Thành công khi TTL xuất hiện trong output
                success = rc == 0 and "TTL" in (out or "").upper()

                icon = "✅" if success else "❌"
                self.log(log_w, f"  {icon} MTU {mid:4d}B (payload {payload}B)")

                if success:
                    best_mtu = mid
                    low = mid + 1
                else:
                    high = mid - 1

            self.log(log_w, "")
            self.log(log_w, f"  🎯 MTU tối ưu phát hiện được: {best_mtu} bytes")

            # So sánh với MTU thực tế của adapter đang UP
            rc2, curr_out = run_ps(
                r"(Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | "
                r"Select-Object Name,MtuSize | Format-Table -AutoSize | Out-String)",
                timeout=10)
            if rc2 == 0 and curr_out:
                self.log(log_w, "")
                self.log(log_w, "  📋 MTU hiện tại của adapter:")
                for line in curr_out.strip().splitlines():
                    self.log(log_w, f"     {line}")

            self.log(log_w, "")
            if best_mtu < 1500:
                self.log(log_w,
                    f"  ⚠ MTU < 1500 — mạng có giới hạn (PPPoE/VPN/Tunnel)")
                self.log(log_w,
                    f"  💡 Để set MTU={best_mtu} (chạy Admin PS):")
                self.log(log_w,
                    f'     Get-NetAdapter | Where Status -eq Up | '
                    f'Set-NetIPInterface -NlMtuBytes {best_mtu}')
            else:
                self.log(log_w, "  ✅ MTU 1500 — Ethernet chuẩn, không bị giới hạn.")
            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    def _net_disable_netbios(self):
        """
        [NET v5.17] Tắt NetBIOS over TCP/IP + LLMNR theo chuẩn CCNA Security.
        NetBIOS mặc định bật — gây broadcast overhead và rủi ro LLMNR poisoning.
        Yêu cầu Admin để ghi WMI + HKLM registry.
        """
        log_w = self.log_net
        if not is_admin():
            messagebox.showwarning(
                "Cần quyền Admin",
                "Tắt NetBIOS yêu cầu quyền Administrator!")
            return
        if not messagebox.askyesno(
            "Xác nhận tắt NetBIOS + LLMNR",
            "Sẽ tắt NetBIOS over TCP/IP và LLMNR trên tất cả adapter.\n\n"
            "✅ Lợi ích: Giảm broadcast LAN, tăng bảo mật (CCNA Security)\n"
            "⚠ Lưu ý: Tên máy NetBIOS sẽ không dùng được trên mạng cũ\n\n"
            "Tiếp tục?"):
            return

        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, "🔒 Tắt NetBIOS + LLMNR (CCNA Security hardening) …")

            ps = r"""
# Method 1: WMI — hiệu lực ngay, không cần reboot
$adapters = Get-CimInstance -ClassName Win32_NetworkAdapterConfiguration -Filter 'IPEnabled = True'
$ok = 0; $fail = 0
foreach ($a in $adapters) {
    $r = Invoke-CimMethod -InputObject $a -MethodName SetTcpipNetbios `
         -Arguments @{TcpipNetbiosOptions=2}  # 0=Default, 1=Enable, 2=Disable
    if ($r.ReturnValue -eq 0) { $ok++ } else { $fail++ }
    Write-Output "  WMI $($a.Description): rc=$($r.ReturnValue)"
}
Write-Output "WMI_RESULT: $ok OK / $fail FAIL"

# Method 2: Registry — persistent sau driver reinstall
$regBase = 'HKLM:\SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces'
$regCount = 0
if (Test-Path $regBase) {
    Get-ChildItem $regBase | ForEach-Object {
        Set-ItemProperty -Path $_.PSPath -Name NetbiosOptions -Value 2 -Force -EA SilentlyContinue
        $regCount++
    }
}
Write-Output "REG_COUNT: $regCount interfaces updated"

# Tắt LLMNR (Link-Local Multicast Name Resolution — CCNA vuln)
$llmnrPath = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient'
if (-not (Test-Path $llmnrPath)) { New-Item -Path $llmnrPath -Force | Out-Null }
Set-ItemProperty -Path $llmnrPath -Name EnableMulticast -Value 0 -Force
Write-Output "LLMNR_DISABLED"

Write-Output "DONE"
"""
            rc, out = run_ps(ps, timeout=30)
            for line in (out or "").splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if "OK" in stripped or "DONE" in stripped:
                    self.log(log_w, f"  ✅ {stripped}")
                elif "FAIL" in stripped or "fail" in stripped.lower():
                    self.log(log_w, f"  ❌ {stripped}")
                else:
                    self.log(log_w, f"  {stripped}")
            if rc == 0:
                self.log(log_w, "")
                self.log(log_w, "  ✅ NetBIOS + LLMNR đã tắt.")
                self.log(log_w, "  ℹ Hiệu lực ngay — không cần reboot.")
            else:
                self.log(log_w, f"  ⚠ PS rc={rc} — kiểm tra log bên trên.")
            log_event(f"NetBIOS+LLMNR disable rc={rc}", "INFO")
            session_record("security", "Tắt NetBIOS + LLMNR (CCNA hardening)",
                           "success" if rc == 0 else "warning",
                           f"rc={rc}")
            self.log(log_w, "═" * 52)

        if hasattr(self, "tq"):
            self.tq.submit("general", task)
        else:
            threading.Thread(target=task, daemon=True).start()

    # ─────────────────── HEALTH ──────────────────────────────────

