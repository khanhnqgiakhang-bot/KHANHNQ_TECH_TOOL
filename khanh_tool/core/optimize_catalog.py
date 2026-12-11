from __future__ import annotations

from khanh_tool.core.system import is_admin
from khanh_tool.core.command_runner import runner as _runner, _PsLocator

def _get_ps():
    return _PsLocator.get()

def run_cmd(cmd, timeout=180, _silent=False):
    r = _runner.cmd_str(cmd, timeout=timeout)
    return r.returncode, r.output

def run_ps(script, timeout=180):
    r = _runner.ps(script, timeout=timeout)
    return r.returncode, r.output
from khanh_tool.core.models import OptAction, CmdAction, PsAction
from pathlib import Path


def optimize_catalog() -> list[OptAction]:
    """
    36 action tối ưu — action nào đảo ngược được thì có undo_cmd/undo_script; mục xóa dữ liệu/sửa chữa thì không (nút Hoàn tác ẩn).
    Phân nhóm: 🧹 Dọn dẹp | ⚡ Hiệu năng | 🛡 Privacy | 🔧 Dịch vụ
               🗑 Debloat | 🛠 Sửa hệ thống | 🌐 Mạng
    """

    # ── Feasibility helpers ──────────────────────────────────────
    def _need_admin(log_fn):
        ok = is_admin()
        return ok, ("" if ok else "Cần quyền Administrator")

    def _need_ps(log_fn):
        ok = bool(_get_ps())
        return ok, ("" if ok else "PowerShell không tìm thấy")

    def _svc_exists(svc_name):
        def _check(log_fn):
            rc, _ = run_cmd(f"sc query {svc_name}", timeout=5)
            return rc == 0, ("" if rc == 0 else f"Service '{svc_name}' không tồn tại")
        return _check

    def _path_exists(path_str):
        def _check(log_fn):
            ok = Path(path_str).exists()
            return ok, ("" if ok else f"Không tìm thấy: {path_str}")
        return _check

    def _win11_check(log_fn):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
                build = int(winreg.QueryValueEx(k, "CurrentBuildNumber")[0])
            ok = build >= 22000
            return ok, ("" if ok else f"Chỉ Win11 (build>=22000). Hiện tại: {build}")
        except Exception as e:
            return False, str(e)

    def _admin_and_svc(svc_name):
        def _check(log_fn):
            ok_a, msg_a = _need_admin(log_fn)
            if not ok_a:
                return False, msg_a
            return _svc_exists(svc_name)(log_fn)
        return _check

    def _admin_only(log_fn): return _need_admin(log_fn)
    def _no_check(log_fn):   return True, ""

    return [

        # ─── 🧹 DỌN DẸP ──────────────────────────────────────

        CmdAction("cleanup_temp",
                  "🧹 Dọn %TEMP% + Windows\\Temp",
                  "Xóa file tạm của người dùng và hệ thống.",
                  r'cmd /c del /q /f /s "%TEMP%\*" 2>nul & del /q /f /s "C:\Windows\Temp\*" 2>nul',
                  requires_admin=True, timeout=120,
                  category="🧹 Dọn dẹp", risk="safe", estimated_time="< 2 phút",
                  feasibility_check=_admin_only),

        PsAction("cleanup_prefetch",
                 "🧹 Dọn Prefetch cũ (> 30 ngày)",
                 "Xóa file .pf cũ trong C:\\Windows\\Prefetch.",
                 script=r"""
$cutoff = (Get-Date).AddDays(-30)
$del = 0
Get-ChildItem "C:\Windows\Prefetch" -Filter "*.pf" -EA SilentlyContinue |
  Where-Object { $_.LastWriteTime -lt $cutoff } |
  ForEach-Object { Remove-Item $_.FullName -Force -EA SilentlyContinue; $del++ }
"Da xoa $del file Prefetch cu hon 30 ngay"
""",
                 cmd_fallback=r'del /q /f "C:\Windows\Prefetch\*.pf" 2>nul',
                 requires_admin=True, timeout=60,
                 category="🧹 Dọn dẹp", risk="safe", estimated_time="< 1 phút",
                 feasibility_check=_path_exists(r"C:\Windows\Prefetch")),

        CmdAction("cleanup_downloads_tmp",
                  "🧹 Xóa file .tmp trong Downloads",
                  "Xóa *.tmp, *.crdownload trong thư mục Downloads.",
                  r'cmd /c del /q /f "%USERPROFILE%\Downloads\*.tmp" "%USERPROFILE%\Downloads\*.crdownload" 2>nul',
                  requires_admin=False, timeout=30,
                  category="🧹 Dọn dẹp", risk="safe", estimated_time="< 30 giây",
                  feasibility_check=_no_check),

        CmdAction("dism_cleanup",
                  "🧽 DISM Cleanup Component Store",
                  "Thu hồi không gian WinSxS — giải phóng 1-5 GB.",
                  "dism /online /cleanup-image /startcomponentcleanup /resetbase",
                  requires_admin=True, timeout=2700,
                  category="🧹 Dọn dẹp", risk="warn", estimated_time="15-45 phút",
                  feasibility_check=_admin_only),

        PsAction("cleanup_event_logs",
                 "🧹 Xóa Event Logs",
                 "Xóa Application, System logs — giữ Security log.",
                 script=r"""
$cleared = 0
Get-WinEvent -ListLog * -EA SilentlyContinue |
  Where-Object { $_.LogName -notmatch 'Security' -and $_.RecordCount -gt 0 } |
  ForEach-Object {
    try { [System.Diagnostics.Eventing.Reader.EventLogSession]::GlobalSession.ClearLog($_.LogName); $cleared++ }
    catch {}
  }
"Da xoa $cleared event logs"
""",
                 cmd_fallback=r'wevtutil el | findstr /v Security | for /f %L in (more) do wevtutil cl %L 2>nul',
                 requires_admin=True, timeout=60,
                 category="🧹 Dọn dẹp", risk="safe", estimated_time="< 1 phút",
                 feasibility_check=_admin_only),

        PsAction("cleanup_thumbnail_cache",
                 "🧹 Xóa Thumbnail Cache",
                 "Xóa cache ảnh thu nhỏ — Windows tự tạo lại.",
                 script=r"""
Stop-Process -Name explorer -Force -EA SilentlyContinue
$path = "$env:LOCALAPPDATA\Microsoft\Windows\Explorer"
Remove-Item "$path\thumbcache_*.db" -Force -EA SilentlyContinue
Start-Process explorer
"Thumbnail cache da xoa - se tu rebuild"
""",
                 requires_admin=False, timeout=30,
                 category="🧹 Dọn dẹp", risk="safe", estimated_time="< 30 giây",
                 feasibility_check=_need_ps),

        PsAction("cleanup_font_cache",
                 "🧹 Rebuild Font Cache",
                 "Dừng FontCache, xóa cache cũ, khởi động lại.",
                 script=r"""
Stop-Service FontCache -Force -EA SilentlyContinue
$paths = @(
    "$env:windir\ServiceProfiles\LocalService\AppData\Local\FontCache",
    "$env:LOCALAPPDATA\Microsoft\Windows\FontCache"
)
foreach($p in $paths){ Remove-Item "$p\*" -Force -Recurse -EA SilentlyContinue }
Start-Service FontCache -EA SilentlyContinue
"Font Cache rebuild xong"
""",
                 requires_admin=True, timeout=30,
                 category="🧹 Dọn dẹp", risk="safe", estimated_time="< 30 giây",
                 feasibility_check=_admin_only),

        # ─── ⚡ HIỆU NĂNG ─────────────────────────────────────

        CmdAction("ultimate_perf",
                  "🚀 Tạo Ultimate Performance plan",
                  "Thêm gói power plan hiệu năng cao nhất.",
                  "powercfg -duplicatescheme e9a42b02-d5df-448d-aa00-03f14749eb61",
                  requires_admin=False, timeout=30,
                  category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                  feasibility_check=_no_check,
                  undo_script=r"""
$guid = (powercfg /L | Select-String "e9a42b02").ToString().Trim().Split()[3]
if($guid){ powercfg /delete $guid; "Ultimate Performance plan da xoa" }
powercfg /S 381b4222-f694-41f0-9685-ff5bb260df2e
"Chuyen ve Balanced plan"
"""),

        CmdAction("set_high_perf",
                  "⚡ Áp dụng Ultimate/High Performance plan",
                  "Chuyển sang Ultimate Performance hoặc High.",
                  (r'powershell -NoProfile -Command "'
                   r'$p=(powercfg /L);'
                   r'if($p -match \"e9a42b02\"){powercfg /S e9a42b02-d5df-448d-aa00-03f14749eb61}'
                   r'elseif($p -match \"8c5e7fda\"){powercfg /S 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c}'
                   r'else{Write-Host \"Khong tim thay plan\"}"'),
                  requires_admin=False, timeout=30,
                  category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                  feasibility_check=_no_check,
                  undo_cmd="powercfg /S 381b4222-f694-41f0-9685-ff5bb260df2e"),

        CmdAction("disable_hibernate",
                  "💤 Tắt Hibernate",
                  "Xóa hiberfil.sys — tiết kiệm vài GB.",
                  "powercfg -h off",
                  requires_admin=True, timeout=30,
                  category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                  feasibility_check=_admin_only,
                  undo_cmd="powercfg -h on"),

        CmdAction("disable_fast_startup",
                  "🔌 Tắt Fast Startup",
                  "Fast Startup đôi khi gây lỗi driver/mạng/dual-boot.",
                  r'reg add "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power" /v HiberbootEnabled /t REG_DWORD /d 0 /f',
                  requires_admin=True, timeout=15,
                  category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                  feasibility_check=_admin_only,
                  undo_cmd=r'reg add "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power" /v HiberbootEnabled /t REG_DWORD /d 1 /f'),

        CmdAction("ntfs_last_access",
                  "🗂 Tắt NTFS Last Access Timestamp",
                  "Giảm ghi disk I/O không cần thiết.",
                  "fsutil behavior set disablelastaccess 1",
                  requires_admin=True, timeout=10,
                  category="⚡ Hiệu năng", risk="safe", estimated_time="< 5 giây",
                  feasibility_check=_admin_only,
                  undo_cmd="fsutil behavior set disablelastaccess 0"),

        PsAction("visual_best_perf",
                 "🎨 Visual Effects → Best Performance",
                 "Tắt animations, shadows, fade để tăng tốc UI.",
                 script=r"""
Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' `
    -Name VisualFXSetting -Value 2 -Type DWord -Force -EA SilentlyContinue
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name 'DragFullWindows' -Value '0' -EA SilentlyContinue
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name 'MenuShowDelay'   -Value '0' -EA SilentlyContinue
"Visual Effects Best Performance"
""",
                 cmd_fallback=r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects" /v VisualFXSetting /t REG_DWORD /d 2 /f',
                 requires_admin=False, timeout=15,
                 category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_no_check,
                 undo_cmd=r'reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects" /v VisualFXSetting /t REG_DWORD /d 0 /f',
                 undo_script=r"""
Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' -Name VisualFXSetting -Value 0 -Type DWord -Force -EA SilentlyContinue
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name 'DragFullWindows' -Value '1' -EA SilentlyContinue
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name 'MenuShowDelay'   -Value '400' -EA SilentlyContinue
"Visual Effects Let Windows choose (mac dinh)"
"""),

        PsAction("timer_resolution",
                 "⏱ Tăng độ phân giải Timer (1ms)",
                 "Giảm input lag — tốt cho gaming/audio.",
                 script=r"""
bcdedit /set useplatformtick yes 2>$null
bcdedit /set disabledynamictick yes 2>$null
"Timer 1ms (can restart)"
""",
                 cmd_fallback=r'bcdedit /set useplatformtick yes',
                 requires_admin=True, timeout=15,
                 category="⚡ Hiệu năng", risk="warn", estimated_time="< 10 giây",
                 feasibility_check=_admin_only,
                 undo_script=r"""
bcdedit /deletevalue useplatformtick 2>$null
bcdedit /deletevalue disabledynamictick 2>$null
"Timer mac dinh Windows (Dynamic Tick)"
""",
                 undo_fallback=r'bcdedit /deletevalue useplatformtick'),

        PsAction("disable_search_indexing",
                 "🔍 Tắt Windows Search Indexing",
                 "Giảm disk I/O background.",
                 script=r"""
Stop-Service WSearch -Force -EA SilentlyContinue
Set-Service WSearch -StartupType Disabled -EA SilentlyContinue
"WSearch Disabled"
""",
                 cmd_fallback=r'sc stop WSearch & sc config WSearch start= disabled',
                 requires_admin=True, timeout=15,
                 category="⚡ Hiệu năng", risk="warn", estimated_time="< 10 giây",
                 feasibility_check=_admin_and_svc("WSearch"),
                 undo_script=r"""
Set-Service WSearch -StartupType Automatic -EA SilentlyContinue
Start-Service WSearch -EA SilentlyContinue
"WSearch Automatic + Started"
""",
                 undo_fallback=r'sc config WSearch start= auto & sc start WSearch'),

        PsAction("page_file_auto",
                 "📄 Page File → Tự động quản lý",
                 "Để Windows tự điều chỉnh Page File.",
                 script=r"""
# Get-CimInstance thay Get-WmiObject (tương thích Win11 24H2+)
$cs = Get-CimInstance -ClassName Win32_ComputerSystem
Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $True }
"Page File Auto managed"
""",
                 requires_admin=True, timeout=20,
                 category="⚡ Hiệu năng", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_admin_only,
                 undo_script=r"""
$cs = Get-CimInstance -ClassName Win32_ComputerSystem
Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $False }
"Page File Manual (vao System Properties de dat lai)"
"""),

        # ─── 🛡 PRIVACY ──────────────────────────────────────

        CmdAction("disable_telemetry",
                  "🛡 Tắt Telemetry + DiagTrack",
                  "AllowTelemetry=0 — dừng gửi dữ liệu chẩn đoán.",
                  r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /v AllowTelemetry /t REG_DWORD /d 0 /f',
                  requires_admin=True, timeout=15,
                  category="🛡 Privacy", risk="safe", estimated_time="< 10 giây",
                  feasibility_check=_admin_only,
                  undo_cmd=r'reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /v AllowTelemetry /f'),

        PsAction("disable_diagtrack_svc",
                 "🔌 Dừng + Disable DiagTrack",
                 "Ngừng Connected User Experiences and Telemetry.",
                 script=r"""
Stop-Service DiagTrack -Force -EA SilentlyContinue
Set-Service DiagTrack -StartupType Disabled -EA SilentlyContinue
"DiagTrack Disabled"
""",
                 cmd_fallback=r'sc stop DiagTrack & sc config DiagTrack start= disabled',
                 requires_admin=True, timeout=15,
                 category="🛡 Privacy", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_admin_and_svc("DiagTrack"),
                 undo_script=r"""
Set-Service DiagTrack -StartupType Automatic -EA SilentlyContinue
Start-Service DiagTrack -EA SilentlyContinue
"DiagTrack Automatic + Started"
""",
                 undo_fallback=r'sc config DiagTrack start= auto & sc start DiagTrack'),

        CmdAction("disable_adid",
                  "🆔 Tắt Advertising ID",
                  "Tắt theo dõi quảng cáo của Microsoft.",
                  r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AdvertisingInfo" /v Enabled /t REG_DWORD /d 0 /f',
                  requires_admin=False, timeout=10,
                  category="🛡 Privacy", risk="safe", estimated_time="< 5 giây",
                  feasibility_check=_no_check,
                  undo_cmd=r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AdvertisingInfo" /v Enabled /t REG_DWORD /d 1 /f'),

        CmdAction("disable_bing_search",
                  "🔍 Tắt Bing trong Start Search",
                  "Start Menu chỉ tìm kiếm local.",
                  r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v BingSearchEnabled /t REG_DWORD /d 0 /f',
                  requires_admin=False, timeout=10,
                  category="🛡 Privacy", risk="safe", estimated_time="< 5 giây",
                  feasibility_check=_no_check,
                  undo_cmd=r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v BingSearchEnabled /t REG_DWORD /d 1 /f'),

        PsAction("disable_recall_ai",
                 "🤖 Tắt Windows Recall AI (Win11 24H2+)",
                 "Tắt chụp màn hình liên tục của Recall AI.",
                 script=r"""
Disable-WindowsOptionalFeature -Online -FeatureName "Recall" -NoRestart -EA SilentlyContinue 2>$null
reg add "HKCU\SOFTWARE\Policies\Microsoft\Windows\WindowsAI" /v DisableAIDataAnalysis /t REG_DWORD /d 1 /f 2>$null
"Recall AI Disabled"
""",
                 cmd_fallback=r'reg add "HKCU\SOFTWARE\Policies\Microsoft\Windows\WindowsAI" /v DisableAIDataAnalysis /t REG_DWORD /d 1 /f',
                 requires_admin=True, timeout=30,
                 category="🛡 Privacy", risk="safe", estimated_time="< 30 giây",
                 feasibility_check=_win11_check,
                 undo_script=r"""
Enable-WindowsOptionalFeature -Online -FeatureName "Recall" -NoRestart -EA SilentlyContinue 2>$null
reg delete "HKCU\SOFTWARE\Policies\Microsoft\Windows\WindowsAI" /v DisableAIDataAnalysis /f 2>$null
"Recall AI Enabled"
""",
                 undo_fallback=r'reg delete "HKCU\SOFTWARE\Policies\Microsoft\Windows\WindowsAI" /v DisableAIDataAnalysis /f'),

        CmdAction("disable_activity_history",
                  "📜 Tắt Activity History / Timeline",
                  "Dừng Windows lưu lịch sử hoạt động.",
                  r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v EnableActivityFeed /t REG_DWORD /d 0 /f',
                  requires_admin=True, timeout=10,
                  category="🛡 Privacy", risk="safe", estimated_time="< 5 giây",
                  feasibility_check=_admin_only,
                  undo_cmd=r'reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v EnableActivityFeed /f'),

        # ─── 🔧 DỊCH VỤ ─────────────────────────────────────

        PsAction("disable_xbox_services",
                 "🎮 Disable Xbox Services",
                 "Tắt XblGameSave, XblAuthManager, XboxNetApiSvc.",
                 script=r"""
$svcs = @('XblGameSave','XblAuthManager','XboxNetApiSvc','XboxGipSvc')
$cnt = 0
foreach($s in $svcs){
    if(Get-Service $s -EA SilentlyContinue){ Stop-Service $s -Force -EA SilentlyContinue; Set-Service $s -StartupType Disabled -EA SilentlyContinue; $cnt++ }
}
"Xbox services: $cnt tat"
""",
                 requires_admin=True, timeout=30,
                 category="🔧 Dịch vụ", risk="safe", estimated_time="< 30 giây",
                 feasibility_check=_admin_and_svc("XblGameSave"),
                 undo_script=r"""
$svcs = @('XblGameSave','XblAuthManager','XboxNetApiSvc','XboxGipSvc')
foreach($s in $svcs){
    if(Get-Service $s -EA SilentlyContinue){ Set-Service $s -StartupType Manual -EA SilentlyContinue; Start-Service $s -EA SilentlyContinue }
}
"Xbox services bat lai (Manual)"
"""),

        PsAction("disable_fax",
                 "📠 Disable Fax Service",
                 "Tắt dịch vụ Fax.",
                 script=r"""
if(Get-Service Fax -EA SilentlyContinue){ Stop-Service Fax -Force -EA SilentlyContinue; Set-Service Fax -StartupType Disabled; "Fax Disabled" }
else { "Fax khong ton tai" }
""",
                 cmd_fallback=r'sc stop Fax & sc config Fax start= disabled',
                 requires_admin=True, timeout=15,
                 category="🔧 Dịch vụ", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_admin_and_svc("Fax"),
                 undo_script=r"""
if(Get-Service Fax -EA SilentlyContinue){ Set-Service Fax -StartupType Manual -EA SilentlyContinue; "Fax Manual" }
""",
                 undo_fallback=r'sc config Fax start= demand'),

        PsAction("disable_sysmain",
                 "🧠 Tắt SysMain (Superfetch)",
                 "Tắt Superfetch — HDD: nên tắt. SSD: ít cần.",
                 script=r"""
Stop-Service SysMain -Force -EA SilentlyContinue
Set-Service  SysMain -StartupType Disabled -EA SilentlyContinue
"SysMain Disabled"
""",
                 cmd_fallback=r'sc stop SysMain & sc config SysMain start= disabled',
                 requires_admin=True, timeout=15,
                 category="🔧 Dịch vụ", risk="warn", estimated_time="< 10 giây",
                 feasibility_check=_admin_and_svc("SysMain"),
                 undo_script=r"""
Set-Service SysMain -StartupType Automatic -EA SilentlyContinue
Start-Service SysMain -EA SilentlyContinue
"SysMain Automatic + Started"
""",
                 undo_fallback=r'sc config SysMain start= auto & sc start SysMain'),

        PsAction("disable_print_spooler",
                 "🖨 Tắt Print Spooler",
                 "Tắt nếu không dùng máy in — tắt vector PrintNightmare.",
                 script=r"""
Stop-Service Spooler -Force -EA SilentlyContinue
Set-Service  Spooler -StartupType Disabled -EA SilentlyContinue
"Print Spooler Disabled"
""",
                 cmd_fallback=r'sc stop Spooler & sc config Spooler start= disabled',
                 requires_admin=True, timeout=15,
                 category="🔧 Dịch vụ", risk="warn", estimated_time="< 10 giây",
                 feasibility_check=_admin_and_svc("Spooler"),
                 undo_script=r"""
Set-Service Spooler -StartupType Automatic -EA SilentlyContinue
Start-Service Spooler -EA SilentlyContinue
"Print Spooler Automatic + Started"
""",
                 undo_fallback=r'sc config Spooler start= auto & sc start Spooler'),

        # ─── 🗑 DEBLOAT ──────────────────────────────────────

        PsAction("debloat_light",
                 "🗑 Debloat nhẹ — gỡ app rác",
                 "Gỡ 3D Builder, Skype, News, MixedReality, Zune...",
                 script=r"""
$pkgs = @('*3dbuilder*','*skypeapp*','*bingnews*','*officehub*',
          '*gethelp*','*getstarted*','*MixedReality*',
          '*ZuneMusic*','*ZuneVideo*','*YourPhone*',
          '*WindowsMaps*','*solitaire*','*bingweather*')
$removed = 0
foreach($p in $pkgs){
    $app = Get-AppxPackage -Name $p -AllUsers -EA SilentlyContinue
    if($app){ $app | Remove-AppxPackage -EA SilentlyContinue; $removed++ }
}
"Debloat: da go $removed app"
""",
                 cmd_fallback="echo Debloat yeu cau PowerShell",
                 requires_admin=True, timeout=180,
                 category="🗑 Debloat", risk="warn", estimated_time="1-3 phút",
                 feasibility_check=_need_ps,
                 undo_script=r"""
Write-Output "Cai lai tu Microsoft Store hoac winget:"
Write-Output "  winget install 9WZDNCRFJ3TJ  # Skype"
Write-Output "  winget install 9NBLGGH4R315  # News"
Write-Output "Khong the tu dong cai lai tat ca."
"""),

        PsAction("debloat_onedrive",
                 "☁ Gỡ OneDrive",
                 "Uninstall OneDrive — dữ liệu local không bị xóa.",
                 script=r"""
taskkill /f /im OneDrive.exe 2>$null
$paths = @(
    "$env:SystemRoot\System32\OneDriveSetup.exe",
    "$env:SystemRoot\SysWOW64\OneDriveSetup.exe",
    "$env:LOCALAPPDATA\Microsoft\OneDrive\OneDriveSetup.exe"
)
foreach($p in $paths){
    if(Test-Path $p){ Start-Process $p "/uninstall /allusers" -Wait; "OneDrive Uninstalled"; break }
}
""",
                 requires_admin=True, timeout=120,
                 category="🗑 Debloat", risk="warn", estimated_time="< 2 phút",
                 feasibility_check=_need_ps,
                 undo_script=r"""
$url = "https://go.microsoft.com/fwlink/p/?LinkId=248256"
$tmp = "$env:TEMP\OneDriveSetup.exe"
try {
    Invoke-WebRequest $url -OutFile $tmp -UseBasicParsing -TimeoutSec 60
    Start-Process $tmp -Wait
    "OneDrive cai lai xong"
} catch { "Khong tai duoc. URL thu cong: $url" }
"""),

        PsAction("disable_cortana",
                 "🤖 Tắt Cortana",
                 "Disable Cortana qua Group Policy.",
                 script=r"""
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search" /v AllowCortana /t REG_DWORD /d 0 /f 2>$null
reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v CortanaEnabled /t REG_DWORD /d 0 /f 2>$null
"Cortana Disabled"
""",
                 cmd_fallback=r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search" /v AllowCortana /t REG_DWORD /d 0 /f',
                 requires_admin=True, timeout=15,
                 category="🗑 Debloat", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_admin_only,
                 undo_cmd=(r'reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search" /v AllowCortana /f & '
                           r'reg add "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Search" /v CortanaEnabled /t REG_DWORD /d 1 /f')),

        # ─── 🛠 SỬA HỆ THỐNG ────────────────────────────────

        CmdAction("sfc_scan",
                  "🔍 SFC /scannow",
                  "Quét và sửa file Windows bị hỏng.",
                  "sfc /scannow",
                  requires_admin=True, timeout=1200,
                  category="🛠 Sửa hệ thống", risk="safe", estimated_time="5-20 phút",
                  feasibility_check=_admin_only),

        CmdAction("dism_restore",
                  "🛠 DISM /RestoreHealth",
                  "Sửa Windows image từ Windows Update — cần Internet.",
                  "dism /online /cleanup-image /restorehealth",
                  requires_admin=True, timeout=1800,
                  category="🛠 Sửa hệ thống", risk="safe", estimated_time="15-40 phút",
                  feasibility_check=_admin_only),

        CmdAction("wu_reset",
                  "🔄 Reset Windows Update components",
                  "Dừng WU services, xóa SoftwareDistribution, khởi động lại.",
                  (r'net stop wuauserv & net stop cryptSvc & net stop bits & net stop msiserver & '
                   r'rmdir /s /q "C:\Windows\SoftwareDistribution" & '
                   r'rmdir /s /q "C:\Windows\System32\catroot2" & '
                   r'net start wuauserv & net start cryptSvc & net start bits & net start msiserver'),
                  requires_admin=True, timeout=120,
                  category="🛠 Sửa hệ thống", risk="warn", estimated_time="1-3 phút",
                  feasibility_check=_admin_only,
                  undo_cmd=r'net start wuauserv & net start cryptSvc & net start bits & net start msiserver'),

        # ─── 🌐 MẠNG ──────────────────────────────────────────

        CmdAction("flush_dns",
                  "⚡ Flush DNS Cache",
                  "Xóa DNS cache — sửa lỗi không vào được website.",
                  "ipconfig /flushdns",
                  requires_admin=False, timeout=15,
                  category="🌐 Mạng", risk="safe", estimated_time="< 5 giây",
                  feasibility_check=_no_check),

        PsAction("tcp_autotuning",
                 "📶 Tối ưu TCP AutoTuning",
                 "Bật TCP receive window autotuning — tăng tốc download.",
                 script=r"""
netsh int tcp set global autotuninglevel=normal
netsh int tcp set global rss=enabled
netsh int tcp set heuristics disabled
"TCP AutoTuning Normal"
""",
                 cmd_fallback="netsh int tcp set global autotuninglevel=normal",
                 requires_admin=True, timeout=20,
                 category="🌐 Mạng", risk="safe", estimated_time="< 10 giây",
                 feasibility_check=_admin_only,
                 undo_script=r"""
netsh int tcp set global autotuninglevel=normal
netsh int tcp set heuristics enabled
"TCP AutoTuning reset ve mac dinh"
""",
                 undo_fallback="netsh int tcp set global autotuninglevel=normal"),

        CmdAction("disable_nagle",
                  "⚡ Tắt Nagle Algorithm",
                  "TCPNoDelay — giảm lag mạng cho gaming.",
                  r'reg add "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters" /v TCPNoDelay /t REG_DWORD /d 1 /f',
                  requires_admin=True, timeout=15,
                  category="🌐 Mạng", risk="warn", estimated_time="< 10 giây",
                  feasibility_check=_admin_only,
                  undo_cmd=r'reg delete "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters" /v TCPNoDelay /f'),

        PsAction("disable_ipv6",
                 "🌐 Tắt IPv6",
                 "Tắt IPv6 trên tất cả adapter.",
                 script=r"""
Get-NetAdapter | ForEach-Object { Disable-NetAdapterBinding -Name $_.Name -ComponentID ms_tcpip6 -EA SilentlyContinue }
"IPv6 Disabled"
""",
                 cmd_fallback=r'reg add "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters" /v DisabledComponents /t REG_DWORD /d 255 /f',
                 requires_admin=True, timeout=20,
                 category="🌐 Mạng", risk="warn", estimated_time="< 10 giây",
                 feasibility_check=_admin_only,
                 undo_script=r"""
Get-NetAdapter | ForEach-Object { Enable-NetAdapterBinding -Name $_.Name -ComponentID ms_tcpip6 -EA SilentlyContinue }
reg delete "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters" /v DisabledComponents /f 2>$null
"IPv6 Enabled"
""",
                 undo_fallback=r'reg delete "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters" /v DisabledComponents /f'),
    ]


# ── Hồ sơ tối ưu (preset) cho tab "Tự động" ────────────────────────
# Mỗi hồ sơ chỉ tham chiếu key có trong optimize_catalog(). Mục "warn"
# chỉ xuất hiện ở hồ sơ ghi rõ là mạnh tay.
OPT_PRESETS: list[dict] = [
    {
        "key": "basic", "icon": "✔", "title": "Cơ bản",
        "short": "Máy mới cài hoặc chuẩn bị giao cho khách",
        "desc": ("Chỉ làm những việc an toàn tuyệt đối: dọn file rác, tắt thu thập "
                 "dữ liệu và quảng cáo. Không đổi power plan, không tắt dịch vụ, "
                 "không gỡ ứng dụng, giữ nguyên Windows Search và Hibernate."),
        "time": "2-4 phút",
        "actions": ["cleanup_temp", "cleanup_downloads_tmp", "cleanup_thumbnail_cache",
                    "disable_telemetry", "disable_adid", "disable_bing_search", "flush_dns"],
    },
    {
        "key": "office", "icon": "💼", "title": "Văn phòng",
        "short": "Tối ưu nhẹ cho máy văn phòng — dọn dẹp + riêng tư",
        "desc": ("Như Cơ bản, thêm tắt lịch sử hoạt động, tắt dịch vụ Fax/Xbox không "
                 "dùng, tắt Fast Startup (tránh lỗi update/máy in) và tối ưu mạng. "
                 "Giữ nguyên máy in (Print Spooler) và tìm kiếm."),
        "time": "4-6 phút",
        "actions": ["cleanup_temp", "cleanup_downloads_tmp", "cleanup_thumbnail_cache",
                    "disable_telemetry", "disable_diagtrack_svc", "disable_adid",
                    "disable_bing_search", "disable_activity_history", "disable_fax",
                    "disable_xbox_services", "disable_fast_startup", "tcp_autotuning",
                    "page_file_auto", "flush_dns"],
    },
    {
        "key": "gaming", "icon": "🎮", "title": "Gaming",
        "short": "Hiệu năng game — power plan cao, giảm độ trễ",
        "desc": ("Bật Ultimate/High Performance, hiệu ứng hình ảnh tối giản, timer "
                 "1ms, tắt Nagle (giảm ping) và thu thập dữ liệu. Giữ dịch vụ Xbox "
                 "(Game Bar/Game Pass cần). Có mục 'Cẩn thận' — nên dùng cho PC chơi game."),
        "time": "3-5 phút",
        "actions": ["cleanup_temp", "ultimate_perf", "set_high_perf", "visual_best_perf",
                    "timer_resolution", "ntfs_last_access", "disable_telemetry",
                    "disable_diagtrack_svc", "disable_bing_search", "tcp_autotuning",
                    "disable_nagle", "flush_dns"],
    },
    {
        "key": "privacy", "icon": "🛡", "title": "Riêng tư tối đa",
        "short": "Tắt toàn bộ thu thập dữ liệu, quảng cáo, AI Recall",
        "desc": ("Tắt Telemetry/DiagTrack, Advertising ID, Bing trong Start, Activity "
                 "History, Windows Recall và Cortana. Không ảnh hưởng hiệu năng hay "
                 "ứng dụng; tất cả đều hoàn tác được."),
        "time": "1-2 phút",
        "actions": ["disable_telemetry", "disable_diagtrack_svc", "disable_adid",
                    "disable_bing_search", "disable_recall_ai", "disable_activity_history",
                    "disable_cortana"],
    },
    {
        "key": "speed", "icon": "🚀", "title": "Tốc độ tối đa",
        "short": "Máy yếu/cũ — dọn sâu + Ultimate plan + gỡ app rác",
        "desc": ("Tối ưu triệt để cho máy cấu hình thấp: dọn rác sâu (cả DISM), power "
                 "plan cao nhất, tắt Hibernate/Fast Startup, hiệu ứng tối giản, tắt "
                 "Search Indexing và gỡ app rác. Có mục 'Cẩn thận' — không dùng cho "
                 "laptop cần pin lâu."),
        "time": "10-20 phút",
        "actions": ["cleanup_temp", "cleanup_prefetch", "cleanup_downloads_tmp",
                    "cleanup_thumbnail_cache", "dism_cleanup", "ultimate_perf",
                    "set_high_perf", "disable_hibernate", "disable_fast_startup",
                    "ntfs_last_access", "visual_best_perf", "disable_search_indexing",
                    "disable_telemetry", "disable_diagtrack_svc", "debloat_light"],
    },
    {
        "key": "repair", "icon": "🛠", "title": "Sửa lỗi hệ thống",
        "short": "Máy chập chờn, update lỗi — SFC + DISM + reset WU",
        "desc": ("Quét và sửa file hệ thống (DISM RestoreHealth rồi SFC), reset thành "
                 "phần Windows Update, xoá cache DNS. Mất thời gian, cần Internet "
                 "cho DISM; nên khởi động lại máy sau khi xong."),
        "time": "20-40 phút",
        "actions": ["dism_restore", "sfc_scan", "wu_reset", "flush_dns"],
    },
]
