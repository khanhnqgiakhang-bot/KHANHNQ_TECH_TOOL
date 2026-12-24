"""
khanh_tool.services.security_status
Trang thai bao mat (CHI DOC): TPM, Secure Boot, BitLocker, diet virus, tuong lua,
Windows Update va so thiet bi loi driver. Khong bao gio doc/ghi khoa khoi phuc BitLocker.
Khong import tkinter.
"""
from __future__ import annotations

from datetime import datetime

from khanh_tool.core.command_runner import runner

UPDATE_STALE_DAYS = 90

_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$r = @{}; $errors = @{}
function Read-Part($name, [scriptblock]$body) {
    try { $script:r[$name] = & $body } catch { $script:errors[$name] = $_.Exception.Message }
}
Read-Part 'tpm' {
    $t = Get-CimInstance -Namespace root/cimv2/Security/MicrosoftTpm Win32_Tpm
    if ($t) { @{ present = $true; version = "$($t.SpecVersion)".Split(',')[0].Trim(); enabled = $t.IsEnabled_InitialValue } }
    else { @{ present = $false } }
}
Read-Part 'secure_boot' {
    $k = 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State'
    if (Test-Path $k) { "$((Get-ItemProperty $k).UEFISecureBootEnabled)" } else { 'legacy' }
}
Read-Part 'bitlocker' {
    $ns = 'root/cimv2/Security/MicrosoftVolumeEncryption'
    ,@(Get-CimInstance -Namespace $ns Win32_EncryptableVolume | Where-Object DriveLetter | ForEach-Object {
        $lock = ($_ | Invoke-CimMethod -MethodName GetLockStatus).LockStatus
        $conv = ($_ | Invoke-CimMethod -MethodName GetConversionStatus -Arguments @{ PrecisionFactor = [uint32]0 }).ConversionStatus
        $keys = ($_ | Invoke-CimMethod -MethodName GetKeyProtectors -Arguments @{ KeyProtectorType = [uint32]3 }).VolumeKeyProtectorID
        @{ drive = $_.DriveLetter; protection = [int]$_.ProtectionStatus; locked = ($lock -eq 1)
           conversion = $conv; recovery = @($keys | Where-Object { $_ }).Count }
    })
}
Read-Part 'antivirus' {
    ,@(Get-CimInstance -Namespace root/SecurityCenter2 AntiVirusProduct | ForEach-Object {
        @{ name = $_.displayName; state = [int64]$_.productState } })
}
Read-Part 'firewall' {
    ,@(Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {
        @{ name = "$($_.Name)"; on = ([int]$_.Enabled -eq 1) } })
}
Read-Part 'devices' {
    ,@(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode <> 0' |
        Where-Object { $_.ConfigManagerErrorCode -notin 22, 24, 45 } | ForEach-Object {
            @{ name = "$($_.Name)"; code = [int]$_.ConfigManagerErrorCode } })
}
Read-Part 'updates' {
    $fmt = 'yyyy-MM-dd'
    $s = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
    $n = $s.GetTotalHistoryCount()
    # Bo app Store, du lieu nhan dien virus va cong cu quet ma doc hang thang
    $h = @(if ($n) { $s.QueryHistory(0, [Math]::Min($n, 400)) | Where-Object {
        $_.Operation -eq 1 -and $_.Title -and $_.Date.Year -gt 2000 -and
        $_.ClientApplicationID -notlike 'Acquisition*' -and
        $_.Title -notmatch 'KB2267602|KB4052623|KB890830|^9[A-Z0-9]{11}-' } })
    $done = @($h | Where-Object { $_.ResultCode -in 2, 3 })
    $last = @($done | Where-Object { $_.Title -match 'KB\d{6,}' } | ForEach-Object { $_.Date.ToLocalTime() })
    # Get-HotFix cham (hon 10 giay o may cu) nen chi dung khi lich su bi xoa
    if (-not $last.Count) {
        $last = @(Get-HotFix | ForEach-Object { $_.InstalledOn } | Where-Object { $_ })
    }
    $last = $last | Sort-Object -Descending | Select-Object -First 1
    $since = [DateTime]::UtcNow.AddDays(-30)
    $failed = @($h | Where-Object { $_.ResultCode -in 4, 5 -and $_.Date -gt $since } | Group-Object Title |
        ForEach-Object {
            $f = @($_.Group | Sort-Object Date -Descending)[0]
            if (-not @($done | Where-Object { $_.Title -eq $f.Title -and $_.Date -gt $f.Date }).Count) {
                @{ title = $f.Title; code = '0x{0:X8}' -f $f.HResult; count = $_.Count }
            }
        })
    @{ last = $(if ($last) { $last.ToString($fmt) } else { '' }); failed = $failed
       disabled = ((Get-CimInstance Win32_Service -Filter "Name='wuauserv'").StartMode -eq 'Disabled') }
}
$r.errors = $errors
$r | ConvertTo-Json -Depth 4 -Compress
"""


def collect(timeout: int = 60) -> dict | None:
    """Chay tren worker thread. None = khong doc duoc gi."""
    return runner.ps_json(_PS, timeout=timeout)


def av_state(state: int) -> tuple[bool, bool]:
    """(dang bat, chu ky moi) tu productState cua Security Center."""
    return (state >> 12) & 0xF == 1, (state >> 4) & 0xF == 0


def _bitlocker(volumes: list[dict]) -> tuple[str, str, str]:
    parts, encrypted, no_key = [], [], []
    for v in volumes:
        name = v.get("drive") or "?"
        conv = v.get("conversion")
        if v.get("locked"):
            state = "đang khoá"
            encrypted.append(name)
        elif conv is None:
            state = "không rõ"
        elif conv == 0:
            state = "chưa mã hoá"
        else:
            state = {2: "đang mã hoá", 3: "đang giải mã", 4: "mã hoá tạm dừng",
                     5: "giải mã tạm dừng"}.get(conv, "đã mã hoá")
            if conv == 1 and v.get("protection") == 0:
                state = "đã mã hoá, chưa bật bảo vệ"
            encrypted.append(name)
            if not v.get("recovery"):
                no_key.append(name)
        parts.append(f"{name} {state}")
    note = ""
    if encrypted:
        note = "Lưu khoá khôi phục trước khi cài lại Windows, cập nhật BIOS hoặc thay mainboard"
        if no_key:
            note += f". Ổ {', '.join(no_key)} chưa có khoá khôi phục dạng số"
    return "info", "; ".join(parts) or "Không có ổ hỗ trợ", note


def _updates(up: dict, now: datetime) -> tuple[str, str, str]:
    level, notes = "ok", []
    if up.get("last"):
        day = datetime.strptime(up["last"], "%Y-%m-%d")
        days = max(0, (now - day).days)
        value = f"Cập nhật gần nhất {day:%d/%m/%Y} ({days} ngày trước)"
        if days > UPDATE_STALE_DAYS:
            level = "warn"
            notes.append("Đã lâu chưa cập nhật")
    else:
        level, value = "unknown", "Không thấy lịch sử cập nhật"
    failed = up.get("failed") or []
    if failed:
        level = "warn"
        value += f"; {len(failed)} bản cài lỗi trong 30 ngày"
        notes += [f"{f['title']} (mã {f['code']})" for f in failed[:3]]
    if up.get("disabled"):
        notes.append("Dịch vụ Windows Update đang bị tắt")
    return level, value, "; ".join(notes)


def checks(d: dict | None) -> list[dict]:
    d = d or {}
    out: list[dict] = []

    def add(key, title, level, value, note=""):
        out.append({"key": key, "title": title, "level": level, "value": value, "note": note})

    def read(key, title):
        """Gia tri da doc, hoac None sau khi ghi muc 'chua ro'."""
        if d.get(key) is None:
            add(key, title, "unknown", "Không đọc được", (d.get("errors") or {}).get(key, ""))
        return d.get(key)

    tpm = read("tpm", "TPM")
    if tpm is not None:
        if not tpm.get("present"):
            add("tpm", "TPM", "info", "Không thấy TPM", "Có thể đang tắt trong BIOS; Windows 11 yêu cầu TPM 2.0")
        else:
            add("tpm", "TPM", "info", f"TPM {tpm.get('version') or '?'}"
                + (" (đang tắt)" if tpm.get("enabled") is False else ""))

    sb = read("secure_boot", "Secure Boot")
    if sb is not None:
        add("secure_boot", "Secure Boot", "info",
            {"1": "Đang bật", "0": "Đang tắt"}.get(sb, "Không hỗ trợ (máy khởi động kiểu Legacy/BIOS)"))

    vols = read("bitlocker", "BitLocker")
    if vols is not None:
        add("bitlocker", "BitLocker", *_bitlocker(vols))

    avs = read("antivirus", "Diệt virus")
    if avs is not None:
        active = [(a["name"], av_state(int(a.get("state") or 0))[1]) for a in avs
                  if av_state(int(a.get("state") or 0))[0]]
        if not active:
            add("antivirus", "Diệt virus", "bad", "Không có phần mềm nào đang bật",
                ", ".join(a["name"] for a in avs))
        else:
            fresh = any(new for _, new in active)
            add("antivirus", "Diệt virus", "ok" if fresh else "warn",
                ", ".join(n for n, _ in active) + " đang bật",
                "" if fresh else "Dữ liệu nhận diện virus đã cũ, cần cập nhật")

    fw = read("firewall", "Tường lửa")
    if fw is not None:
        names = {"Domain": "Miền", "Private": "Riêng tư", "Public": "Công cộng"}
        off = [names.get(p["name"], p["name"]) for p in fw if not p.get("on")]
        add("firewall", "Tường lửa", "warn" if off else "ok",
            f"Đang tắt: {', '.join(off)}" if off else "Đang bật",
            "Bỏ qua nếu máy dùng tường lửa của hãng khác" if off else "")

    up = read("updates", "Windows Update")
    if up is not None:
        add("updates", "Windows Update", *_updates(up, datetime.now()))

    dev = read("devices", "Thiết bị lỗi driver")
    if dev is not None:
        add("devices", "Thiết bị lỗi driver", "warn" if dev else "ok",
            f"{len(dev)} thiết bị" if dev else "Không có",
            ", ".join(f"{x['name'] or 'Không rõ'} (mã {x['code']})" for x in dev[:4]))
    return out
