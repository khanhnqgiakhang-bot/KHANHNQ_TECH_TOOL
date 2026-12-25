"""Test toi thieu cho cac phan logic quan trong. Chay: python -m unittest -v (tu thu muc goc)."""
import ctypes
import hashlib
import io
import json
import os
import ssl
import subprocess
import tempfile
import threading
import tkinter as tk
import unittest
import urllib.error
import uuid
import winreg
import zipfile
from datetime import datetime
from pathlib import Path
from unittest import mock

from khanh_tool.core import app_lock, error_hooks, updater
from khanh_tool.core.models import CmdAction, OptAction, PsAction
from khanh_tool.core.optimize_catalog import optimize_catalog
from khanh_tool.features import backup, printer, repair_mixin, wifi
from khanh_tool.features.docx import engine
from khanh_tool.features.health_report import health_section
from khanh_tool.services import (
    battery_health, disk_health, event_history, health_score, optimize_undo,
    printer_share, security_status, startup_service,
)


class UpdaterTests(unittest.TestCase):
    def _zip(self, d, entries):
        p = Path(d) / "u.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in entries.items():
                z.writestr(name, data)
        return p

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            z = self._zip(d, {"../evil.txt": "x", updater.UPDATE_EXE_NAME: "x"})
            with self.assertRaises(updater.UpdateError):
                updater.extract_update(z, Path(d) / "out")
            self.assertFalse((Path(d) / "evil.txt").exists())

    def test_requires_exe(self):
        with tempfile.TemporaryDirectory() as d:
            z = self._zip(d, {"readme.txt": "x"})
            with self.assertRaises(updater.UpdateError):
                updater.extract_update(z, Path(d) / "out")

    def test_finds_nested_payload(self):
        with tempfile.TemporaryDirectory() as d:
            z = self._zip(d, {"pkg/" + updater.UPDATE_EXE_NAME: "x"})
            root = updater.extract_update(z, Path(d) / "out")
            self.assertTrue((root / updater.UPDATE_EXE_NAME).is_file())

    def test_verify_payload_detects_removed_exe(self):
        with tempfile.TemporaryDirectory() as d:
            z = self._zip(d, {"pkg/" + updater.UPDATE_EXE_NAME: "x", "pkg/_internal/a.dll": "y"})
            root = updater.extract_update(z, Path(d) / "out")
            self.assertEqual(updater.verify_payload(root).name, updater.UPDATE_EXE_NAME)
            (root / updater.UPDATE_EXE_NAME).unlink()  # gia lap AV xoa exe
            with self.assertRaises(updater.UpdateError):
                updater.verify_payload(root)

    def test_script_logs_first_and_checks_exe(self):
        s = updater.write_update_script(Path(tempfile.gettempdir()), Path(tempfile.gettempdir()) / "p'q")
        self.assertLess(s.index("Script cap nhat da khoi dong"), s.index("Bat dau cap nhat"))
        self.assertLess(s.index("Test-Path -LiteralPath $srcExe"), s.index("$changed = $true"))
        self.assertLess(s.index("Da sao luu ban cu"), s.index("$changed = $true"))
        self.assertIn("p''q", s)

    def test_work_dir_is_writable(self):
        base = updater.update_work_dir()
        self.assertTrue(base.is_dir())

    def _check(self, *responses):
        """Chay check_for_update voi chuoi phan hoi gia lap cua urlopen."""
        with mock.patch.object(updater.urllib.request, "urlopen", side_effect=list(responses)) as opened, \
                mock.patch.object(updater, "_warm_root_store") as warm, \
                mock.patch.object(updater, "log_update"):
            try:
                return updater.check_for_update(), warm, opened
            except updater.UpdateError as e:
                return e, warm, opened

    CERT = urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))

    def test_missing_root_is_fetched_then_retried(self):
        ok = io.BytesIO(b'{"tag_name": "v99.0.0"}')
        res, warm, opened = self._check(self.CERT, ok)
        self.assertTrue(res.has_update)
        warm.assert_called_once()
        for call in opened.call_args_list:   # khong bao gio tat xac thuc
            self.assertEqual(call.kwargs["context"].verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(call.kwargs["context"].check_hostname)

    def test_cert_error_twice_is_explained(self):
        res, warm, opened = self._check(self.CERT, self.CERT)
        self.assertIsInstance(res, updater.UpdateError)
        self.assertIn("chứng chỉ", str(res))
        self.assertEqual(opened.call_count, 2)

    def test_network_error_does_not_touch_cert_store(self):
        res, warm, _ = self._check(urllib.error.URLError(OSError("getaddrinfo failed")))
        self.assertIsInstance(res, updater.UpdateError)
        warm.assert_not_called()

    def test_rate_limit_falls_back_to_release_page(self):
        page = io.BytesIO(b"")
        page.geturl = lambda: "https://github.com/x/y/releases/tag/v99.1.0"
        limit = urllib.error.HTTPError("u", 403, "rate limit exceeded", None, None)
        res, _, _ = self._check(limit, page)
        self.assertTrue(res.has_update)
        self.assertTrue(res.asset_url.endswith("/v99.1.0/KHANHNQ_TECH_TOOL-v99.1.0-windows.zip"))

    def test_download_rejects_bad_hosts(self):
        for url in ("http://github.com/a.zip", "https://evil.com/a.zip",
                    "https://github.com.evil.com/a.zip"):
            with self.assertRaises(updater.UpdateError, msg=url):
                updater.download_asset(url, Path(tempfile.gettempdir()) / "kt_x.zip")

    def test_digest_is_read_from_release(self):
        body = {"tag_name": "v99.0.0", "assets": [{
            "name": "a.zip", "browser_download_url": "https://github.com/a.zip", "digest": "sha256:" + "AB" * 32}]}
        res, _, _ = self._check(io.BytesIO(json.dumps(body).encode()))
        self.assertEqual(res.sha256, "ab" * 32)
        self.assertEqual(updater._digest({"digest": None}), "")

    def test_download_checks_sha256(self):
        def fetch(dest, sha):
            resp = io.BytesIO(b"data")
            resp.headers = {}
            with mock.patch.object(updater, "_open", return_value=resp), mock.patch.object(updater, "log_update"):
                return updater.download_asset("https://github.com/a.zip", dest, sha256=sha)

        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "a.zip"
            for sha in ("", hashlib.sha256(b"data").hexdigest()):
                self.assertEqual(fetch(dest, sha).read_bytes(), b"data")
            with self.assertRaisesRegex(updater.UpdateError, "SHA-256"):
                fetch(dest, "0" * 64)
            self.assertFalse(dest.exists())

    def _install(self, d, lock=None):
        """Chay that script cap nhat tren thu muc gia; khong mo exe, khong hien hop thoai."""
        dst, src = Path(d) / "cai [1] dat", Path(d) / "cai [1] dat" / "_update" / "payload"
        exe = updater.UPDATE_EXE_NAME
        for base, text, names in ((dst, "cu", (exe, "_internal/a.dll", "_internal/z.dll", "rieng.txt")),
                                  (src, "moi", (exe, "_internal/a.dll", "_internal/moi.dll", "_internal/z.dll"))):
            for n in names:
                (base / n).parent.mkdir(parents=True, exist_ok=True)
                (base / n).write_text(text)
        log = Path(d) / "update.log"
        with mock.patch.object(updater, "update_log_path", lambda: log):
            script = updater.write_update_script(dst, src)
        for old, new in (("Start-Process -FilePath", "Write-Log"), ("-lt 120", "-lt 2"),
                         ("Start-Sleep -Milliseconds 1500", ""),
                         ("Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue", "exit 3")):
            self.assertIn(old, script)
            script = script.replace(old, new)
        ps1 = Path(d) / "u.ps1"
        ps1.write_text(script, encoding="utf-8-sig")
        # Mo kieu chi chia se doc: tien trinh khac doc duoc (sao luu) nhung khong ghi de duoc
        create = ctypes.WinDLL("kernel32").CreateFileW
        create.restype = ctypes.c_void_p
        handle = create(str(dst / lock), 0x80000000, 1, None, 3, 0, None) if lock else None
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        try:
            # Gia lap mo tool tu PowerShell 7: module Utility cua ban 7 dung truoc, 5.1 khong nap duoc Get-FileHash
            ps7 = Path(d) / "ps7" / "Microsoft.PowerShell.Utility"
            ps7.mkdir(parents=True)
            (ps7 / "Microsoft.PowerShell.Utility.psd1").write_text(
                "@{ ModuleVersion='7.0.0.0'; GUID='1DA87E53-152B-403E-98DC-74D7B4D63D59'; PowerShellVersion='3.0';"
                " CompatiblePSEditions=@('Core'); NestedModules='Microsoft.PowerShell.Commands.Utility.dll';"
                " CmdletsToExport=@('Get-Date', 'Get-FileHash') }")
            rc = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
                                capture_output=True, timeout=60,
                                env={**os.environ, "PSMODULEPATH": str(ps7.parent)}).returncode
        finally:
            if handle:
                ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(handle))
        texts = {p.relative_to(dst).as_posix(): p.read_text() for p in dst.rglob("*")
                 if p.is_file() and "_update" not in p.parts}
        return rc, texts, log.read_text(encoding="utf-8-sig"), dst

    OLD = {updater.UPDATE_EXE_NAME: "cu", "_internal/a.dll": "cu", "_internal/z.dll": "cu", "rieng.txt": "cu"}

    def test_install_replaces_files_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as d:
            rc, texts, log, dst = self._install(d)
            self.assertEqual(rc, 0, log)
            self.assertEqual(texts, {**{k: "moi" for k in self.OLD}, "_internal/moi.dll": "moi", "rieng.txt": "cu"})
            self.assertEqual(list((dst / "_update").iterdir()), [])

    def test_install_failure_midway_restores_old_version(self):
        with tempfile.TemporaryDirectory() as d:
            rc, texts, log, dst = self._install(d, lock="_internal/z.dll")
            self.assertEqual(rc, 3, log)
            self.assertIn("Hoan tac: 0 file loi", log)
            self.assertEqual(texts, self.OLD)
            self.assertEqual([p.name for p in (dst / "_update").iterdir()], ["payload"])

    def test_install_stops_when_exe_stays_locked(self):
        with tempfile.TemporaryDirectory() as d:
            rc, texts, log, _ = self._install(d, lock=updater.UPDATE_EXE_NAME)
            self.assertEqual(rc, 3, log)
            self.assertNotIn("Da sao luu", log)
            self.assertEqual(texts, self.OLD)

    def test_script_fits_command_line(self):
        s = updater.write_update_script(Path("C:/" + "a" * 200), Path("C:/" + "b" * 200))
        self.assertLess(len(s.encode("utf-16-le")) * 4 / 3, 30000)


class PrinterFix709Tests(unittest.TestCase):
    def _run(self, name, ps_outputs):
        app = printer.PrinterMixin()
        logs, cmds, outs = [], [], list(ps_outputs)
        app._print_log = logs.append
        app._print_require_admin = lambda *_: True
        app._print_spooler_restart_safe = lambda: None
        app._print_name_var = mock.Mock(get=lambda: name)
        app.tq = mock.Mock(submit=lambda _slot, fn: fn())
        with mock.patch.object(printer, "run_cmd_safe", lambda a, timeout=0: (cmds.append(a), (0, ""))[1]), \
                mock.patch.object(printer, "run_ps", lambda s, timeout=0: (0, outs.pop(0))):
            app._print_fix_709()
        return "\n".join(logs), [c for c in cmds if c[1] == "delete"], cmds

    def test_runs_without_name(self):
        log, deleted, cmds = self._run("", [])
        self.assertIn("✅ Fix 0x00000709 xong", log)
        self.assertTrue(any("RpcUseNamedPipeProtocol" in c for c in cmds))
        self.assertFalse(deleted)

    def test_failure_is_not_reported_as_success(self):
        log, deleted, _ = self._run("HP", ["Access denied\nFAIL", "FAIL"])
        self.assertEqual(len(deleted), 1)
        self.assertNotIn("✅ Fix 0x00000709 xong", log)

    def test_retry_then_ok(self):
        log, _, _ = self._run("HP", ["FAIL", "OK"])
        self.assertIn("✅ Fix 0x00000709 xong", log)

    def test_network_name_kept(self):
        s = printer.PrinterMixin()._print_default_ps(r"\\PC\May'In")
        self.assertIn(r"'\\PC\May''In'", s)


class AppLockTests(unittest.TestCase):
    def test_hash_is_salted_and_verified(self):
        a, b = app_lock.hash_password("mật khẩu"), app_lock.hash_password("mật khẩu")
        self.assertNotEqual(a, b)
        self.assertTrue(app_lock.verify_password("mật khẩu", a))
        self.assertFalse(app_lock.verify_password("sai", a))
        self.assertFalse(app_lock.is_legacy(a))

    def test_old_sha256_still_opens(self):
        old = hashlib.sha256(b"1234").hexdigest()
        self.assertTrue(app_lock.is_legacy(old))
        self.assertTrue(app_lock.verify_password("1234", old))
        self.assertFalse(app_lock.verify_password("12345", old))

    def test_broken_value_does_not_open(self):
        for bad in ("pbkdf2$x", "pbkdf2$0$00$00", "pbkdf2$1$zz$00", "ế"):
            self.assertFalse(app_lock.verify_password("1234", bad), bad)


class ErrorHookTests(unittest.TestCase):
    def test_errors_are_logged_and_shown_once(self):
        root, old = mock.Mock(), threading.excepthook
        self.addCleanup(setattr, threading, "excepthook", old)
        with mock.patch.object(error_hooks, "log_event") as log, \
                mock.patch.object(error_hooks, "messagebox") as box:
            error_hooks.install_error_hooks(root)
            for e in (ValueError("hong"), ValueError("hong"), tk.TclError("invalid command name")):
                root.report_callback_exception(type(e), e, None)
            t = threading.Thread(target=lambda: 1 / 0)
            t.start()
            t.join()
        self.assertEqual(log.call_count, 4)
        self.assertIn("ZeroDivisionError", log.call_args[0][0])
        box.showerror.assert_called_once()


class FirewallButtonTests(unittest.TestCase):
    def test_button_runs_without_leftover_ui_code(self):
        app = repair_mixin.RepairMixin()
        app._net_run_guarded = mock.Mock()
        app._net_firewall_on()
        app._net_run_guarded.assert_called_once()


class WifiCommandTests(unittest.TestCase):
    """Ten WiFi do nguoi la dat, khong duoc di qua shell."""
    EVIL = 'x" & calc & "'

    def _run(self, module, mixin, call, result=(0, ""), makes_file=True, **attrs):
        app = mixin()
        app.root = mock.Mock(after=lambda _ms, fn: fn())
        self.logs, self.box = [], mock.Mock()
        app.log = lambda _w, msg: self.logs.append(msg)
        app.log_net = object()
        app.tq = mock.Mock(submit=lambda _slot, fn: fn())
        for k, v in attrs.items():
            setattr(app, k, mock.Mock(get=lambda v=v: v))
        shell, safe = [], []

        def fake_shell(cmd, timeout=0):
            shell.append(cmd)
            return 0, f"    All User Profile     : {self.EVIL}\n    All User Profile     : Quan Ca Phe"

        def fake_safe(args, timeout=0):
            safe.append(args)
            if args[2] == "export" and makes_file:
                (Path(args[5].split("=", 1)[1]) / f"{len(safe)}.xml").write_text("x")
            return result

        with mock.patch.object(module, "run_cmd", fake_shell), \
                mock.patch.object(wifi, "run_cmd_safe", fake_safe), \
                mock.patch.object(module, "is_admin", lambda: True), \
                mock.patch.object(wifi, "messagebox", self.box):
            call(app)
        self.assertTrue(all(c == "netsh wlan show profiles" for c in shell), shell)
        return safe

    def _check_names(self, cmds):
        self.assertEqual([c[4] for c in cmds], [f"name={self.EVIL}", "name=Quan Ca Phe"])
        self.assertTrue(all(c[-1] == "key=clear" for c in cmds))

    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            self._check_names(self._run(wifi, wifi.WifiMixin, lambda a: a._backup_wifi(), _wifi_path_var=d))
        self.assertIn("✅ WiFi backup: 2 OK | 0 FAIL | 2 XML", self.logs)
        self.box.showinfo.assert_called_once()

    def test_export_without_file_is_a_failure(self):
        missing = (0, "Profile is not found on any interface.")
        with tempfile.TemporaryDirectory() as d:
            self._run(wifi, wifi.WifiMixin, lambda a: a._backup_wifi(),
                      result=missing, makes_file=False, _wifi_path_var=d)
            self.assertIn("❌ WiFi backup: 0 OK | 2 FAIL | 0 XML", self.logs)
            self.assertIn("thất bại", self.box.showwarning.call_args[0][1])
            self._run(backup, backup.BackupMixin, lambda a: a._export_wifi_profiles(Path(d), None),
                      result=missing, makes_file=False)
            self.assertIn("0 OK / 2 FAIL", self.logs[-1])
            self.assertTrue(self.logs[-1].startswith("❌"))

    def test_show_password(self):
        self._check_names(self._run(wifi, wifi.WifiMixin, lambda a: a._wifi_show_password()))

    def test_export_in_full_backup(self):
        with tempfile.TemporaryDirectory() as d:
            self._check_names(self._run(
                backup, backup.BackupMixin, lambda a: a._export_wifi_profiles(Path(d), None)))

    def test_restore_path_with_shell_chars(self):
        with tempfile.TemporaryDirectory() as d:
            xml = Path(d) / "a & calc.xml"
            xml.write_text("<WLANProfile/>", encoding="utf-8")
            cmds = self._run(wifi, wifi.WifiMixin, lambda a: a._restore_wifi(), _wifi_rst_var=d)
        self.assertEqual(cmds, [["netsh", "wlan", "add", "profile", f"filename={xml}", "user=all"]])
        self.assertIn("✅ WiFi: thêm=1 | tồn tại=0 | lỗi=0", self.logs)

    def test_restore_error_is_not_reported_as_existing(self):
        for out, expected in (
            ("There is no wireless interface on the system.", "❌ WiFi: thêm=0 | tồn tại=0 | lỗi=1"),
            ("Profile already exists.", "✅ WiFi: thêm=0 | tồn tại=1 | lỗi=0"),
        ):
            with self.subTest(out), tempfile.TemporaryDirectory() as d:
                (Path(d) / "a.xml").write_text("<WLANProfile/>", encoding="utf-8")
                self._run(wifi, wifi.WifiMixin, lambda a: a._restore_wifi(), result=(1, out), _wifi_rst_var=d)
                self.assertIn(expected, self.logs)


class PrinterShareTests(unittest.TestCase):
    INF = """[Version]
Class=Printer ; loai
[Manufacturer]
%Mfg%=Canon,NTamd64,NTx86.6.0
[Canon.NTamd64]
"Canon G1010 series" = INST,USB\\X
%Xps% = INST2
"{D20EA372-DD35-4950-9ED8-A6335AFE79F0}" = INST3
[Canon.NTx86.6.0]
"Canon 32bit" = INST
[Strings]
Mfg="Canon"
Xps="Canon G1010 series XPS"
"""

    def test_paths(self):
        self.assertEqual(printer_share.make_unc(r"\\192.168.1.10\x", " MayIn1 "), r"\\192.168.1.10\MayIn1")
        for host, share in (("", "a"), ("a b", "c"), ("pc;x", "c"), ("pc", ""), ("pc", "a\\b"), ("pc", "a,b")):
            with self.assertRaises(ValueError, msg=(host, share)):
                printer_share.make_unc(host, share)

    def test_inf_models_by_arch_and_encoding(self):
        with tempfile.TemporaryDirectory() as d:
            for enc in ("utf-8", "utf-16"):
                p = Path(d) / f"{enc}.inf"
                p.write_text(self.INF, encoding=enc)
                self.assertEqual(printer_share.inf_models(p, "AMD64"),
                                 ["Canon G1010 series", "Canon G1010 series XPS"])
                self.assertEqual(printer_share.inf_models(p, "x86"), ["Canon 32bit"])
            other = Path(d) / "net.inf"
            other.write_text(self.INF.replace("Class=Printer", "Class=Net"), encoding="utf-8")
            self.assertEqual(printer_share.inf_models(other, "AMD64"), [])

    def test_script_quotes_names(self):
        s = printer_share.add_printer_script(r"\\PC\May'In", "D", "N")
        self.assertIn(r"'\\PC\May''In'", s)

    def _add(self, ps_out, shares=("MayIn1",)):
        app = printer.PrinterMixin()
        logs = []
        app._print_log = logs.append
        app._print_require_admin = lambda *_: True
        app._print_spooler_restart_safe = lambda: None
        app.tq = mock.Mock(submit=lambda _slot, fn: fn())
        app.root = mock.Mock(after=lambda _ms, fn: fn())
        app._print_name_var = mock.Mock()
        for attr, val in (("host", "192.168.1.10"), ("name", "MayIn1"), ("driver", "G1010"), ("label", "")):
            setattr(app, f"_share_{attr}_var", mock.Mock(get=lambda v=val: v))
        app._share_infs = {"G1010": "C:/d/g.inf"}
        with mock.patch.object(printer.printer_share, "list_print_shares", return_value=list(shares)), \
                mock.patch.object(printer.printer_share, "add_local_port", return_value=True) as port, \
                mock.patch.object(printer, "run_cmd_safe", return_value=(0, "")), \
                mock.patch.object(printer, "run_ps", return_value=(0, ps_out)):
            app._print_share_add()
        return "\n".join(logs), port

    def test_add_flow(self):
        log, port = self._add("OK")
        port.assert_called_once_with(r"\\192.168.1.10\MayIn1")
        self.assertIn("✅ Đã thêm", log)

    def test_add_failure_reported(self):
        log, _ = self._add("LOI: x")
        self.assertIn("❌ Chưa thêm được", log)
        self.assertNotIn("✅ Đã thêm", log)

    def test_unknown_share_changes_nothing(self):
        log, port = self._add("OK", shares=("Khac",))
        port.assert_not_called()
        self.assertIn("❌", log)


class DocxEngineTests(unittest.TestCase):
    def test_member_name_validation(self):
        for bad in ("", "/abs", "a\\b", "a//b", "../x", "a/./b"):
            with self.assertRaises(engine.ConversionError, msg=bad):
                engine._validate_member_name(bad)
        for ok in ("word/document.xml", "_rels/", "[Content_Types].xml"):
            engine._validate_member_name(ok)

    def test_refuses_overwriting_source(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "a.docm"
            src.write_bytes(b"x")
            with self.assertRaises(engine.ConversionError):
                engine.convert_one(src, src)

    def test_strips_vba(self):
        ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>'
              '<Override PartName="/word/document.xml" ContentType="application/vnd.ms-word.document.macroEnabled.main+xml"/>'
              '</Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                '</Relationships>')
        doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId9" Type="http://schemas.microsoft.com/office/2006/relationships/vbaProject" Target="vbaProject.bin"/>'
                    '</Relationships>')
        doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>Hi</w:t></w:r></w:p></w:body></w:document>')
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "a.docm", Path(d) / "a.docx"
            with zipfile.ZipFile(src, "w") as z:
                z.writestr("[Content_Types].xml", ct)
                z.writestr("_rels/.rels", rels)
                z.writestr("word/document.xml", doc)
                z.writestr("word/_rels/document.xml.rels", doc_rels)
                z.writestr("word/vbaProject.bin", b"\0VBA")
            engine.convert_one(src, dst)
            self.assertTrue(src.exists(), "khong duoc xoa file goc")
            with zipfile.ZipFile(dst) as z:
                names = z.namelist()
                self.assertNotIn("word/vbaProject.bin", names)
                self.assertNotIn(b"vbaProject", z.read("word/_rels/document.xml.rels"))
                self.assertNotIn(b"macroEnabled", z.read("[Content_Types].xml"))


class CatalogTests(unittest.TestCase):
    def test_catalog_integrity(self):
        acts = optimize_catalog()
        self.assertTrue(acts)
        keys = [a.key for a in acts]
        self.assertEqual(len(keys), len(set(keys)), "trung key")
        for a in acts:
            self.assertIsInstance(a, OptAction)
            self.assertIn(a.risk, OptAction.RISK_LABELS, a.key)
            self.assertTrue(a.title.strip(), a.key)
            if isinstance(a, (CmdAction, PsAction)):
                self.assertTrue(a.describe(), a.key)
            # Hoan tac gia (chi in thong bao) lam nut Hoan tac hien sai
            self.assertNotRegex(a.undo_script.strip(), r"^Write-Output\s+'[^']*'$", a.key)


class BackupGuardTests(unittest.TestCase):
    def test_dest_inside_source_rejected(self):
        from khanh_tool.core.models import Item
        from khanh_tool.features.backup import BackupMixin
        items = [Item("Desktop", Path(r"C:\U\X\Desktop"))]
        self.assertTrue(BackupMixin._bak_dest_conflict(Path(r"C:\U\X\Desktop\BK"), items))
        self.assertTrue(BackupMixin._bak_dest_conflict(Path(r"C:\U\X\Desktop"), items))
        self.assertFalse(BackupMixin._bak_dest_conflict(Path(r"D:\BK"), items))
        self.assertFalse(BackupMixin._bak_dest_conflict(Path(r"C:\U\X\Desktop2"), items))

    def test_workers_defined(self):
        from khanh_tool.features.backup import BackupMixin
        self.assertGreaterEqual(BackupMixin.MAX_WORKERS, 1)


class DashboardServiceTests(unittest.TestCase):
    def test_driver_url(self):
        from khanh_tool.services.dashboard_service import driver_url
        self.assertIn("servicetag/7LLZG82", driver_url("Dell Inc.", "OptiPlex 9020", "7LLZG82"))
        self.assertIn("lenovo.com", driver_url("LENOVO", "20XX", "PF1ABCDE"))
        self.assertIn("serialnumber=5CD1234XYZ", driver_url("HP", "ProBook", "5CD1234XYZ"))
        # serial rac -> tim kiem Google theo model
        self.assertIn("google.com", driver_url("Dell Inc.", "OptiPlex", "To be filled by O.E.M."))

    def test_normalize_single_objects(self):
        from khanh_tool.services.dashboard_service import normalize
        d = normalize({"gpus": {"name": "X"}, "net": {"dns": "8.8.8.8"},
                       "ram_modules": {"size": 1, "speed": 1600, "type": 24}})
        self.assertEqual(d["gpus"], [{"name": "X"}])
        self.assertEqual(d["net"][0]["dns"], ["8.8.8.8"])
        self.assertEqual((d["ram_type"], d["ram_speed"], d["disks"]), ("DDR3", 1600, []))

    def test_cpu_meter_math(self):
        from khanh_tool.services.dashboard_service import CpuMeter
        m = CpuMeter(); m._last = (0, 0, 0)
        # idle 25, kernel(incl. idle) 50, user 50 -> 75% busy
        self.assertAlmostEqual(m.update((25, 50, 50)), 75.0)


class PresetTests(unittest.TestCase):
    def test_presets_reference_real_actions(self):
        from khanh_tool.core.optimize_catalog import OPT_PRESETS
        acts = {a.key: a for a in optimize_catalog()}
        self.assertTrue(OPT_PRESETS)
        for p in OPT_PRESETS:
            self.assertTrue(p["actions"], p["key"])
            self.assertEqual(len(p["actions"]), len(set(p["actions"])), p["key"])
            for k in p["actions"]:
                self.assertIn(k, acts, f"{p['key']}: {k}")
        basic = next(p for p in OPT_PRESETS if p["key"] == "basic")
        self.assertTrue(all(acts[k].risk == "safe" for k in basic["actions"]),
                        "ho so Co ban chi duoc chua muc an toan")


class HandoverEscapeTests(unittest.TestCase):
    def test_report_escapes_and_ignores_placeholders(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as e:  # khong co man hinh
            self.skipTest(f"Tk khong kha dung: {e}")
        try:
            from khanh_tool.core.models import SESSION, session_record
            from khanh_tool.features.handover import HandoverMixin

            class T(HandoverMixin):
                pass
            t = T()
            for n in ("customer", "phone", "device", "serial", "tech", "tech_phone", "note"):
                setattr(t, f"_ho_{n}_var", tk.StringVar(value="GOIY"))
            t._ho_placeholders = {"GOIY"}
            t._ho_customer_var.set("<script>x</script>")
            t._ho_hw_cache = {"cpu": ["<i>"], "sw": ["APP|<b>|1|A&B"],
                              "smart": [disk_health.evaluate(
                                  {"model": "<u>o", "size": 1, "health": "Healthy"})]}
            SESSION.clear()
            session_record("system", "<img>", "success", "d")
            html = t._ho_build_html()
            self.assertNotIn("<script>x", html)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("GOIY", html)
            self.assertNotIn("<img>", html)
            self.assertIn("A&amp;B", html)
            self.assertIn("&lt;u&gt;o", html)
            self.assertIn("Chưa đọc được S.M.A.R.T", html)
        finally:
            SESSION.clear()
            root.destroy()


class StartupServiceTests(unittest.TestCase):
    """Chay tren khoa tam rieng trong HKCU, khong dung khoa Run that."""

    def setUp(self):
        self.base = "SOFTWARE\\KhanhToolTest_" + uuid.uuid4().hex
        for p in (
            mock.patch.object(startup_service, "_HIVES", {"HKCU": winreg.HKEY_CURRENT_USER}),
            mock.patch.object(startup_service, "RUN_KEY", self.base + "\\Run"),
            mock.patch.object(startup_service, "LEGACY_KEY", self.base + "\\RunDisabled"),
            mock.patch.object(startup_service, "APPROVED_KEY", self.base + "\\Approved"),
            mock.patch.object(startup_service, "RUN32_KEY", self.base + "\\Run32"),
            mock.patch.object(startup_service, "APPROVED32_KEY", self.base + "\\Approved32"),
            mock.patch.object(startup_service, "APPROVED_FOLDER_KEY", self.base + "\\ApprovedF"),
            mock.patch.object(startup_service, "_startup_folder", lambda _h: None),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._wipe)

    def _wipe(self):
        for sub in ("\\Run", "\\RunDisabled", "\\Approved",
                    "\\Run32", "\\Approved32", "\\ApprovedF", ""):
            try:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, self.base + sub,
                                   winreg.KEY_WOW64_64KEY)
            except FileNotFoundError:
                pass

    def _put(self, key, name, value, kind=winreg.REG_SZ):
        startup_service._set_value("HKCU", key, name, value, kind)

    def _state(self):
        return {e.name: e.enabled for e in startup_service.list_entries()}

    def test_disable_several_then_enable_all(self):
        for n in "ABC":
            self._put(startup_service.RUN_KEY, n, f"%X%\\{n}.exe", winreg.REG_EXPAND_SZ)
        before = startup_service._values("HKCU", startup_service.RUN_KEY)
        for e in startup_service.list_entries():
            startup_service.set_enabled(e, False)
        self.assertEqual(self._state(), {"A": False, "B": False, "C": False})
        for e in startup_service.list_entries():
            startup_service.set_enabled(e, True)
        self.assertEqual(self._state(), {"A": True, "B": True, "C": True})
        self.assertEqual(startup_service._values("HKCU", startup_service.RUN_KEY), before)

    def test_restores_items_disabled_by_old_version(self):
        self._put(startup_service.LEGACY_KEY, "Old", "old.exe")
        self._put(startup_service.LEGACY_KEY, "Other", "other.exe")
        old = next(e for e in startup_service.list_entries() if e.name == "Old")
        self.assertTrue(old.legacy)
        startup_service.set_enabled(old, True)
        self.assertEqual(self._state(), {"Old": True, "Other": False})
        startup_service.set_enabled(old, False)
        self.assertEqual(self._state(), {"Old": False, "Other": False})

    def test_32bit_and_folder_use_their_own_state_key(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(startup_service, "_HIVES", {"HKLM": winreg.HKEY_CURRENT_USER}), \
                mock.patch.object(startup_service, "_startup_folder", lambda _h: Path(d)):
            for n in ("App.lnk", "desktop.ini"):
                (Path(d) / n).write_text("x")
            self.assertEqual([e.name for e in startup_service.list_entries()], ["App.lnk"])
            for key in (startup_service.RUN_KEY, startup_service.RUN32_KEY):
                startup_service._set_value("HKLM", key, "Same", "a.exe", winreg.REG_SZ)

            def state():
                return {e.kind: e.enabled for e in startup_service.list_entries()}
            self.assertEqual(state(), {"run": True, "run32": True, "folder": True})
            for e in startup_service.list_entries():
                if e.kind != "run":
                    startup_service.set_enabled(e, False)
            self.assertEqual(state(), {"run": True, "run32": False, "folder": False})
            self.assertTrue((Path(d) / "App.lnk").exists())

    def test_exe_path(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "My App" / "run me.exe"
            exe.parent.mkdir()
            exe.write_text("x")
            self.assertEqual(startup_service.exe_path(f'"{exe}" /min'), str(exe))
            self.assertEqual(startup_service.exe_path(f"{exe} /min"), str(exe))
        self.assertEqual(startup_service.exe_path(r"C:\Not Here\a.exe -x y"), r"C:\Not Here\a.exe")
        self.assertTrue(startup_service.exe_path("rundll32.exe x.dll,Run").lower().endswith("system32\\rundll32.exe"))
        self.assertEqual(startup_service.exe_path(""), "")

    def test_publisher(self):
        f = startup_service.publisher_of
        self.assertEqual(f(r"C:\a.exe", {"status": "Valid", "signer": "Zalo"}), ("Zalo", True))
        self.assertFalse(f(r"C:\a.exe", {"status": "NotSigned", "company": "Microsoft"})[1])
        self.assertFalse(f(r"C:\a.exe", {"status": "HashMismatch"})[1])
        self.assertFalse(f(r"C:\a.exe", {"status": "Missing"})[1])
        self.assertIsNone(f(r"C:\a.exe", None)[1])
        # Chu ky cua Windows khong bao dam cho file ma rundll32 chay ho
        self.assertIsNone(f(r"C:\Windows\rundll32.exe", {"status": "Valid", "signer": "Microsoft"})[1])

    def test_task_toggle_quotes_name_and_reports_failure(self):
        item = startup_service.StartupEntry("", "\\Hang\\Cap nhat 'A", "", True, kind="task")
        with mock.patch.object(startup_service.runner, "ps") as ps:
            ps.return_value = mock.Mock(stdout="enabled=False", output="")
            startup_service.set_enabled(item, False)
            self.assertIn("Disable-ScheduledTask", ps.call_args[0][0])
            self.assertIn("TaskPath = '\\Hang\\'; TaskName = 'Cap nhat ''A' }", ps.call_args[0][0])
            self.assertFalse(item.enabled)
            ps.return_value = mock.Mock(stdout="", output="Access is denied")
            with self.assertRaises(OSError):
                startup_service.set_enabled(item, True)
            self.assertFalse(item.enabled)

    def test_boot_check(self):
        self.assertEqual(startup_service.boot_check(None)["level"], "unknown")
        self.assertEqual(startup_service.boot_check({"found": False})["level"], "info")
        c = startup_service.boot_check({"found": True, "time": "2026-12-24 08:05", "total": 108830, "main": 47030})
        self.assertEqual(c["value"], "109 giây")

    def test_reads_task_manager_state(self):
        self.assertTrue(startup_service.is_approved(None))
        self.assertTrue(startup_service.is_approved(b"\x06" + b"\0" * 11))
        self.assertFalse(startup_service.is_approved(b"\x03" + b"\0" * 11))


class DiskHealthTests(unittest.TestCase):
    def _level(self, **kw):
        return disk_health.evaluate({"model": "X", "size": 240e9, "health": "Healthy", **kw})["level"]

    def test_healthy_without_smart_is_not_ok(self):
        self.assertEqual(self._level(), "unknown")
        self.assertEqual(self._level(wear=0, temp=0), "unknown")

    def test_levels(self):
        self.assertEqual(self._level(wear=5, hours=1200, temp=35), "ok")
        self.assertEqual(self._level(predict=False), "ok")
        self.assertEqual(self._level(wear=85, hours=1), "warn")
        self.assertEqual(self._level(hours=1, read_bad=3), "warn")
        self.assertEqual(self._level(hours=1, health="Warning"), "warn")
        self.assertEqual(self._level(hours=1, predict=True), "bad")
        self.assertEqual(self._level(hours=1, health="Unhealthy"), "bad")

    def test_failed_command_never_reports_ok(self):
        for text in ("", "Access denied", "[broken"):
            self.assertEqual(disk_health.parse(text), [])
        self.assertNotIn("✅", "".join(disk_health.report_lines([])))


class EventHistoryTests(unittest.TestCase):
    def _levels(self, **data):
        d = event_history.normalize(data, 30)
        return d, {c["key"]: c for c in event_history.checks(d)}

    def test_codes(self):
        self.assertEqual(event_history.normalize_code("0x0000009f (0x03, 0x1)"), "0x0000009F")
        self.assertEqual(event_history.normalize_code("159"), "0x0000009F")
        self.assertEqual(event_history.normalize_code("0"), "")

    def test_bluescreen_is_not_counted_twice(self):
        d, c = self._levels(
            bsod=[{"time": "2026-12-01 10:02", "code": "0x0000009f (0x3)"}],
            power=[{"time": "2026-12-01 10:01", "code": "159"},     # cung lan voi 1001
                   {"time": "2026-12-05 08:00", "code": "26"},      # 1001 khong ghi
                   {"time": "2026-12-06 08:00", "code": "0"}])      # mat dien
        self.assertEqual([b["code"] for b in d["bsod"]], ["0x0000001A", "0x0000009F"])
        self.assertEqual(len(d["power"]), 1)
        self.assertEqual(c["bsod"]["level"], "warn")

    def test_usb_disk_errors_do_not_blame_internal_disk(self):
        ev = [{"id": 51, "dev": "\\Device\\Harddisk1\\DR3", "count": 9, "last": "2026-12-01 10:00"},
              {"id": 55, "dev": "D:", "count": 2, "last": "2026-12-01 10:00"}]
        inside = {"disks": [0], "letters": ["C:"]}
        _, c = self._levels(disk=[dict(e) for e in ev], internal=inside)
        self.assertEqual(c["disk_events"]["level"], "ok")
        self.assertIn("11", c["disk_events"]["note"])
        # Khong biet o nao la o trong -> khong duoc bo qua loi
        _, c = self._levels(disk=[dict(e) for e in ev], internal=None)
        self.assertEqual(c["disk_events"]["level"], "bad")
        _, c = self._levels(internal=inside, disk=[
            {"id": 7, "dev": "\\Device\\Harddisk0\\DR0", "count": 1, "last": "2026-12-01 10:00"}])
        self.assertEqual(c["disk_events"]["level"], "bad")

    def test_unreadable_log_is_unknown(self):
        self.assertEqual({c["level"] for c in event_history.checks(None)}, {"unknown"})
        _, c = self._levels(errors={"disk": "denied"})
        self.assertEqual(c["disk_events"]["level"], "unknown")
        self.assertEqual(c["bsod"]["level"], "ok")

    def test_reports_short_log(self):
        d, _ = self._levels(oldest={"System": "2000-01-01 00:00"})
        self.assertEqual(event_history.coverage_note(d), "")
        now = event_history.datetime.now().strftime("%Y-%m-%d %H:%M")
        d, _ = self._levels(oldest={"System": now})
        self.assertIn("System", event_history.coverage_note(d))


class BatteryTests(unittest.TestCase):
    XML = """<BatteryReport xmlns="http://schemas.microsoft.com/battery/2012"><Batteries><Battery>
      <Id>DELL X</Id><Manufacturer>SMP</Manufacturer><DesignCapacity>50000</DesignCapacity>
      <FullChargeCapacity>{}</FullChargeCapacity><CycleCount>321</CycleCount></Battery></Batteries></BatteryReport>"""

    def test_wear(self):
        for full, level in ((49000, "ok"), (35000, "warn"), (20000, "bad"), (0, "unknown")):
            c = battery_health.checks(battery_health.parse(self.XML.format(full)))[0]
            self.assertEqual(c["level"], level)
        c = battery_health.checks(battery_health.parse(self.XML.format(35000)))[0]
        self.assertIn("chai 30%", c["value"])
        self.assertIn("321 lần sạc", c["note"])

    def test_no_battery_is_not_an_error(self):
        self.assertEqual(battery_health.checks([])[0]["level"], "info")
        self.assertEqual(battery_health.checks(None)[0]["level"], "unknown")


class SecurityTests(unittest.TestCase):
    def _c(self, **d):
        return {c["key"]: c for c in security_status.checks(d)}

    def test_antivirus(self):
        self.assertEqual(self._c(antivirus=[{"name": "D", "state": 0x061100}])["antivirus"]["level"], "ok")
        self.assertEqual(self._c(antivirus=[{"name": "D", "state": 0x061110}])["antivirus"]["level"], "warn")
        self.assertEqual(self._c(antivirus=[{"name": "D", "state": 0x060100}])["antivirus"]["level"], "bad")

    def test_bitlocker_warns_about_recovery_key(self):
        vol = {"drive": "C:", "conversion": 1, "protection": 0, "locked": False, "recovery": 0}
        c = self._c(bitlocker=[vol])["bitlocker"]
        self.assertIn("chưa bật bảo vệ", c["value"])
        self.assertIn("chưa có khoá khôi phục", c["note"])
        self.assertEqual(self._c(bitlocker=[{**vol, "conversion": 0}])["bitlocker"]["note"], "")

    def test_windows_update(self):
        now = datetime(2026, 12, 24)
        f = security_status._updates
        self.assertEqual(f({"last": "2026-12-15"}, now)[:2],
                         ("ok", "Cập nhật gần nhất 15/12/2026 (9 ngày trước)"))
        self.assertEqual(f({"last": "2026-08-01"}, now)[0], "warn")
        self.assertEqual(f({"last": ""}, now)[0], "unknown")
        level, value, note = f({"last": "2026-12-15", "disabled": True,
                                "failed": [{"title": "KB1", "code": "0x80070643"}]}, now)
        self.assertEqual(level, "warn")
        self.assertIn("1 bản cài lỗi", value)
        self.assertIn("0x80070643", note)
        self.assertIn("đang bị tắt", note)

    def test_nothing_read_is_unknown(self):
        self.assertEqual({c["level"] for c in security_status.checks(None)}, {"unknown"})


class HealthScoreTests(unittest.TestCase):
    def _checks(self, **levels):
        keys = {k: "ok" for k in health_score.POINTS} | levels
        return [{"key": k, "title": k, "level": v, "value": "v", "note": ""} for k, v in keys.items()]

    def _snap(self, taken="2026-12-24 10:00", free=10, startup=9, **levels):
        ch = self._checks(**levels)
        return {"taken": taken, "checks": ch, "score": health_score.score(ch), "disks": [],
                "coverage": "", "metrics": {"free": free * 1024**3, "startup_apps": startup, "devices": 0}}

    def test_score(self):
        self.assertEqual(health_score.score(self._checks())["value"], 100)
        s = health_score.score(self._checks(battery="warn", bsod="bad"))
        self.assertEqual(s["value"], 78)
        self.assertEqual([m["points"] for m in s["minus"]], [15, 7])
        self.assertEqual(health_score.score(self._checks(disk="bad"))["grade"], "Kém")

    def test_unknown_is_skipped_not_good(self):
        s = health_score.score(self._checks(disk="unknown"))
        self.assertEqual(s["skipped"], ["disk"])
        s = health_score.score(self._checks(**{k: "unknown" for k in health_score.POINTS}))
        self.assertIsNone(s["value"])

    def test_only_worst_disk_counts(self):
        ch = self._checks(disk="warn") + self._checks(disk="warn")[:1]
        self.assertEqual(health_score.score(ch)["value"], 85)

    def test_compare(self):
        before = self._snap(antivirus="bad", free=5, startup=12)
        rows = {r["label"]: r["trend"] for r in health_score.compare(before, self._snap(free=40, startup=12))}
        self.assertEqual(rows["Điểm sức khoẻ"], "better")
        self.assertEqual(rows["Dung lượng trống ổ hệ thống"], "better")
        self.assertEqual(rows["App khởi động cùng Windows"], "same")
        self.assertEqual(rows["antivirus"], "better")
        # Hai lan do khac so muc doc duoc: khong so diem
        rows = [r["label"] for r in health_score.compare(self._snap(disk="unknown"), self._snap())]
        self.assertNotIn("Điểm sức khoẻ", rows)

    def test_before_snapshot_roundtrip_and_expiry(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(health_score, "before_path", lambda: Path(d) / "x" / "b.json"):
            self.assertIsNone(health_score.load_before())
            snap = self._snap(taken=event_history.datetime.now().strftime("%Y-%m-%d %H:%M"))
            health_score.save_before(snap)
            self.assertEqual(health_score.load_before(), snap)
            health_score.save_before(self._snap(taken="2020-01-01 10:00"))
            self.assertIsNone(health_score.load_before())
            health_score.before_path().write_text("[1]", encoding="utf-8")
            self.assertIsNone(health_score.load_before())

    def test_report_html_is_escaped(self):
        snap = self._snap()
        snap["checks"][0].update(value="<script>", note="Kiểm tra RAM: [🔋 mdsched]")
        out = health_section(snap, self._snap(taken="2026-12-24 09:00", firewall="warn"))
        self.assertNotIn("<script>", out)
        self.assertNotIn("mdsched", out)
        self.assertIn("So sánh trước và sau", out)
        self.assertNotIn("So sánh trước và sau", health_section(snap, None))


class OpenFileTests(unittest.TestCase):
    def test_open_url_only_accepts_web_links(self):
        from khanh_tool.core import system
        with mock.patch.object(system.subprocess, "Popen") as popen:
            for bad in ("", "file:///C:/a.exe", r"C:\a.exe", 'https://a.vn/" /select,C:'):
                self.assertFalse(system.open_url(bad), bad)
            popen.assert_not_called()
            self.assertTrue(system.open_url("https://a.vn/x?q=1,2&b=3"))
            self.assertTrue(popen.call_args[0][0].endswith('" "https://a.vn/x?q=1,2&b=3"'))

    def test_path_is_quoted_and_missing_file_is_reported(self):
        from khanh_tool.core import system
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(system.subprocess, "Popen") as popen:
            f = Path(d) / "BanGiao_Khách A, B.html"
            with self.assertRaises(OSError):
                system.open_like_double_click(f)
            popen.assert_not_called()
            f.write_text("x", encoding="utf-8")
            system.open_like_double_click(f)
            self.assertTrue(popen.call_args[0][0].endswith(f'" "{f.resolve()}"'))


class OptimizeUndoTests(unittest.TestCase):
    """Khoa registry tam trong HKCU va lenh gia lap, khong doi cai dat that."""

    def setUp(self):
        self.key = "SOFTWARE\\KhanhToolTest_" + uuid.uuid4().hex
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self._wipe)
        regs = [("reg", "HKCU", self.key, n) for n in ("A", "B")]
        for p in (
            mock.patch.object(optimize_undo, "store_path",
                              lambda: Path(self.dir.name) / "undo.json"),
            mock.patch.dict(optimize_undo.TARGETS, {"t_reg": regs, "t_svc": [("svc", "X")],
                                                    "t_plans": [("plans",)]}),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.default = mock.Mock(return_value=True)

    def _wipe(self):
        try:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, self.key, winreg.KEY_WOW64_64KEY)
        except FileNotFoundError:
            pass

    def _put(self, name, value, kind=winreg.REG_DWORD):
        optimize_undo._reg_write({"exists": True, "kind": kind, "value": value},
                                 "HKCU", self.key, name)

    def _get(self, name):
        return optimize_undo._reg_value("HKCU", self.key, name)

    def _run(self, key, change):
        self.assertTrue(optimize_undo.before_run(key))
        change()
        optimize_undo.after_run(key)

    def _undo(self, key):
        return optimize_undo.restore(key, self.default, lambda _m: None)

    def test_every_setting_action_is_covered(self):
        acts = {a.key for a in optimize_catalog() if a.can_revert}
        keys = {k for k in optimize_undo.TARGETS if not k.startswith("t_")}
        # Go app khong co "gia tri cu" de luu
        self.assertEqual(acts - keys, {"debloat_onedrive"})
        self.assertEqual(keys - acts, set())

    def test_restores_old_value_and_removes_added_value(self):
        self._put("A", 0x80000002)
        self._run("t_reg", lambda: (self._put("A", 1), self._put("B", 1)))
        self.assertTrue(self._undo("t_reg"))
        self.assertEqual(self._get("A"), (0x80000002, winreg.REG_DWORD))
        self.assertIsNone(self._get("B"))
        self.default.assert_not_called()
        self.assertIsNone(optimize_undo.get_record("t_reg"))

    def test_restores_multi_string(self):
        old = ["C:\\pagefile.sys 1024 4096", "D:\\pagefile.sys 0 0"]
        self._put("A", old, winreg.REG_MULTI_SZ)
        self._run("t_reg", lambda: self._put("A", ["?:\\pagefile.sys"], winreg.REG_MULTI_SZ))
        self.assertTrue(self._undo("t_reg"))
        self.assertEqual(self._get("A"), (old, winreg.REG_MULTI_SZ))

    def test_running_twice_keeps_original(self):
        self._put("A", 7)
        for _ in range(2):
            self._run("t_reg", lambda: self._put("A", 0))
        self.assertTrue(self._undo("t_reg"))
        self.assertEqual(self._get("A")[0], 7)

    def test_change_made_outside_tool_becomes_new_original(self):
        self._put("A", 7)
        self._run("t_reg", lambda: self._put("A", 0))
        self._put("A", 5)
        self._run("t_reg", lambda: self._put("A", 0))
        self.assertTrue(self._undo("t_reg"))
        self.assertEqual(self._get("A")[0], 5)

    def test_no_record_or_other_machine_uses_default(self):
        self.assertTrue(self._undo("t_reg"))
        self.default.assert_called_once()
        self._run("t_reg", lambda: None)
        with mock.patch.dict("os.environ", {"COMPUTERNAME": "MAY-KHAC"}):
            self.assertIsNone(optimize_undo.get_record("t_reg"))

    def test_unreadable_part_uses_default_then_known_values(self):
        self._put("A", 7)
        real = optimize_undo._reg_read
        with mock.patch.dict(optimize_undo._READ, {
                "reg": lambda h, p, n: None if n == "B" else real(h, p, n)}):
            self.assertFalse(optimize_undo.before_run("t_reg"))
        self.default.side_effect = lambda _log: self._put("A", 1) or True
        self.assertTrue(self._undo("t_reg"))
        self.default.assert_called_once()
        self.assertEqual(self._get("A")[0], 7)

    def test_failed_restore_is_reported_and_record_kept(self):
        self._put("A", 7)
        self._run("t_reg", lambda: self._put("A", 0))
        with mock.patch.dict(optimize_undo._WRITE, {"reg": lambda *_a: None}):
            self.assertFalse(self._undo("t_reg"))
        self.assertIsNotNone(optimize_undo.get_record("t_reg"))

    def test_service_start_type_and_running_state(self):
        svc = {"exists": True, "start": "delayed-auto", "running": True}
        now = dict(svc)

        def cmd(args, timeout=None):
            if args[1] == "config":
                now["start"] = args[4]
            elif args[1] == "start":
                now["running"] = True
            return mock.Mock(ok=True, stdout="")
        with mock.patch.dict(optimize_undo._READ, {"svc": lambda _n: dict(now)}), \
                mock.patch.object(optimize_undo.runner, "cmd", cmd):
            self._run("t_svc", lambda: now.update(start="disabled", running=False))
            self.assertTrue(self._undo("t_svc"))
            self.assertEqual(now, svc)
            # May da tat san dich vu: hoan tac khong duoc bat len
            now.update(start="disabled", running=False)
            self._run("t_svc", lambda: None)
            self.assertTrue(self._undo("t_svc"))
            self.assertEqual((now["start"], now["running"]), ("disabled", False))

    def test_only_deletes_power_plan_created_by_tool(self):
        a, b, new = (str(uuid.uuid4()) for _ in range(3))
        st = {"schemes": [a, b], "active": b}

        def cmd(args, timeout=None):
            if args[1] == "/setactive":
                st["active"] = args[2]
            elif args[1] == "/delete":
                self.assertNotEqual(args[2], st["active"])
                st["schemes"].remove(args[2])
            out = st["active"] if args[1] == "/getactivescheme" else "\n".join(st["schemes"])
            return mock.Mock(ok=True, stdout=out)
        with mock.patch.object(optimize_undo.runner, "cmd", cmd):
            self._run("t_plans", lambda: st["schemes"].append(new))
            st["active"] = new
            self.assertTrue(self._undo("t_plans"))
        self.assertEqual(st, {"schemes": [a, b], "active": b})

    def test_ultimate_plan_uses_one_fixed_guid(self):
        from khanh_tool.core.optimize_catalog import ULTIMATE_GUID
        self.assertEqual(str(uuid.UUID(ULTIMATE_GUID)), ULTIMATE_GUID)
        acts = {a.key: a for a in optimize_catalog()}
        for key in ("ultimate_perf", "set_high_perf"):
            self.assertIn(ULTIMATE_GUID, acts[key].script, key)
            self.assertNotIn("{{", acts[key].script, key)

    def test_event_log_cleanup_is_limited_and_not_marked_safe(self):
        act = next(a for a in optimize_catalog() if a.key == "cleanup_event_logs")
        self.assertEqual(act.risk, "warn")
        self.assertEqual(act.describe(), ["wevtutil cl Application && wevtutil cl System"])


if __name__ == "__main__":
    unittest.main()
