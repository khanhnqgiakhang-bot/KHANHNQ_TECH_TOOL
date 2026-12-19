"""Test toi thieu cho cac phan logic quan trong. Chay: python -m unittest -v (tu thu muc goc)."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from khanh_tool.core import updater
from khanh_tool.core.models import CmdAction, OptAction, PsAction
from khanh_tool.core.optimize_catalog import optimize_catalog
from khanh_tool.features.docx import engine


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
        self.assertLess(s.index("Script cap nhat da khoi dong"), s.index("Copy-Item"))
        self.assertLess(s.index("Test-Path $srcExe"), s.index("Copy-Item"))
        self.assertIn("p''q", s)

    def test_work_dir_is_writable(self):
        base = updater.update_work_dir()
        self.assertTrue(base.is_dir())

    def test_download_rejects_bad_hosts(self):
        for url in ("http://github.com/a.zip", "https://evil.com/a.zip",
                    "https://github.com.evil.com/a.zip"):
            with self.assertRaises(updater.UpdateError, msg=url):
                updater.download_asset(url, Path(tempfile.gettempdir()) / "kt_x.zip")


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
            t._ho_hw_cache = {"cpu": ["<i>"], "sw": ["APP|<b>|1|A&B"]}
            SESSION.clear()
            session_record("system", "<img>", "success", "d")
            html = t._ho_build_html()
            self.assertNotIn("<script>x", html)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("GOIY", html)
            self.assertNotIn("<img>", html)
            self.assertIn("A&amp;B", html)
        finally:
            SESSION.clear()
            root.destroy()


if __name__ == "__main__":
    unittest.main()
