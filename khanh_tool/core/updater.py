from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from khanh_tool.core.constants import APP_VERSION, GITHUB_RELEASES_API, GITHUB_RELEASES_URL, GITHUB_REPO
from khanh_tool.core.system import open_url


@dataclass
class UpdateInfo:
    has_update: bool
    current: str
    latest: str
    url: str
    notes: str = ""
    asset_url: str = ""
    sha256: str = ""   # GitHub tu tinh cho moi asset; rong neu khong lay duoc


def _norm(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", v or "")]
    return tuple(nums or [0])


def _is_cert_error(e: BaseException) -> bool:
    return isinstance(e, ssl.SSLCertVerificationError) or \
        isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)


def _warm_root_store(url: str) -> None:
    """
    De Windows tu tai chung chi goc con thieu.

    Python chi doc kho chung chi co san; Windows moi cai thuong thieu root cua GitHub
    va chi tai ve khi mot ung dung dung Schannel (PowerShell, trinh duyet) truy cap.
    """
    from khanh_tool.core.command_runner import runner
    runner.ps(
        "$ProgressPreference='SilentlyContinue';"
        "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;"
        f"try{{Invoke-WebRequest -UseBasicParsing -Method Head -TimeoutSec 15 -Uri {_ps_quote(url)}|Out-Null}}catch{{}}",
        timeout=40,
    )


def _open(req: urllib.request.Request, timeout: int):
    """urlopen co xac thuc chung chi; thieu chung chi goc thi nho Windows tai ve roi thu lai 1 lan."""
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())
    except urllib.error.URLError as e:
        if not _is_cert_error(e):
            raise
        log_update(f"Loi chung chi, nho Windows tai chung chi goc: {e}")
        _warm_root_store(req.full_url)
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())


def explain_error(e: BaseException) -> str:
    """Thong bao de hieu, kem loi goc."""
    reason = getattr(e, "reason", None)
    if _is_cert_error(e):
        hint = ("Không xác thực được chứng chỉ GitHub. Kiểm tra ngày giờ máy, chạy Windows Update, "
                "hoặc phần mềm diệt virus/proxy đang can thiệp HTTPS.")
    elif isinstance(e, urllib.error.HTTPError):
        hint = "GitHub từ chối yêu cầu, thử lại sau."
    elif isinstance(e, TimeoutError) or isinstance(reason, TimeoutError):
        hint = "GitHub không phản hồi kịp. Kiểm tra mạng rồi thử lại."
    elif isinstance(e, urllib.error.URLError):
        hint = "Không kết nối được GitHub. Kiểm tra mạng, DNS hoặc tường lửa."
    else:
        return str(e)
    return f"{hint}\n({e})"


def _latest_without_api(timeout: int) -> UpdateInfo:
    """Du phong khi API bi gioi han luot (60 lan/gio/IP): doc tag tu link /releases/latest."""
    req = urllib.request.Request(
        f"https://github.com/{GITHUB_REPO}/releases/latest",
        headers={"User-Agent": "KHANHNQ-Tech-Tool-Updater"},
    )
    with _open(req, timeout) as resp:
        url = resp.geturl()
    m = re.search(r"/releases/tag/(v[\w.\-]+)$", url)
    if not m:
        raise UpdateError(f"Khong doc duoc phien ban moi nhat tu {url}")
    tag = m.group(1)
    # Ten file do .github/workflows/release.yml quy dinh
    asset = f"https://github.com/{GITHUB_REPO}/releases/download/{tag}/KHANHNQ_TECH_TOOL-{tag}-windows.zip"
    return UpdateInfo(_norm(tag) > _norm(APP_VERSION), APP_VERSION, tag, url, "", asset)


def check_for_update(timeout: int = 8) -> UpdateInfo:
    """Kiem tra ban moi. UpdateError kem huong dan neu that bai."""
    try:
        return _check_for_update(timeout)
    except UpdateError as e:
        log_update(f"Kiem tra ban moi that bai: {e}")
        raise
    except Exception as e:
        log_update(f"Kiem tra ban moi that bai: {e!r}")
        raise UpdateError(explain_error(e)) from e


def _digest(asset: dict) -> str:
    """SHA-256 (hex) GitHub cong bo cho asset, dang 'sha256:<hex>'."""
    m = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest") or "").lower())
    return m.group(1) if m else ""


def _check_for_update(timeout: int) -> UpdateInfo:
    current = APP_VERSION
    if "YOUR_GITHUB_USER" in (GITHUB_REPO or ""):
        return UpdateInfo(False, current, current, GITHUB_RELEASES_URL, "Chưa cấu hình GITHUB_REPO.")
    req = urllib.request.Request(
        GITHUB_RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "KHANHNQ-Tech-Tool-Updater"},
    )
    try:
        with _open(req, timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        if e.code not in (403, 429):
            raise
        return _latest_without_api(timeout)
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    latest = tag or current
    html_url = str(data.get("html_url") or GITHUB_RELEASES_URL)
    notes = str(data.get("body") or "")
    asset_url = ""
    zip_url = exe_url = zip_sha = exe_sha = ""
    for a in data.get("assets") or []:
        name = str(a.get("name") or "").lower()
        url = str(a.get("browser_download_url") or "")
        if not url:
            continue
        if name.endswith(".zip") and not zip_url:
            zip_url, zip_sha = url, _digest(a)
        elif name.endswith(".exe") and not exe_url:
            exe_url, exe_sha = url, _digest(a)
    # Uu tien zip (ban onedir) de tu cap nhat duoc ca thu muc _internal
    asset_url, sha256 = (zip_url, zip_sha) if zip_url else (exe_url, exe_sha)
    has_update = _norm(latest) > _norm(current)
    return UpdateInfo(has_update, current, latest, html_url, notes, asset_url, sha256)


def open_release_page(url: str | None = None) -> None:
    open_url(url or GITHUB_RELEASES_URL)


# ── Tu dong cap nhat (self-update) ───────────────────────────────
# Luong: download_asset() -> extract_update() -> write_update_script()
#        -> launch_update() -> app goi _on_close() de thoat
# Script chay tach roi (detached), cho file exe khong con bi khoa,
# copy de file tu goi zip vao thu muc cai dat roi mo lai tool.

UPDATE_EXE_NAME = "KHANHNQ_TECH_TOOL.exe"
_MAX_DOWNLOAD_MB = 300

# Chi cho phep tai tu ha tang GitHub - tranh bị dieu huong sang host la
_ALLOWED_HOSTS = frozenset({
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "codeload.github.com",
})


class UpdateError(RuntimeError):
    """Loi trong qua trinh tu cap nhat."""


def is_frozen_app() -> bool:
    """True neu dang chay tu EXE (PyInstaller), False neu chay tu source."""
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """Thu muc chua EXE (ban dong goi) hoac thu muc goc repo (ban source)."""
    if is_frozen_app():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


AV_HINT = (
    "Co the phan mem diet virus (Windows Defender...) da xoa/chan file nay. "
    "Kiem tra Windows Security > Protection history, hoac tai ban moi thu cong tu GitHub."
)


def update_log_path() -> Path:
    return Path(tempfile.gettempdir()) / "KhanhToolUpdate" / "update.log"


def log_update(msg: str) -> None:
    """Ghi log cap nhat tu phia app (khong bao gio raise)."""
    try:
        from datetime import datetime
        p = update_log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [app] {msg}\n")
    except Exception:
        pass


def update_work_dir() -> Path:
    """
    Thu muc lam viec cho goi cap nhat.

    Uu tien `<thu muc cai>\\_update` (cung o dia, it bi AV soi hon %TEMP%);
    neu khong ghi duoc thi quay ve %TEMP%\\KhanhToolUpdate.
    """
    candidates = []
    if is_frozen_app():
        candidates.append(install_dir() / "_update")
    candidates.append(Path(tempfile.gettempdir()) / "KhanhToolUpdate")
    for base in candidates:
        try:
            base.mkdir(parents=True, exist_ok=True)
            probe = base / ".write_test"
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
            return base
        except OSError:
            continue
    return candidates[-1]


def verify_payload(payload_root: str | Path) -> Path:
    """Kiem tra lai goi da giai nen ngay truoc khi cai (AV co the xoa exe sau giai nen)."""
    exe = Path(payload_root) / UPDATE_EXE_NAME
    try:
        ok = exe.is_file() and exe.stat().st_size > 0
    except OSError:
        ok = False
    if not ok:
        raise UpdateError(f"Goi cap nhat mat file {UPDATE_EXE_NAME}. {AV_HINT}")
    return exe


def download_asset(
    url: str,
    dest: str | Path,
    on_progress=None,
    timeout: int = 30,
    sha256: str = "",
) -> Path:
    """
    Tai asset release ve `dest`.

    on_progress(done_bytes, total_bytes) duoc goi trong worker thread;
    total_bytes = 0 neu server khong gui Content-Length.
    sha256: neu co thi file tai ve phai khop, sai thi xoa va bao loi.
    """
    from urllib.parse import urlparse

    dest = Path(dest)
    parsed = urlparse(url or "")
    if parsed.scheme != "https":
        raise UpdateError(f"Chi cho phep tai qua HTTPS: {url}")
    if (parsed.hostname or "").lower() not in _ALLOWED_HOSTS:
        raise UpdateError(f"Host tai khong hop le: {parsed.hostname}")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "KHANHNQ-Tech-Tool-Updater",
            "Accept": "application/octet-stream",
        },
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit = _MAX_DOWNLOAD_MB * 1024 * 1024
    done = 0
    digest = hashlib.sha256()
    try:
        with _open(req, timeout) as resp, open(dest, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > limit:
                    raise UpdateError(f"File tai ve qua lon (> {_MAX_DOWNLOAD_MB} MB)")
                f.write(chunk)
                digest.update(chunk)
                if on_progress:
                    try:
                        on_progress(done, total)
                    except Exception:
                        pass
    except UpdateError:
        dest.unlink(missing_ok=True)
        raise
    except Exception as e:
        dest.unlink(missing_ok=True)
        raise UpdateError(f"Tai that bai: {explain_error(e)}") from e

    if not dest.is_file() or dest.stat().st_size == 0:
        raise UpdateError("File tai ve rong hoac khong ton tai")
    if not sha256:
        log_update("Khong co ma SHA-256 tu GitHub, bo qua buoc so khop")
    elif digest.hexdigest() != sha256.lower():
        dest.unlink(missing_ok=True)
        raise UpdateError("File tai ve khong khop ma SHA-256 cua GitHub (tai loi hoac bi thay doi). Thu tai lai.")
    return dest


def extract_update(zip_path: str | Path, workdir: str | Path) -> Path:
    """Giai nen goi cap nhat, tra ve thu muc chua UPDATE_EXE_NAME."""
    import zipfile

    workdir = Path(workdir)
    if workdir.exists():
        shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path) as z:
            base = workdir.resolve()
            for member in z.infolist():
                target = (base / member.filename).resolve()
                if target != base and base not in target.parents:
                    raise UpdateError(f"File zip chua duong dan khong an toan: {member.filename}")
            z.extractall(base)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError(f"Giai nen that bai: {e}") from e

    return _find_payload_root(workdir)


def _find_payload_root(base: Path) -> Path:
    """Tim thu muc thuc su chua exe (zip co the boc them 1 lop thu muc)."""
    if (base / UPDATE_EXE_NAME).is_file():
        return base
    matches = sorted(base.rglob(UPDATE_EXE_NAME))
    if not matches:
        raise UpdateError(f"Goi cap nhat thieu file {UPDATE_EXE_NAME}")
    return matches[0].parent


def _ps_quote(value: str) -> str:
    """Chuoi literal PowerShell an toan cho moi ky tu Unicode."""
    return "'" + str(value).replace("'", "''") + "'"


def write_update_script(
    target_dir: str | Path,
    payload_dir: str | Path,
) -> str:
    """
    Sinh script PowerShell (tra ve dang text) de thay file sau khi app thoat.

    Tach roi hoan toan khoi app: cho exe het bi khoa -> sao luu file cu
    -> copy de -> chay lai. Loi giua chung thi tra lai file cu.
    """
    target_dir = Path(target_dir).resolve()
    payload_dir = Path(payload_dir).resolve()
    log_path = update_log_path()

    return f"""$ErrorActionPreference = 'Stop'
$exeName = {_ps_quote(UPDATE_EXE_NAME)}
$dst = {_ps_quote(str(target_dir))}
$src = {_ps_quote(str(payload_dir))}
$log = {_ps_quote(str(log_path))}
$avHint = {_ps_quote(AV_HINT)}
function Write-Log([string]$m) {{
    try {{
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $log) | Out-Null
        Add-Content -Path $log -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] [script] ' + $m) -Encoding UTF8
    }} catch {{ }}
}}
Write-Log 'Script cap nhat da khoi dong'
$targetExe = Join-Path $dst $exeName
$srcExe = Join-Path $src $exeName
$bak = Join-Path (Split-Path -Parent $src) ('backup-' + (Get-Date -Format 'yyyyMMddHHmmss'))
$changed = $false
$files = @()
$added = @()
# Khong dung Get-FileHash: khong nap duoc khi tool mo tu PowerShell 7
function Test-Same([string]$a, [string]$b) {{
    try {{
        return [Convert]::ToBase64String([IO.File]::ReadAllBytes($a)) -ceq [Convert]::ToBase64String([IO.File]::ReadAllBytes($b))
    }} catch {{ return $false }}
}}
function Restore-Old {{
    foreach ($rel in $added) {{ Remove-Item -LiteralPath (Join-Path $dst $rel) -Force -ErrorAction SilentlyContinue }}
    $failed = 0
    foreach ($rel in $files) {{
        $old = Join-Path $bak $rel
        if (-not (Test-Path -LiteralPath $old)) {{ continue }}
        try {{ Copy-Item -LiteralPath $old -Destination (Join-Path $dst $rel) -Force }}
        catch {{
            # File chua bi ghi de (dang khoa) thi noi dung van la ban cu
            if (-not (Test-Same (Join-Path $dst $rel) $old)) {{ $failed++; Write-Log "Khong tra lai duoc: $rel" }}
        }}
    }}
    return $failed
}}
try {{
    Write-Log "Bat dau cap nhat: $src -> $dst"
    if (-not (Test-Path -LiteralPath $src)) {{ throw "Khong tim thay goi cap nhat: $src" }}
    if (-not (Test-Path -LiteralPath $srcExe)) {{ throw "Goi cap nhat mat file $exeName. $avHint" }}
    # Cho app dong han: mo doc quyen file exe, neu con bi khoa thi cho
    $free = -not (Test-Path -LiteralPath $targetExe)
    for ($i = 0; -not $free -and $i -lt 120; $i++) {{
        try {{
            $fs = [System.IO.File]::Open($targetExe, 'Open', 'ReadWrite', 'None')
            $fs.Close()
            $free = $true
        }} catch {{
            Start-Sleep -Milliseconds 500
        }}
    }}
    if (-not $free) {{ throw "$exeName van dang chay hoac bi khoa. Dong han tool roi thu lai." }}
    # Kiem tra lai ngay truoc khi copy: AV co the xoa exe trong luc cho
    if (-not (Test-Path -LiteralPath $srcExe)) {{ throw "Goi cap nhat mat file $exeName truoc khi copy. $avHint" }}
    # Sao luu moi file sap bi ghi de; loi o buoc nay thi ban cai chua bi dong toi
    $files = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force | ForEach-Object {{ $_.FullName.Substring($src.Length).TrimStart('\') }})
    foreach ($rel in $files) {{
        $cur = Join-Path $dst $rel
        if (Test-Path -LiteralPath $cur) {{
            $old = Join-Path $bak $rel
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $old) | Out-Null
            Copy-Item -LiteralPath $cur -Destination $old -Force
        }} else {{ $added += $rel }}
    }}
    Write-Log "Da sao luu ban cu: $bak"
    # Copy de file (giu nguyen file khac trong thu muc cai dat)
    $changed = $true
    foreach ($rel in $files) {{
        $new = Join-Path $dst $rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $new) | Out-Null
        Copy-Item -LiteralPath (Join-Path $src $rel) -Destination $new -Force
    }}
    if (-not (Test-Path -LiteralPath $targetExe)) {{ throw "Sau khi copy khong thay $targetExe" }}
    $changed = $false
    Write-Log 'Copy thanh cong - khoi dong lai tool'
    Start-Process -FilePath $targetExe
    Start-Sleep -Milliseconds 1500
    Remove-Item -LiteralPath $src, $bak -Recurse -Force -ErrorAction SilentlyContinue
    Write-Log 'Hoan tat cap nhat'
}} catch {{
    $msg = $_.Exception.Message
    Write-Log ('LOI: ' + $msg)
    if ($changed) {{
        $failed = Restore-Old
        if ($failed) {{
            $msg += "`n`nCon $failed file chua tra lai duoc. Ban cu nam o: $bak"
        }} else {{
            $msg += "`n`nDa tra lai ban cu, mo lai tool de dung binh thuong."
            Remove-Item -LiteralPath $bak -Recurse -Force -ErrorAction SilentlyContinue
        }}
        Write-Log "Hoan tac: $failed file loi"
    }}
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
    [System.Windows.Forms.MessageBox]::Show(
        "Tu cap nhat that bai:`n`n$msg`n`nChi tiet: $log",
        'KHANHNQ Update',
        'OK',
        'Warning'
    ) | Out-Null
}}
"""


def launch_update(script_text: str) -> None:
    """
    Chay script cap nhat trong tien trinh PowerShell tach roi
    (song tiep sau khi app chinh thoat).
    """
    from khanh_tool.core.command_runner import _PsLocator

    ps = _PsLocator.get() or "powershell.exe"
    encoded = base64.b64encode(script_text.encode("utf-16-le")).decode("ascii")
    # CREATE_NO_WINDOW: an console nhung KHONG dung DETACHED_PROCESS
    # (DETACHED_PROCESS lam powershell.exe thoat ngay ma khong chay script).
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [
            ps,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-WindowStyle", "Hidden",
            "-EncodedCommand", encoded,
        ],
        close_fds=True,
        creationflags=flags,
    )

