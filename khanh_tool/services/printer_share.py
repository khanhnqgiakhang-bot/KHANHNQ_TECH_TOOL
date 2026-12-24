"""
Them may in chia se qua Local Port (\\\\MAY\\MayIn).

Dung khi ket noi truc tiep bi loi 0x00000709/0x0000011b: may tram tu nap driver
va gui lenh in qua SMB, khong di qua RPC cua may chu.
Port ghi thang vao registry vi hop thoai Local Port hay bao "The parameter is incorrect".
"""
from __future__ import annotations

import ctypes
import platform
import re
import winreg
from ctypes import wintypes
from pathlib import Path

PORTS_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Ports"
_HOST_RE = re.compile(r"[A-Za-z0-9._\-]+")
_SHARE_RE = re.compile(r'[^\\/:*?"<>|,\x00-\x1f]+')

NET_ERRORS = {
    5: "Bị từ chối truy cập — mở \\\\MAY-CHU bằng Win+R, đăng nhập và tick 'Remember my credentials'.",
    53: "Không tìm thấy máy chủ — kiểm tra IP/tên máy, mạng Private, File and Printer Sharing.",
    1219: "Đang có phiên đăng nhập khác tới máy chủ — đăng xuất Windows rồi thử lại.",
    1326: "Sai tài khoản/mật khẩu — mở \\\\MAY-CHU bằng Win+R để đăng nhập lại.",
    1327: "Tài khoản bị hạn chế (thường do mật khẩu trống) — đặt mật khẩu cho tài khoản máy chủ.",
    1722: "Máy chủ không phản hồi — kiểm tra máy đã bật và tường lửa.",
}


def parse_host(text: str) -> str:
    """Lay ten/IP may chu tu 'PC', '\\\\PC' hoac '\\\\PC\\MayIn'. ValueError neu sai."""
    host = (text or "").strip().replace("/", "\\").lstrip("\\").split("\\")[0].strip()
    if not _HOST_RE.fullmatch(host):
        raise ValueError("Tên hoặc IP máy chủ không hợp lệ")
    return host


def make_unc(host: str, share: str) -> str:
    share = (share or "").strip()
    if not _SHARE_RE.fullmatch(share):
        raise ValueError("Tên chia sẻ máy in không hợp lệ")
    return f"\\\\{parse_host(host)}\\{share}"


class _ShareInfo1(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("type", wintypes.DWORD), ("remark", wintypes.LPWSTR)]


def list_print_shares(host: str) -> list[str]:
    """Liet ke may in dang chia se tren may chu. OSError kem thong bao neu khong truy cap duoc."""
    api = ctypes.WinDLL("netapi32")
    enum = api.NetShareEnum
    enum.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                     ctypes.POINTER(wintypes.DWORD)]
    enum.restype = wintypes.DWORD
    api.NetApiBufferFree.argtypes = [ctypes.c_void_p]
    buf, read, total, resume = ctypes.c_void_p(), wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    rc = enum("\\\\" + parse_host(host), 1, ctypes.byref(buf), 0xFFFFFFFF,
              ctypes.byref(read), ctypes.byref(total), ctypes.byref(resume))
    try:
        if rc != 0:
            raise OSError(NET_ERRORS.get(rc) or f"{ctypes.FormatError(rc).strip()} (mã {rc})")
        rows = ctypes.cast(buf, ctypes.POINTER(_ShareInfo1))
        # Byte thap cua type: 1 = hang doi in
        return sorted(rows[i].name for i in range(read.value) if rows[i].type & 0xFF == 1)
    finally:
        if buf:
            api.NetApiBufferFree(buf)


def _read_inf(path: Path) -> str:
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _strip_comment(line: str) -> str:
    quoted = False
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == ";" and not quoted:
            return line[:i]
    return line


def inf_models(path: str | Path, machine: str | None = None) -> list[str]:
    """Ten cac may in trong file .inf hop voi kien truc Windows; rong neu khong phai driver may in."""
    arch = {"AMD64": "ntamd64", "ARM64": "ntarm64"}.get((machine or platform.machine()).upper(), "ntx86")
    sections: dict[str, list[tuple[str, str]]] = {}
    cur: list[tuple[str, str]] = []
    text = _read_inf(Path(path))
    if not re.search(r"^\s*class\s*=\s*\"?(printer|%)", text, re.I | re.M):
        return []
    for raw in text.splitlines():
        line = _strip_comment(raw).strip()
        if line.startswith("[") and "]" in line:
            cur = sections.setdefault(line[1:line.index("]")].strip().lower(), [])
        elif "=" in line:
            m = re.match(r'("[^"]*"|[^=]*)=(.*)', line)
            if m:
                cur.append((m.group(1).strip(), m.group(2).strip()))

    strings = {k.lower(): v.strip('"') for k, v in sections.get("strings", [])}

    def _text(value: str) -> str:
        return re.sub(r"%([^%]+)%", lambda m: strings.get(m.group(1).lower(), m.group(0)), value.strip('"')).strip()

    version = {k.lower(): _text(v).lower() for k, v in sections.get("version", [])}
    if version.get("class") != "printer":
        return []
    names = set()
    for _maker, value in sections.get("manufacturer", []):
        base, *decor = [p.strip().lower() for p in value.split(",")]
        wanted = [f"{base}.{d}" for d in decor if d == arch or d.startswith(arch + ".")]
        if arch == "ntx86":
            wanted += [base, f"{base}.nt"]
        for sec in wanted:
            names.update(_text(k) for k, _ in sections.get(sec, []))
    return sorted(n for n in names if n and "%" not in n and not n.startswith("{"))


def scan_driver_folder(folder: str | Path) -> dict[str, str]:
    """Quet thu muc driver da giai nen -> {ten may in: file .inf}."""
    found: dict[str, str] = {}
    for inf in sorted(Path(folder).rglob("*")):
        if inf.suffix.lower() != ".inf":
            continue
        try:
            for name in inf_models(inf):
                found.setdefault(name, str(inf))
        except OSError:
            continue
    return found


def add_local_port(unc: str) -> bool:
    """Ghi Local Port vao registry. True neu vua tao moi (can restart Spooler)."""
    access = winreg.KEY_READ | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PORTS_KEY, 0, access) as key:
        try:
            winreg.QueryValueEx(key, unc)
            return False
        except FileNotFoundError:
            winreg.SetValueEx(key, unc, 0, winreg.REG_SZ, "")
            return True


def _q(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def add_printer_script(unc: str, driver: str, name: str) -> str:
    """Script them may in vao port. Dong cuoi la OK, hoac 'LOI: ...'."""
    return f"""
$ErrorActionPreference = 'Stop'
$port = {_q(unc)}; $drv = {_q(driver)}; $name = {_q(name)}
try {{
  $found = $null
  for ($i = 0; $i -lt 15 -and -not $found; $i++) {{
    if ($i) {{ Start-Sleep -Seconds 1 }}
    $found = Get-PrinterPort -EA SilentlyContinue | Where-Object {{ $_.Name -eq $port }}
  }}
  if (-not $found) {{ throw 'Windows chua nhan port moi' }}
  if (-not (Get-PrinterDriver -EA SilentlyContinue | Where-Object {{ $_.Name -eq $drv }})) {{ Add-PrinterDriver -Name $drv }}
  $old = Get-Printer -EA SilentlyContinue | Where-Object {{ $_.Name -eq $name }}
  if ($old -and $old.PortName -ne $port) {{ throw 'Da co may in khac trung ten nay, hay dat ten khac' }}
  if ($old) {{ Set-Printer -Name $name -DriverName $drv }} else {{ Add-Printer -Name $name -DriverName $drv -PortName $port }}
  try {{
    Get-CimInstance Win32_Printer | Where-Object {{ $_.Name -eq $name }} | Set-CimInstance -Property @{{ EnableBIDI = $false }}
  }} catch {{ 'BIDI: ' + $_.Exception.Message }}
  if (-not (Get-Printer | Where-Object {{ $_.Name -eq $name -and $_.PortName -eq $port }})) {{ throw 'Khong thay may in sau khi them' }}
  'OK'
}} catch {{ 'LOI: ' + $_.Exception.Message }}
"""
