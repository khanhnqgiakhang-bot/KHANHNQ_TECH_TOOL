#!/usr/bin/env python3
"""Chuyển file Office có macro sang bản sạch, không thực thi macro.

HAI CHẾ ĐỘ
----------
1. Mặc định (``deep=False``): bỏ VBA macro VÀ customUI/Ribbon callback gọi macro.
   .docm -> .docx, .docx -> ..._sach.docx, .xlsm -> .xlsx.
2. ``deep=True``: trên nền chế độ 1, xóa thêm OLE/ActiveX, DDE, link ngoài
   (kể cả hyperlink web) và metadata/docProps/customXml/comments.

customUI phải đi cùng VBA ở cả hai chế độ: nếu chỉ xóa vbaProject.bin mà giữ
``<customUI onLoad="OnRibbonLoad">``, Word sẽ báo "macro can't be found or has
been disabled because of your macro security settings" ngay khi mở file.

NGUYÊN TẮC AN TOÀN
------------------
- Không bao giờ mở file bằng Microsoft Word / LibreOffice / win32com.
- Không thực thi, giải mã hay "chạy thử" macro.
- File đầu vào được xem như một kho lưu trữ ZIP/OOXML dữ liệu thô.
- File gốc không đổi: ghi qua .tmp, kiểm chứng xong mới os.replace.
- Ngoài ra có luồng cách ly (``--scan-drive --backup-root`` / ``quarantine_convert``):
  dời bản gốc vào backup, dọn từ bản backup, trả file sạch về đúng chỗ; lỗi thì
  khôi phục bản gốc. Đây là luồng duy nhất chủ động dời file gốc, phải xác nhận với user.
- "Sạch" ở chế độ 1 chỉ có nghĩa là hết VBA. Chế độ 2 giảm bề mặt tấn công
  nhưng không thể đảm bảo 100% nếu virus đã sửa nội dung document/sheet.

Không cần thư viện ngoài; chỉ dùng Python 3.9+ chuẩn.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import json
import os
import re
import shutil
import string
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import freeze_support
from pathlib import Path
from xml.etree import ElementTree as ET

from . import deep_clean  # noqa: F401  (module phu troc trong cung package)

# Một số console Windows không nhận diện được tiếng Việt khi bị redirect.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _name_parts(path: str | Path) -> tuple[str, str]:
    """Tách (tên gốc, đuôi) của file Office, bỏ dấu chấm/cách thừa ở cuối tên.

    Windows cho phép tạo tên như ``bao-cao.docx.`` qua đường dẫn ``\\\\?\\``.
    ``Path.suffix()`` trả về ``'.'`` cho tên đó nên tool từng bỏ qua im lặng;
    dùng hàm này ở mọi chỗ phân loại đuôi để vẫn nhận diện được file.
    """
    name = os.path.basename(os.fspath(path).replace("/", "\\"))
    core = name.rstrip(" .")
    p = Path(core)
    return p.stem, p.suffix.lower()


def _office_ext(path: str | Path) -> str:
    """Đuôi Office chuẩn, không bị dấu chấm thừa ở cuối tên làm sai."""
    return _name_parts(path)[1]



MACRO_MAIN_TYPES = {
    "application/vnd.ms-word.document.macroEnabled.main+xml":
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml":
        "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
}

VBA_PARTS = {
    "word/vbaproject.bin",
    "word/vbadata.xml",
    # rels của một part nằm trong thư mục _rels cạnh nó.
    "word/_rels/vbaproject.bin.rels",
    "word/_rels/vbadata.xml.rels",
    # Giữ thêm dạng đường dẫn phẳng để đề phòng file không chuẩn.
    "word/vbaproject.bin.rels",
    "word/vbadata.xml.rels",
}
VBA_PART_SUFFIXES = (
    "/vbaproject.bin", "/vbadata.xml", "/vbaprojectsignature.bin",
    # .rels của part VBA cũng phải đi theo part — nếu không nó sống lại và
    # khâu tự kiểm chứng sẽ fail. Excel nằm ở xl/, Word ở word/.
    "/vbaproject.bin.rels", "/vbadata.xml.rels",
    "/vbaprojectsignature.bin.rels",
)

# Macro Excel 4.0 (XLM) nằm ở sheet riêng, không phải VBA — phải xóa ở cả
# hai chế độ nếu không "hết VBA" vẫn còn macro tự chạy (Auto_Open).
XLM_PART_MARKERS = (
    "/xl/macrosheets/", "/xl/dialogsheets/", "/xl/intlmacrosheets/",
)


def _is_xlm_part(name: str) -> bool:
    n = "/" + name.lower().replace("\\", "/")
    return any(marker in n for marker in XLM_PART_MARKERS)


def _is_xlm_relationship(rel_type: str | None) -> bool:
    if not rel_type:
        return False
    v = rel_type.lower()
    return any(marker in v for marker in ("macrosheet", "dialogsheet", "intlmacrosheet"))

DOCX_MAIN_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)
XLSX_MAIN_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
)

# Excel macro-enabled dùng content-type riêng; đổi sang bản thường.
EXCEL_MAIN_TYPES = {
    "application/vnd.ms-excel.sheet.macroEnabled.main+xml": XLSX_MAIN_TYPE,
    "application/vnd.ms-excel.template.macroEnabled.main+xml": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml"
    ),
}
ALL_MAIN_TYPES = {**MACRO_MAIN_TYPES, **EXCEL_MAIN_TYPES}

SUPPORTED_INPUT_EXTS = frozenset({".docm", ".docx", ".xlsm", ".xlsx"})
# Chỉ báo cáo "chưa hỗ trợ" để người dùng biết, không tự ý đụng vào.
UNSUPPORTED_OFFICE_EXTS = frozenset({
    ".doc", ".dot", ".dotm", ".xls", ".xlt", ".xlsb", ".xltx",
    ".xltm", ".ppt", ".pptx", ".pptm",
})


class ConversionError(Exception):
    """Lỗi chuyển đổi an toàn, có thể hiển thị cho người dùng."""
    pass


def _serialize(root: ET.Element, ns_uri: str) -> bytes:
    """Ghi XML với namespace mặc định, giữ đúng style của file OOXML gốc."""
    xml = ET.tostring(root, encoding="unicode")
    xml = xml.replace(f'xmlns:ns0="{ns_uri}"', f'xmlns="{ns_uri}"')
    xml = xml.replace("ns0:", "")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + xml
    ).encode("utf-8")


def _is_vba_content_type(value: str | None) -> bool:
    if not value:
        return False
    v = value.lower()
    return "vbaproject" in v or "vbadata" in v or "vba" == v


def _is_vba_part(name: str) -> bool:
    return name.lower() in VBA_PARTS or name.lower().endswith(VBA_PART_SUFFIXES)


def _is_vba_relationship(rel_type: str | None) -> bool:
    if not rel_type:
        return False
    v = rel_type.lower()
    return "vbaproject" in v or "vbadata" in v


def _is_custom_ui_part(name: str) -> bool:
    """Ribbon/customUI — nơi chứa callback (onLoad/onAction) gọi macro VBA.

    Nằm ở ``customUI/customUI.xml`` (Word/Excel), đôi khi ``customUI14.xml``
    hoặc ``xl/customUI.xml``. Phải xóa cùng VBA ở cả hai chế độ.
    """
    n = "/" + name.lower().replace("\\", "/")
    return (
        "/customui/" in n
        or n.endswith("/customui.xml")
        or n.endswith("/customui14.xml")
    )


def _is_custom_ui_relationship(rel_type: str | None) -> bool:
    if not rel_type:
        return False
    v = rel_type.lower()
    return "ui/extensibility" in v or "customui" in v


def _validate_member_name(name: str) -> None:
    """Từ chối tên thành viên ZIP không an toàn / không chuẩn OOXML.

    Entry thư mục (kết thúc bằng '/', ví dụ '_rels/') là hợp lệ trong ZIP/OOXML
    và có thật trong tài liệu Word đời cũ — không được nhầm với segment rỗng.
    """
    if not name or name.startswith("/") or "\\" in name:
        raise ConversionError(f"Tên thành viên ZIP không hợp lệ: {name!r}")
    if "//" in name:
        raise ConversionError(f"Tên thành viên ZIP không hợp lệ: {name!r}")
    core = name[:-1] if name.endswith("/") else name
    if not core:
        raise ConversionError(f"Tên thành viên ZIP không hợp lệ: {name!r}")
    segments = core.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        raise ConversionError(f"Tên thành viên ZIP không hợp lệ: {name!r}")


def _read_content_types(data: bytes, removed_parts: frozenset[str] | set[str] = (),
                        members: tuple[str, ...] | list[str] = ()
                        ) -> tuple[bytes, bool]:
    """Xóa VBA content-type và Override của part bị xóa, đổi main type.

    Trả về (xml, changed). ``removed_parts`` dùng ở chế độ dọn sâu.
    """
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ConversionError(f"[Content_Types].xml không hợp lệ: {exc}") from exc

    changed = False
    removed_extensions: set[str] = set()
    deleted = frozenset(p.lower() for p in removed_parts)

    for child in list(root):
        tag = child.tag.rsplit("}", 1)[-1]
        ctype = child.get("ContentType", "")

        if tag == "Override":
            part = child.get("PartName", "").lstrip("/")
            if (_is_vba_part(part) or _is_vba_content_type(ctype)
                    or (deleted and part.lower() in deleted)):
                root.remove(child)
                changed = True
                continue
            if ctype in ALL_MAIN_TYPES:
                child.set("ContentType", ALL_MAIN_TYPES[ctype])
                changed = True

        elif tag == "Default":
            if _is_vba_content_type(ctype):
                ext = (child.get("Extension") or "").lower()
                root.remove(child)
                changed = True
                if ext:
                    removed_extensions.add(ext)

    # Nếu một extension từng gắn với VBA vẫn còn phần dùngextension khác,
    # cấp cho nó content-type trung tính để kho lưu trữ không bị hỏng.
    for ext in removed_extensions:
        already = any(
            child.tag.rsplit("}", 1)[-1] == "Default"
            and (child.get("Extension") or "").lower() == ext
            for child in root
        )
        needed = any(name.lower().endswith(f".{ext}") for name in members)
        if needed and not already:
            ET.SubElement(root, f"{{{CONTENT_TYPES_NS}}}Default",
                          Extension=ext, ContentType="application/octet-stream")
            changed = True

    return _serialize(root, CONTENT_TYPES_NS), changed


_SHEET_RID = re.compile(
    r"<sheet\b[^>]*\b(?:[\w.-]+:)?id\s*=\s*[\"']([^\"']+)[\"'][^>]*/>", re.I)
_AUTO_OPEN = re.compile(
    r"<definedName\b[^>]*\bname\s*=\s*[\"'](?:_xlnm\.)?Auto_Open[\"'][^>]*>"
    r".*?</definedName\s*>", re.I | re.S)
# localSheetId là chỉ số 0-based vào danh sách <sheets> (cả macro sheet).
# Khi gỡ <sheet> của XLM, mọi chỉ số sau nó phải dịch lại nếu không definedName
# trỏ nhầm sheet hoặc ra ngoài phạm vi -> Excel báo repair.
_LOCAL_SHEET_ID = re.compile(
    r"<(?:[\w.-]+:)?definedName\b[^>]*\blocalSheetId\s*=\s*[\"'](\d+)[\"'][^>]*>"
    r".*?</(?:[\w.-]+:)?definedName\s*>", re.I | re.S)
# activeTab là chỉ số 0-based của sheet đang mở. Nếu trỏ vào macro sheet vừa bị
# gỡ, Excel sẽ repair workbook dù các <sheet> đã đúng.
_ACTIVE_TAB = re.compile(
    r"(\bactiveTab\s*=\s*[\"'])(\d+)([\"'])", re.I)
_SHEET_WITH_RID = re.compile(
    r"<sheet\b(?=[^>]*\b(?:[\w.-]+:)?id\s*=\s*[\"']([^\"']+)[\"'])"
    r"(?=[^>]*\bname\s*=\s*[\"']([^\"']*)[\"'])[^>]*/>", re.I)
_DEFINED_NAME = re.compile(
    r"<(?:[\w.-]+:)?definedName\b[^>]*>.*?</(?:[\w.-]+:)?definedName\s*>",
    re.I | re.S)


def _references_sheet(body: str, sheet: str) -> bool:
    """True nếu nội dung definedName trỏ tới sheet (không phải link ngoài)."""
    if re.search(r"\[\d+\]", body):
        # [1]Sheet!A1 là tham chiếu sang workbook khác — phải giữ nguyên.
        return False
    name = re.escape(sheet)
    return re.search(rf"(?<![\w.])'?{name}'?!", body, re.I) is not None


def _reindex_local_sheet_ids(text: str, removed_indices: list[int]) -> str:
    """Bỏ definedName trỏ vào sheet đã xóa, dịch chỉ số của các sheet sau nó."""
    if not removed_indices:
        return text
    removed = set(removed_indices)

    def fix(match: re.Match) -> str:
        index = int(match.group(1))
        if index in removed:
            return ""
        new_index = index - sum(1 for r in removed_indices if r < index)
        if new_index == index:
            return match.group(0)
        whole = match.group(0)
        start = match.start(1) - match.start()
        end = match.end(1) - match.start()
        return whole[:start] + str(new_index) + whole[end:]

    return _LOCAL_SHEET_ID.sub(fix, text)


def _read_relationships(data: bytes, part_name: str,
                        removed_parts: frozenset[str] | set[str] = ()
                        ) -> tuple[bytes, bool, set[str]]:
    """Bỏ relationship VBA/customUI/XLM hoặc trỏ tới part sắp bị xóa.

    Trả về (xml, changed, removed_rids). rId là cục bộ theo từng part.
    """
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ConversionError(f"{part_name} không hợp lệ: {exc}") from exc

    owner = deep_clean.rels_owner(part_name)
    deleted = frozenset(p.lower() for p in removed_parts)
    removed: set[str] = set()
    changed = False
    for child in list(root):
        if child.tag.rsplit("}", 1)[-1] != "Relationship":
            continue
        rel_type = child.get("Type")
        target = deep_clean.resolve_target(owner, child.get("Target") or "")
        if (_is_vba_relationship(rel_type) or _is_custom_ui_relationship(rel_type)
                or _is_xlm_relationship(rel_type)
                or (deleted and target in deleted)):
            rid = child.get("Id") or ""
            if rid:
                removed.add(rid)
            root.remove(child)
            changed = True

    return _serialize(root, RELATIONSHIPS_NS), changed, removed


def strip_xlm_workbook_refs(data: bytes, removed_rids: set[str]) -> tuple[bytes, bool]:
    """Gỡ <sheet> XLM, Auto_Open và sửa localSheetId bị lệch sau khi gỡ sheet."""
    text = data.decode("utf-8-sig")
    changed = False

    # Xác định vị trí 0-based của các sheet bị xóa TRƯỚC khi dùng regex xóa chúng.
    removed_indices = [
        index for index, match in enumerate(_SHEET_RID.finditer(text))
        if match.group(1) in removed_rids
    ]
    # definedName ở cấp workbook (không có localSheetId) cũng có thể trỏ tới
    # sheet macro vừa bị gỡ — để lại sẽ thành tham chiếu treo, Excel repair.
    removed_names = {
        match.group(2) for match in _SHEET_WITH_RID.finditer(text)
        if match.group(1) in removed_rids
    }

    def drop_sheet(match: re.Match) -> str:
        nonlocal changed
        if match.group(1) in removed_rids:
            changed = True
            return ""
        return match.group(0)

    text = _SHEET_RID.sub(drop_sheet, text)
    cleaned = _AUTO_OPEN.sub("", text)
    if cleaned != text:
        changed = True
        text = cleaned
    if removed_names:
        cleaned = _DEFINED_NAME.sub(
            lambda m: "" if any(_references_sheet(m.group(0), name)
                                for name in removed_names) else m.group(0),
            text,
        )
        if cleaned != text:
            changed = True
            text = cleaned
    if removed_indices:
        cleaned = _reindex_local_sheet_ids(text, removed_indices)
        if cleaned != text:
            changed = True
            text = cleaned
        # Dịch activeTab giống localSheetId; nếu sheet đang mở bị xóa thì chọn
        # sheet đầu tiên còn lại (0) để workbook luôn có tab hợp lệ.
        removed = set(removed_indices)

        def fix_active_tab(match: re.Match) -> str:
            nonlocal changed
            index = int(match.group(2))
            if index in removed:
                new = 0
            else:
                new = index - sum(1 for r in removed_indices if r < index)
            if new == index:
                return match.group(0)
            changed = True
            return f"{match.group(1)}{new}{match.group(3)}"

        text = _ACTIVE_TAB.sub(fix_active_tab, text)
    return (text.encode("utf-8") if changed else data), changed


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _dropped_part(name: str, deep: bool) -> bool:
    """Part bị xóa ở chế độ đang chạy — chỉ dựa vào tên, không đọc nội dung."""
    return bool(
        _is_vba_part(name) or _is_custom_ui_part(name) or _is_xlm_part(name)
        or (deep and deep_clean.is_deep_dangerous_part(name))
    )


def _same_path(a: Path, b: Path) -> bool:
    """True nếu hai đường dẫn trỏ cùng một file (kể cả qua symlink/viết hoa)."""
    # Đường nhanh cho trường hợp phổ biến: cùng chuỗi sau khi chuẩn hoá.
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    try:
        if a.resolve() == b.resolve():
            return True
    except OSError:
        pass
    try:
        if a.exists() and b.exists() and os.path.samefile(a, b):
            return True
    except OSError:
        pass
    return str(a.resolve()).casefold() == str(b.resolve()).casefold()


def convert_one(src: Path, dst: Path, *, force: bool = False,
                max_uncompressed_mb: int = 512, deep: bool = False,
                allow_other_ext: bool = False,
                compute_hashes: bool = True) -> dict:
    """Chuyển một file Office có macro sang bản sạch. Trả về báo cáo chi tiết.

    deep=False: chỉ bỏ VBA. deep=True: bỏ thêm OLE/DDE/link/metadata.
    """
    if not src.is_file():
        raise ConversionError(f"Không tìm thấy file: {src}")
    if _same_path(src, dst):
        raise ConversionError("Đích trùng file gốc — từ chối ghi đè bản gốc.")
    ext = _office_ext(src)
    if ext not in SUPPORTED_INPUT_EXTS and not allow_other_ext:
        raise ConversionError(
            f"{src.name} không phải .docm/.docx/.xlsm/.xlsx. "
            "Dùng --allow-other-ext nếu chắc chắn."
        )
    if dst.exists() and not force:
        raise ConversionError(f"File đầu ra đã tồn tại: {dst} (dùng --force để ghi đè)")

    report: dict = {
        "input": str(src),
        "output": str(dst),
        "removed_parts": [],
        "changed_parts": [],
        "deep_removed": [],
        "kind": "",
        "mode": "deep" if deep else "vba",
        "duplicate_parts": [],
        "sha256_input": _sha256(src) if compute_hashes else "",
        "sha256_output": "",
    }

    limit = max_uncompressed_mb * 1024 * 1024

    with zipfile.ZipFile(src, "r") as zin:
        infos = zin.infolist()
        names = [i.filename for i in infos]
        # Một số file Word thật có 2 entry customUI/customUI.xml. Vì customUI
        # (cùng VBA/XLM) bị xóa ở MỌI chế độ, trùng tên ở nhóm này vô hại —
        # nhưng chỉ khi MỌI bản trùng đều thuộc nhóm bị xóa. Trùng tên ở part
        # được giữ lại vẫn từ chối (fail-closed), không âm thầm chọn bản nào.
        dropped_parts = {name for name in names if _dropped_part(name, deep)}
        first_by_key: dict[str, str] = {}
        duplicate_dropped: set[str] = set()
        for info in infos:
            name = info.filename
            _validate_member_name(name)
            if info.flag_bits & 0x1:
                raise ConversionError(f"Entry ZIP được mã hóa: {name} — từ chối xử lý.")
            key = name.casefold()
            if key in first_by_key:
                first = first_by_key[key]
                if name in dropped_parts and first in dropped_parts:
                    duplicate_dropped.add(name)
                    continue
                raise ConversionError(
                    f"Tên thành viên ZIP trùng nhau: {name!r} — từ chối xử lý."
                )
            first_by_key[key] = name

        total = sum(i.file_size for i in infos)
        if total > limit:
            raise ConversionError(
                f"Tổng dung lượng giải nén {total / 1048576:.1f} MB vượt ngưỡng "
                f"{max_uncompressed_mb} MB — từ chối xử lý file đáng ngờ."
            )

        if "[Content_Types].xml" not in names:
            raise ConversionError("Không phải tài liệu OOXML hợp lệ (thiếu [Content_Types].xml).")
        lower_names = {n.lower(): n for n in names}
        if "word/document.xml" in lower_names:
            kind, main_part, expected_main = "word", "word/document.xml", DOCX_MAIN_TYPE
        elif "xl/workbook.xml" in lower_names:
            kind, main_part, expected_main = "excel", "xl/workbook.xml", XLSX_MAIN_TYPE
        else:
            raise ConversionError("Không tìm thấy word/document.xml hay xl/workbook.xml.")
        report["kind"] = kind

        body = {name: zin.read(name) for name in names}

        # Fail-closed: XML lạ bị từ chối ở CẢ hai chế độ, không âm thầm bỏ qua.
        for name in names:
            if name.lower().endswith((".xml", ".rels")):
                try:
                    deep_clean.assert_safe_xml(body[name], name)
                except ValueError as exc:
                    raise ConversionError(str(exc)) from exc

        # Tập hợp part bị xóa: VBA (cả .rels), customUI gọi macro, XLM (cả
        # hai chế độ) + nhóm nguy hiểm ở chế độ sâu.
        to_remove = set(dropped_parts)
        report["duplicate_parts"] = sorted(duplicate_dropped)
        removed_set = frozenset(to_remove)
        rids_by_part: dict[str, set[str]] = {}

        for name in names:
            if not name.lower().endswith(".rels") or name in to_remove:
                # .rels của part đã bị xóa không được "hồi sinh".
                continue
            if deep:
                xml, changed, rids = deep_clean.strip_relationships(
                    body[name], name, removed_set
                )
            else:
                xml, changed, rids = _read_relationships(body[name], name, removed_set)
            if rids:
                owner = deep_clean.rels_owner(name)
                if owner:
                    rids_by_part.setdefault(owner.lower(), set()).update(rids)
            if changed:
                body[name] = xml
                report["changed_parts"].append(name)

        if kind == "excel":
            wb_name = lower_names["xl/workbook.xml"]
            wb_xml, wb_changed = strip_xlm_workbook_refs(
                body[wb_name], rids_by_part.get(wb_name.lower(), set())
            )
            if wb_changed:
                body[wb_name] = wb_xml
                report["changed_parts"].append(wb_name)

        ct_xml, ct_changed = _read_content_types(
            body["[Content_Types].xml"], removed_set, names
        )
        if ct_changed:
            body["[Content_Types].xml"] = ct_xml
            report["changed_parts"].append("[Content_Types].xml")

        deep_kinds: set[str] = set()
        if deep:
            for name in names:
                if name in to_remove or not name.lower().endswith(".xml"):
                    continue
                if name == "[Content_Types].xml":
                    continue
                xml, kinds = deep_clean.sanitize_xml(
                    body[name], rids_by_part.get(name.lower(), set())
                )
                if kinds:
                    body[name] = xml
                    deep_kinds.update(kinds)
                    report["changed_parts"].append(name)

        report["removed_parts"] = sorted(to_remove)
        report["deep_removed"] = sorted(deep_kinds)

        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in infos:
                    if info.filename in to_remove:
                        continue
                    new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.create_system = info.create_system
                    zout.writestr(new_info, body[info.filename])
        except Exception:
            if tmp.exists():
                tmp.unlink()
            raise

    # Kiểm chứng đầu ra trước khi đổi tên.
    try:
        with zipfile.ZipFile(tmp, "r") as ztest:
            bad = ztest.testzip()
            if bad:
                raise ConversionError(f"File đầu ra hỏng tại thành viên: {bad}")
            out_names = ztest.namelist()
            out_set = set(out_names)
            if main_part not in out_set:
                raise ConversionError(f"Kiểm chứng thất bại: mất {main_part}.")
            if any(_is_vba_part(n) for n in out_names):
                raise ConversionError("Kiểm chứng thất bại: vẫn còn phần VBA trong đầu ra.")
            if any(_is_custom_ui_part(n) for n in out_names):
                raise ConversionError(
                    "Kiểm chứng thất bại: vẫn còn customUI/Ribbon gọi macro trong đầu ra."
                )
            if any(_is_xlm_part(n) for n in out_names):
                raise ConversionError("Kiểm chứng thất bại: vẫn còn sheet macro XLM.")
            for n in out_names:
                if n.lower().endswith(".rels"):
                    low_rel = ztest.read(n).lower()
                    if b"ui/extensibility" in low_rel or b"customui" in low_rel:
                        raise ConversionError(
                            f"Kiểm chứng thất bại: vẫn còn relationship customUI: {n}."
                        )
                    if b"macrosheet" in low_rel or b"dialogsheet" in low_rel:
                        raise ConversionError(
                            f"Kiểm chứng thất bại: vẫn còn relationship macro XLM: {n}."
                        )
            ct_out = ztest.read("[Content_Types].xml").decode("utf-8", "replace").lower()
            if ("vbaproject" in ct_out or "vbadata" in ct_out
                    or "macroenabled" in ct_out or "customui" in ct_out
                    or "macrosheet" in ct_out or "dialogsheet" in ct_out):
                raise ConversionError("Kiểm chứng thất bại: vẫn còn content-type macro/customUI/XLM.")
            if expected_main.lower() not in ct_out:
                raise ConversionError(
                    f"Kiểm chứng thất bại: main type không phải {'docx' if kind == 'word' else 'xlsx'}."
                )
            if deep:
                rels_body = {
                    n: ztest.read(n) for n in out_names if n.lower().endswith(".rels")
                }
                threats = deep_clean.find_deep_threats(out_names, rels_body)
                if threats:
                    raise ConversionError(
                        "Kiểm chứng thất bại (dọn sâu): " + "; ".join(threats[:5])
                    )
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

    os.replace(tmp, dst)
    # Giữ mtime của bản gốc: luồng cách ly dời file quanh ổ mà vẫn để lại dấu
    # thời gian mới thì người dùng tưởng tài liệu vừa được sửa. Chỉ là tiện ích
    # nên lỗi utime không được làm hỏng file đã kiểm chứng ở trên.
    try:
        stat = os.stat(_win_long(src))
        os.utime(_win_long(dst), ns=(stat.st_atime_ns, stat.st_mtime_ns))
    except OSError:
        pass
    report["sha256_output"] = _sha256(dst) if compute_hashes else ""
    return report


# ---------------------------------------------------------------- chế độ hàng loạt

# Không quét các thư mục hệ thống / dữ liệu nhạy cảm theo môi trường máy này.
DEFAULT_EXCLUDED_DIRS = {
    "appdata", "onedrive", ".cache", ".local", ".config", ".gemini",
    ".antigravity-ide", "windows", "program files", "program files (x86)",
    "programdata", "$recycle.bin", "system volume information",
    "node_modules", ".git", "__pycache__",
    "venv", ".venv", "site-packages", ".tox", ".mypy_cache", ".pytest_cache",
}


def _is_onedrive_dir(name: str) -> bool:
    """Thư mục OneDrive — mặc định bị loại, ``--include-onedrive`` mở lại.

    Không gỡ ``onedrive`` khỏi DEFAULT_EXCLUDED_DIRS: quét cả ổ không được âm
    thầm chạm vào dữ liệu cloud. Người dùng phải chủ động bật.
    """
    return name.strip().lower() == "onedrive"


def _path_is_excluded(parts: tuple[str, ...], extras: tuple[str, ...],
                      include_onedrive: bool = False) -> bool:
    rel = "/".join(parts).lower()
    for part in parts:
        low = part.lower()
        if low in DEFAULT_EXCLUDED_DIRS and not (
                include_onedrive and _is_onedrive_dir(part)):
            return True
        for pat in extras:
            p = pat.strip().lower()
            if p and (fnmatch.fnmatch(low, p) or fnmatch.fnmatch(rel, p)):
                return True
    return False


def _walk_error_text(exc: OSError) -> str:
    """Dòng lỗi quét gọn: bỏ repr lồng dấu \\\\ của str(exc), giữ đường dẫn thường.

    ``str(exc)`` trên Windows chứa đường dẫn đã escape (``'\\\\?\\C:\\...'``),
    nên ``_display_path`` chỉ cắt được một nửa và log hiện ``'\\\\\\C:\\\\...'``.
    """
    name = getattr(exc, "filename", "") or ""
    detail = getattr(exc, "strerror", "") or exc.__class__.__name__
    code = getattr(exc, "winerror", None)
    prefix = f"[WinError {code}] " if code else ""
    return f"{prefix}{detail}: {_display_path(name)}" if name else f"{prefix}{detail}"


def scan_office_files(roots, excludes=(), supported=SUPPORTED_INPUT_EXTS,
                      unsupported=UNSUPPORTED_OFFICE_EXTS, *, on_scan=None,
                      on_skip=None, include_onedrive=False
                      ) -> tuple[list[Path], list[Path], list[str]]:
    """Quét file Office. Trả về (hỗ_trợ, không_hỗ_trợ, lỗi_quét).

    File bắt đầu bằng ~$ là khóa tạm của Word/Excel, không phải tài liệu.
    Các thư mục hệ thống / dữ liệu nhạy cảm luôn bị bỏ qua. ``on_skip`` nhận
    (path, lý_do) để caller báo lý do loại — nếu không, quét ổ báo 0 file mà
    không rõ tại sao (AppData/OneDrive/--exclude/file khóa tạm).

    ``include_onedrive=True`` chỉ mở lại thư mục OneDrive; mọi mục bỏ qua khác
    (AppData, Windows, file ~$...) vẫn giữ nguyên.
    """
    ok_files: list[Path] = []
    skipped: list[Path] = []
    errors: list[str] = []
    seen: set[str] = set()
    extras = tuple(excludes or ())
    supported = frozenset(e.lower() for e in supported)
    unsupported = frozenset(e.lower() for e in unsupported)
    scanned_dirs = 0
    found_so_far = 0

    for raw in roots:
        root = Path(raw)
        if root.is_file():
            candidates = [_win_long(root)]
            scanned_dirs += 1
        elif root.is_dir():
            candidates = []
            # Dùng đường dẫn mở rộng để os.walk không bỏ sót thư mục sâu / tên dài.
            walk_root = _win_long(root)
            for dirpath, dirnames, filenames in os.walk(
                walk_root, onerror=lambda exc: errors.append(_walk_error_text(exc))
            ):
                scanned_dirs += 1
                rel_parts = Path(dirpath).relative_to(walk_root).parts
                kept_dirs: list[str] = []
                for d in dirnames:
                    if _path_is_excluded(rel_parts + (d,), extras, include_onedrive):
                        if on_skip:
                            if _is_onedrive_dir(d) and not include_onedrive:
                                reason = ("thư mục OneDrive bị loại "
                                          "(thêm --include-onedrive để quét)")
                            else:
                                reason = f"thư mục bị loại: {d}"
                            on_skip(Path(dirpath) / d, reason)
                        continue
                    kept_dirs.append(d)
                dirnames[:] = kept_dirs
                for fn in filenames:
                    if fn.startswith("~$"):
                        if on_skip:
                            on_skip(Path(dirpath) / fn, "file khóa tạm ~$")
                        continue
                    ext = _office_ext(fn)
                    if ext not in supported and ext not in unsupported:
                        continue
                    if _path_is_excluded(rel_parts + (fn,), extras, include_onedrive):
                        if on_skip:
                            on_skip(Path(dirpath) / fn, f"file bị loại: {fn}")
                        continue
                    candidates.append(Path(dirpath) / fn)
                if on_scan and scanned_dirs % 50 == 0:
                    on_scan(scanned_dirs, found_so_far + len(candidates))
        else:
            raise ConversionError(f"Đường dẫn quét không tồn tại: {_display_path(root)}")

        found_so_far += len(candidates)
        if on_scan:
            on_scan(scanned_dirs, found_so_far)

        for p in candidates:
            # Không dùng resolve(): với tên có dấu chấm cuối, resolve() gộp
            # 'a.docx.' vào 'a.docx' và làm mất một file thật.
            key = str(p).casefold()
            if key in seen:
                continue
            seen.add(key)
            (ok_files if _office_ext(p) in supported else skipped).append(p)

    key = lambda p: str(p).lower()
    return ([_plain_path(p) for p in sorted(ok_files, key=key)],
            [_plain_path(p) for p in sorted(skipped, key=key)], errors)


def _make_stage_reporter(on_status):
    """Tạo hàm báo tiến độ theo pha, tự chặn spam nhưng vẫn gửi sự kiện cuối."""
    if not on_status:
        return lambda stage, done=0, total=0, note="": None

    state = {"key": "", "time": 0.0}

    def report(stage, done=0, total=0, note=""):
        now = time.monotonic()
        if (stage == state["key"] and now - state["time"] < 0.12
                and done != total):
            return
        state["key"] = stage
        state["time"] = now
        on_status(stage, done, total, note)

    return report


def find_docm_files(roots, excludes=(), *,
                    include_onedrive: bool = False) -> tuple[list[Path], list[str]]:
    """Tương thích ngược: chỉ tìm .docm. Trả về (files, lỗi_quét)."""
    found, _, errors = scan_office_files(
        roots, excludes, supported={".docm"}, unsupported=(),
        include_onedrive=include_onedrive)
    return found, errors


def _output_relative(src: Path, roots: list[Path]) -> Path:
    for root in roots:
        if root.is_dir():
            try:
                return src.relative_to(root)
            except ValueError:
                continue
    return Path(src.name)


def _out_name(src: Path, in_place: bool) -> Path:
    """Đổi đuôi đầu ra. .docx/.xlsx giữ nguyên đuôi nên khi ghi cạnh bản gốc
    phải thêm hậu tố _sach để không đè lên file gốc.

    Tên có dấu chấm/cách thừa ở cuối (``a.docx.``) được trả về tên chuẩn
    ``a.docx`` ở đầu ra; bản gốc giữ nguyên và không bị đụng.
    """
    stem, ext = _name_parts(src)
    if ext == ".docm":
        return src.with_name(stem + ".docx")
    if ext == ".xlsm":
        return src.with_name(stem + ".xlsx")
    if ext in (".docx", ".xlsx"):
        if in_place:
            return src.with_name(stem + "_sach" + ext)
        clean = stem + ext
        return src.with_name(clean) if src.name != clean else src
    return src


def sniff_output_ext(src: Path) -> str:
    """Đuôi đầu ra cho file có đuôi lạ (--allow-other-ext)."""
    try:
        with zipfile.ZipFile(src, "r") as zin:
            names = {n.lower() for n in zin.namelist()}
        if "xl/workbook.xml" in names:
            return ".xlsx"
    except Exception:
        pass
    return ".docx"


def default_destination(src: Path, output_dir: Path | str | None = None,
                        output_ext: str | None = None) -> Path:
    """Đường dẫn đầu ra mặc định (chế độ chọn tay)."""
    out = _out_name(src, not output_dir)
    if output_ext:
        out = out.with_suffix(output_ext)
    if output_dir:
        return Path(output_dir) / out.name
    return out


def _bulk_destination(src: Path, roots: list[Path], output_root: Path | None,
                      in_place: bool) -> Path:
    if in_place:
        return _out_name(src, True)
    rel = _output_relative(src, roots)
    if len(roots) > 1:
        for root in roots:
            if root.is_dir() and (root / rel).resolve() == src.resolve():
                rel = Path(root.name) / rel
                break
    return (output_root or Path(".")) / rel.with_name(_out_name(Path(rel.name), False).name)


def _is_zip_source(src: Path) -> bool:
    """True nếu file nguồn mở được như ZIP — để phân biệt file không phải
    OOXML (bỏ qua) với BadZipFile phát sinh từ đầu ra của tool (lỗi thật)."""
    try:
        return zipfile.is_zipfile(str(_win_long(Path(src))))
    except OSError:
        return False


def _convert_task(task: tuple) -> dict:
    """Chạy trong tiến trình riêng khi dùng --workers > 1."""
    src_s, dst_s, force, max_mb = task[:4]
    deep = bool(task[4]) if len(task) > 4 else False
    src, dst = Path(src_s), Path(dst_s)
    try:
        # Hàng loạt không dùng hash — tính lại 2 lần đọc toàn file là phí vô ích.
        report = convert_one(src, dst, force=force, max_uncompressed_mb=max_mb,
                             deep=deep, compute_hashes=False)
        removed = list(report["removed_parts"])
        if report.get("duplicate_parts"):
            removed.append("trùng tên đã bỏ:" + ",".join(report["duplicate_parts"]))
        if report.get("deep_removed"):
            removed.append("dọn sâu:" + ",".join(report["deep_removed"]))
        return {"src": str(src), "dst": str(dst), "status": "ok",
                "removed": ";".join(removed), "error": ""}
    except zipfile.BadZipFile as exc:
        if _is_zip_source(src):
            # Nguồn là ZIP hợp lệ → BadZipFile đến từ đầu ra của tool: là LỖI.
            return {"src": str(src), "dst": str(dst), "status": "error",
                    "removed": "", "error": f"BadZipFile: {exc}"}
        # .doc/.xls đổi đuôi hoặc file hỏng: không phải lỗi của tool.
        return {"src": str(src), "dst": str(dst), "status": "unsupported",
                "removed": "",
                "error": "không phải file OOXML (ZIP hỏng hoặc .doc/.xls đổi đuôi)"}
    except Exception as exc:
        return {"src": str(src), "dst": str(dst), "status": "error",
                "removed": "", "error": f"{type(exc).__name__}: {exc}"}


def _write_report(path, results: list[dict]) -> None:
    if not path:
        return
    p = _win_long(Path(path))
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=["src", "dst", "status", "removed", "error"])
        writer.writeheader()
        writer.writerows(results)


def bulk_convert(roots, *, output_root=None, in_place=False, dry_run=False,
                 excludes=(), force=False, max_uncompressed_mb=512, workers=1,
                 report=None, quarantine=None, on_progress=None, on_log=None,
                 deep=False, on_status=None, cancel=None, pre_scanned=None,
                 include_onedrive=False) -> dict:
    """Quét và chuyển hàng loạt. Mặc định không đụng vào file gốc.

    ``cancel`` là callable không đối số, gọi trước mỗi file. File đã xong giữ
    nguyên đầu ra; file chưa tới thì bỏ qua — bulk không dời bản gốc nên dừng
    giữa chừng luôn an toàn. ``include_onedrive=True`` mới quét thư mục OneDrive.
    """
    roots = [_win_long(Path(r)) for r in roots]
    if not roots:
        raise ConversionError("Chưa chỉ định thư mục gốc để quét.")
    if output_root and in_place:
        raise ConversionError("Không dùng --output-root và --in-place cùng lúc.")
    if not dry_run and not (output_root or in_place):
        raise ConversionError("Cần --output-root hoặc --in-place (hoặc --dry-run).")
    if output_root:
        output_root = _win_long(Path(output_root))
    if quarantine:
        quarantine = _win_long(Path(quarantine))

    stage = _make_stage_reporter(on_status)
    stage("scan", 0, 0, f"Đang quét {', '.join(_display_path(r) for r in roots)}")
    skip_counts: dict[str, int] = {}
    skip_examples: dict[str, list[str]] = {}

    def note_skip(path: Path, reason: str) -> None:
        skip_counts[reason] = skip_counts.get(reason, 0) + 1
        examples = skip_examples.setdefault(reason, [])
        if len(examples) < 3:
            examples.append(_display_path(path))

    if pre_scanned is None:
        files, skipped, walk_errors = scan_office_files(
            roots, excludes,
            on_scan=lambda dirs, found: stage("scan", dirs, 0, f"{found} file tìm thấy"),
            on_skip=note_skip,
            include_onedrive=include_onedrive,
        )
    else:
        # GUI đã quét để hỏi "đích đã tồn tại" — dùng lại, không quét lần 2.
        files, skipped, walk_errors = pre_scanned
        stage("scan", 1, len(files), f"{len(files)} file tìm thấy")
    # scan trả đường dẫn thường để giữ API; ở đây mở rộng lại cho các thao tác I/O.
    files = [_win_long(p) for p in files]
    skipped = [_win_long(p) for p in skipped]
    odd_names = [p for p in files if os.path.basename(os.fspath(p)) !=
                 os.path.basename(os.fspath(p)).rstrip(" .")]
    # Chạy lại --in-place từng tạo plain_sach_sach.docx/.xlsx rồi _sach_sach_sach…
    # vô hạn. Coi mọi *_sach.docx/.xlsx là đầu ra đã sạch của chính tool và bỏ qua.
    sach_outputs: list[Path] = []
    if in_place:
        sach_outputs = [
            p for p in files
            if _office_ext(p) in (".docx", ".xlsx")
            and _name_parts(p)[0].lower().endswith("_sach")
        ]
        files = [p for p in files if p not in set(sach_outputs)]

    # Preflight an toàn chạy TRƯỚC khi bỏ file sạch: dst == src vẫn phải bị từ
    # chối ngay cả khi --force, nếu không cấu hình output_root trùng nguồn bị
    # âm thầm hợp lệ chỉ vì mọi file đều sạch.
    unsafe = [
        (src, _bulk_destination(src, roots, Path(output_root) if output_root else None,
                                in_place))
        for src in files
    ]
    unsafe = [(src, dst) for src, dst in unsafe if _same_path(src, dst)]
    if unsafe and not dry_run:
        raise ConversionError(
            f"{len(unsafe)} file sẽ ghi đè lên chính bản gốc — từ chối chạy. "
            f"Ví dụ: {unsafe[0][0]}. Hãy dùng --output-root khác hoặc --in-place."
        )

    # Dùng chung một định nghĩa "cần dọn" với luồng cách ly: file .docx/.xlsx
    # không có dấu vết theo chế độ đang chạy thì không copy thành *_sach.
    # _needs_cleaning() fail-closed (ZIP lỗi trả True) nên không âm thầm bỏ file.
    already_clean: list[Path] = []
    needing: list[Path] = []
    cloud_only: list[Path] = []
    for src in files:
        # Chạy thử không được kéo file OneDrive "chỉ có trên cloud" về máy chỉ để
        # dò dấu vết: mở ZIP là kích hoạt tải nội dung. Chạy thật mới cần tải.
        if dry_run and _is_cloud_only(src):
            cloud_only.append(src)
            needing.append(src)
            continue
        (already_clean if not _needs_cleaning(src, deep) else needing).append(src)
    files = needing

    destinations = {
        src: _bulk_destination(src, roots, Path(output_root) if output_root else None,
                               in_place)
        for src in files
    }
    # a.docm và a.docx cũ cùng trả về a.docx trong output-root: giữ bản macro,
    # bỏ bản thường để bản cũ không ghi đè đầu ra vừa dọn được.
    dup_targets: list[tuple[Path, Path]] = []
    kept_by_dst: dict[str, Path] = {}
    macro_exts = (".docm", ".xlsm")
    for src, dst in list(destinations.items()):
        key = str(_resolve(dst)).lower()
        prev = kept_by_dst.get(key)
        if prev is None:
            kept_by_dst[key] = src
        elif _office_ext(src) in macro_exts and _office_ext(prev) not in macro_exts:
            dup_targets.append((prev, src))
            kept_by_dst[key] = src
            destinations.pop(prev)
        else:
            dup_targets.append((src, prev))
            destinations.pop(src)
    files = [p for p in files if p in destinations]
    kept = set(files)
    cloud_only = [p for p in cloud_only if p in kept]
    total = len(files)
    stage("found", total, total, "Đã lập danh sách file")
    results: list[dict] = []
    # --quarantine (cũ) dời bản gốc SAU khi convert. Luồng này cũng phải có
    # nhật ký nếu không mất điện giữa chừng không truy vết/khôi phục được.
    qjournal = _journal_path(Path(quarantine)) if quarantine and not dry_run else None
    # Đếm cả *_sach và file bị bỏ do trùng đích: đều đã có dòng [BỎ QUA] và
    # result already-clean ở dưới, nếu không dòng "Bỏ qua (đã sạch)" báo thiếu.
    summary = {"found": total, "ok": 0, "error": 0, "unsupported": len(skipped),
               "dry_run": dry_run, "deep": deep, "walk_errors": walk_errors,
               "results": results, "report": str(report) if report else "",
               "already_clean": len(already_clean) + len(sach_outputs) + len(dup_targets),
               "warnings": 0, "cloud_only": len(cloud_only),
               "journal": _display_path(qjournal) if qjournal else ""}

    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    if qjournal:
        log(f"[NHẬT KÝ] {_display_path(qjournal)} "
            f"— nếu dời bản gốc bị ngắt: --restore \"{_display_path(qjournal)}\"")
    for reason, count in skip_counts.items():
        log(f"[BỎ QUA QUÉT] {count} mục — {reason}; "
            f"ví dụ: {', '.join(skip_examples[reason])}")
    if odd_names:
        log(f"[TÊN LẠ] {len(odd_names)} file có dấu chấm/cách cuối tên "
            f"(vd: {os.path.basename(os.fspath(odd_names[0]))}) — vẫn xử lý, "
            "tên đầu ra được chuẩn hóa.")
    if cloud_only:
        log(f"[CLOUD] {len(cloud_only)} file chỉ có trên cloud (OneDrive Files "
            "On-Demand) — chạy thử không tải nội dung về máy; chạy thật cần mạng "
            "và đồng bộ không tạm dừng.")

    mode = "dọn sâu" if deep else "chỉ bỏ macro VBA"
    log(f"Tìm thấy {total} file Office cần xử lý ({mode}).")
    for err in walk_errors:
        log(f"[KHÔNG QUÉT ĐƯỢC] {err}")
    for src in skipped:
        results.append({"src": _display_path(src), "dst": "", "status": "unsupported",
                        "removed": "", "error": f"Định dạng {_office_ext(src)} chưa hỗ trợ"})
        log(f"[BỎ QUA] {src.name}: định dạng {_office_ext(src)} chưa hỗ trợ.")
    for src in sach_outputs:
        results.append({"src": _display_path(src), "dst": "", "status": "already-clean",
                        "removed": "", "error": ""})
        log(f"[BỎ QUA] {src.name}: đầu ra _sach đã sạch, không tạo thêm hậu tố.")
    for src in already_clean:
        results.append({"src": _display_path(src), "dst": "", "status": "already-clean",
                        "removed": "", "error": ""})
        log(f"[BỎ QUA] {src.name}: đã sạch theo chế độ đang chạy, không dời/ghi lại.")
    for dropped, kept in dup_targets:
        results.append({"src": _display_path(dropped), "dst": "", "status": "already-clean",
                        "removed": "", "error": ""})
        log(f"[BỎ QUA] {dropped.name}: trùng đích với {kept.name}, giữ bản có macro.")

    collisions = [(src, dst) for src, dst in destinations.items() if _same_path(src, dst)]
    if collisions and not dry_run:
        raise ConversionError(
            f"{len(collisions)} file sẽ ghi đè lên chính bản gốc — từ chối chạy. "
            f"Ví dụ: {collisions[0][0]}. Hãy dùng --output-root khác hoặc --in-place."
        )

    if dry_run:
        cloud_ids = {id(p) for p in cloud_only}
        for index, src in enumerate(files, 1):
            dst = destinations[src]
            collides = any(src is item for item, _ in collisions)
            note = ""
            if collides:
                note = "Đích trùng file gốc — sẽ bị từ chối"
            elif id(src) in cloud_ids:
                note = "File chỉ có trên cloud — chạy thật sẽ tải về để dọn"
            results.append({
                "src": _display_path(src), "dst": _display_path(dst),
                "status": "error" if collides else "dry-run",
                "removed": "",
                "error": note,
            })
            stage("dry", index, total, src.name)
        if on_progress:
            on_progress(total, total)
        _write_report(report, results)
        return summary

    tasks = [
        (str(src), str(destinations[src]), force, max_uncompressed_mb, deep)
        for src in files
    ]

    def handle(res: dict, index: int) -> None:
        res = dict(res)
        res["src"] = _display_path(res["src"])
        res["dst"] = _display_path(res["dst"])
        results.append(res)
        if res["status"] == "ok":
            summary["ok"] += 1
            log(f"[OK] {Path(res['src']).name} → {res['dst']}")
            if quarantine:
                qroot = Path(quarantine)
                qdst = qroot / _output_relative(Path(res["src"]), roots)
                qdst.parent.mkdir(parents=True, exist_ok=True)
                if qdst.exists():
                    tag = hashlib.sha256(res["src"].encode("utf-8")).hexdigest()[:8]
                    qdst = qdst.with_name(f"{qdst.stem}_{tag}{qdst.suffix}")
                # Ghi 'move' TRƯỚC khi dời: nếu chết ngay sau đó, --restore vẫn
                # biết bản gốc đang ở đâu. 'replace' chỉ ghi khi dời thành công.
                move_row = {"src": res["src"], "backup": _display_path(qdst),
                            "return": res["dst"]}
                if qjournal:
                    _journal_write(qjournal, "move", move_row)
                try:
                    shutil.move(str(_win_long(Path(res["src"]))), str(_win_long(qdst)))
                    if qjournal:
                        _journal_write(qjournal, "replace", move_row)
                    log(f"     đã chuyển bản gốc vào {_display_path(qdst)}")
                except OSError as exc:
                    summary["warnings"] += 1
                    log(f"     không thể chuyển bản gốc vào quarantine: {exc}")
        else:
            summary["error"] += 1
            log(f"[LỖI] {res['src']}: {res['error']}")
        stage("convert", index, total, Path(res["src"]).name)
        if on_progress:
            on_progress(index, total)

    def cancelled() -> bool:
        return bool(cancel and cancel())

    stopped = False
    if workers > 1 and tasks:
        # pool.map() nộp TOÀN BỘ task trước khi kiểm tra cancel: hủy giữa chừng
        # vẫn convert hết và mất kết quả ở phần chưa handle. Nộp từng cái một,
        # rồi thu TẤT CẢ future đã nộp để báo cáo không thiếu file.
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = []
            for task in tasks:
                if cancelled():
                    stopped = True
                    break
                futures.append(pool.submit(_convert_task, task))
            for index, future in enumerate(futures, 1):
                handle(future.result(), index)
    else:
        for index, task in enumerate(tasks, 1):
            if cancelled():
                stopped = True
                break
            handle(_convert_task(task), index)

    if stopped:
        log("[HỦY] Dừng theo yêu cầu — bản gốc chưa bị đụng vào, các file đã xong giữ nguyên.")
    stage("done", total, total, "")
    _write_report(report, results)
    return summary


# --------------------------------- cách ly -> dọn -> trả về đúng chỗ cũ

def list_drives() -> list[str]:
    """Liệt kê ổ đĩa logic, không cần thư viện ngoài."""
    found: list[str] = []
    if os.name == "nt":
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for index, letter in enumerate(string.ascii_uppercase):
                if mask & (1 << index):
                    found.append(f"{letter}:\\")
        except Exception:
            found = []
    if not found:
        found = [f"{letter}:\\" for letter in string.ascii_uppercase
                 if os.path.exists(f"{letter}:\\")]
    if not found and os.name != "nt":
        found = ["/"]
    return found


def normalize_drive(value: str | Path) -> Path:
    """Chấp nhận 'D:', 'd:\\' hay 'D:\\folder'."""
    text = str(value).strip()
    if len(text) == 2 and text[1] == ":":
        text += "\\"
    return Path(text)


def _restore_name(src: Path) -> Path:
    """Tên file sạch trả về chỗ cũ.

    Bản gốc đã có bản sao trong backup nên .docx/.xlsx giữ nguyên tên (không cần
    _sach) — đầu ra sạch os.replace thẳng lên chính đường dẫn cũ. Với tên lạ
    ``a.docx.`` vẫn trả về đúng ``a.docx.`` để thay chính file đó, không tạo
    thêm bản ``a.docx`` bên cạnh.
    """
    stem, ext = _name_parts(src)
    if ext == ".docm":
        return src.with_name(stem + ".docx")
    if ext == ".xlsm":
        return src.with_name(stem + ".xlsx")
    return src


def _needs_cleaning(path: Path, deep: bool) -> bool:
    """True nếu file thực sự cần xử lý.

    .docm/.xlsm LUÔN xử lý: dù không có VBA part, việc đổi đuôi sang .docx/.xlsx
    và đổi content-type macroEnabled đã là thay đổi có ý nghĩa với người dùng.

    .docx/.xlsx chỉ được bỏ qua khi không có gì để dọn — ghi đè y hệt chính nó
    vừa vô dụng vừa làm tưởng tài liệu vừa bị sửa. Với .docx bị đổi tên từ .docm
    hoặc dọn dở, dấu vết thường chỉ nằm trong [Content_Types].xml / .rels (main
    type macroEnabled, Override VBA, relationship ui/extensibility) dù đã mất
    vbaProject.bin — phải nhận diện và dọn lại. Fail-closed: đọc ZIP lỗi thì cứ
    để convert_one() báo lỗi thật thay vì âm thầm bỏ qua.
    """
    if _office_ext(path) in (".docm", ".xlsm"):
        return True
    try:
        with zipfile.ZipFile(_win_long(path)) as zin:
            names = zin.namelist()
            low = [n.lower().replace("\\", "/") for n in names]
            for name in low:
                if _is_vba_part(name) or _is_custom_ui_part(name) or _is_xlm_part(name):
                    return True
            for name in names:
                lname = name.lower()
                if lname != "[content_types].xml" and not lname.endswith(".rels"):
                    continue
                try:
                    text = zin.read(name).decode("utf-8", "replace").lower()
                except (KeyError, OSError):
                    return True
                if any(mark in text for mark in (
                        "macroenabled", "vbaproject", "vbadata", "customui",
                        "macrosheet", "dialogsheet", "intlmacrosheet")):
                    return True
            if not deep:
                return False
            for name in names:
                if deep_clean.is_deep_dangerous_part(name.lower().replace("\\", "/")):
                    return True
                if not name.lower().endswith((".xml", ".rels")):
                    continue
                try:
                    body = zin.read(name)
                except (KeyError, OSError):
                    return True
                if deep_clean.find_deep_threats([name], {name: body}):
                    return True
                try:
                    _, kinds = deep_clean.sanitize_xml(body)
                except ValueError:
                    return True
                if kinds:
                    return True
    except (zipfile.BadZipFile, OSError):
        return True
    return False


def _resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path.absolute()


def _win_long(path: Path | str) -> Path:
    """Windows: thêm tiền tố \\\\?\\ để vượt giới hạn 260 ký tự của Win32.

    Hoạt động ngay cả khi máy không bật LongPathsEnabled, nên file nằm sâu
    trong nhiều thư mục con hoặc có tên dài vẫn quét/dời/ghi được. Các hệ
    điều hành khác trả nguyên đường dẫn. Đường dẫn đã có tiền tố không bị
    thêm lần nữa.

    Dùng abspath (thuần chuỗi) thay vì resolve(): hàm này được gọi 3–6 lần
    cho MỖI file, resolve() thì gọi filesystem ở mỗi lần. Việc kiểm tra
    junction/symlink vẫn nằm ở _resolve() trong các chỗ cần an toàn.

    abspath() chuẩn hóa mất dấu '.'/' ' cuối tên — với tên như ``a.docx.``
    điều đó làm đường dẫn trỏ tới file KHÁC (hoặc không tồn tại). Ta tách
    riêng phần đuôi thừa rồi dán lại sau khi đã thêm tiền tố.
    """
    if os.name != "nt":
        return Path(path)
    raw = os.fspath(path)
    if raw.startswith("\\\\?\\"):
        return Path(raw)
    text = raw.replace("/", "\\")
    head, tail = os.path.split(text)
    trailing = ""
    if tail not in (".", ".."):
        core = tail.rstrip(" .")
        trailing = tail[len(core):]
        text = os.path.join(head, core) if head else core
    text = os.path.abspath(text)
    if text.startswith("\\\\"):
        text = "\\\\?\\UNC\\" + text[2:]
    else:
        text = "\\\\?\\" + text
    return Path(text + trailing)


def _display_path(path: Path | str) -> str:
    """Bỏ tiền tố \\\\?\\ khi hiện đường dẫn cho người dùng.

    Dạng thay thế trên toàn chuỗi để cả thông báo lỗi của os.walk (có nhúng
    đường dẫn trong ngoặc kép) cũng sạch sẽ.
    """
    return str(path).replace("\\\\?\\UNC\\", "\\\\").replace("\\\\?\\", "")


def _plain_path(path: Path) -> Path:
    """Trả đường dẫn dạng thường cho API công khai / hung báo cáo."""
    return Path(_display_path(path))


# Thuộc tính Windows của file "chỉ có trên cloud" (OneDrive Files On-Demand).
# Đọc những file này sẽ kéo nội dung từ mạng về máy — chạy thử không được làm vậy,
# còn chạy thật thì cần mạng và đồng bộ không tạm dừng.
_FILE_ATTR_OFFLINE = 0x1000
_FILE_ATTR_RECALL_ON_OPEN = 0x40000
_FILE_ATTR_RECALL_ON_DATA_ACCESS = 0x400000
_RECALL_ATTRS = (_FILE_ATTR_OFFLINE | _FILE_ATTR_RECALL_ON_OPEN
                 | _FILE_ATTR_RECALL_ON_DATA_ACCESS)


def _is_cloud_only(path: Path | str) -> bool:
    """True nếu file là placeholder OneDrive chưa tải nội dung về máy."""
    if os.name != "nt":
        return False
    try:
        attrs = os.stat(_win_long(path)).st_file_attributes
    except (OSError, AttributeError):
        return False
    return bool(attrs & _RECALL_ATTRS)


def _is_within(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder)
        return True
    except (ValueError, OSError):
        return False


def _within_any_root(resolved: Path, roots: list[Path]) -> bool:
    """Path.relative_to — đúng trên cả Windows và POSIX (os.sep khác nhau).

    Nhận path đã resolve; caller chịu trách nhiệm resolve trước. Dùng để thay
    thế so sánh chuỗi `startswith(root + "\\\\")` chỉ đúng có '\\'.
    """
    for root in roots:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def _backup_subpath(src: Path, roots: list[Path], backup_root: Path) -> Path:
    """backup_root / <nhãn ổ> / <đường dẫn tương đối> — tránh trùng tên giữa các ổ."""
    for root in roots:
        try:
            rel = src.relative_to(root)
        except ValueError:
            continue
        anchor = root.anchor
        # Chỉ lấy tên ổ khi quét nguyên một ổ (D:\); thư mục con dùng tên thư mục.
        is_drive_root = bool(anchor) and root == Path(anchor)
        label = (anchor[0].upper() if is_drive_root and len(anchor) >= 2
                 and anchor[1] == ":" else (root.name or "root"))
        return backup_root / label / rel
    return backup_root / src.name


def _unique_path(path: Path, used: set[str] | None = None) -> Path:
    """Tránh đè file backup đã có (kể cả giữa các file trong cùng đợt)."""
    candidate = path
    tag = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:8]
    counter = 1
    while candidate.exists() or (used is not None and str(candidate).lower() in used):
        mark = tag if counter == 1 else f"{tag}_{counter}"
        candidate = path.with_name(f"{path.stem}_{mark}{path.suffix}")
        counter += 1
    if used is not None:
        used.add(str(candidate).lower())
    return candidate


def _write_quarantine_report(path, results: list[dict]) -> None:
    if not path:
        return
    p = _win_long(Path(path))
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["src", "backup", "dst", "status", "removed", "error"])
        writer.writeheader()
        writer.writerows(results)


def _journal_path(backup_root: Path) -> Path:
    """Nhật ký nằm trong <backup_root>/.journal/ — sống cùng bản gốc.

    Không dùng LOCALAPPDATA/Temp: Temp có thể bị dọn tự động làm mất nhật ký,
    và fallback '.' khiến tool tạo ./Temp/opencode ngay trong thư mục đang chạy
    trên Linux/macOS. Đặt cạnh backup cũng giúp người dùng tìm lại khi cần
    --restore mà không cần nhớ đường dẫn hệ thống.
    """
    base = _plain_path(backup_root) / ".journal"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"quarantine-{os.getpid()}-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"


def _journal_write(path: Path | None, op: str, plan: dict | None = None) -> None:
    """Ghi từng dòng ngay trước khi đụng vào file — ghi xong mới thao tác."""
    if not path:
        return
    row = {"op": op, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    if plan is not None:
        row.update({
            "src": _display_path(plan["src"]),
            "backup": _display_path(plan["backup"]),
            "return": _display_path(plan["return"]),
        })
        if plan.get("existing"):
            # Bản sạch cũ của người dùng bị --force thay — giữ lại để --restore
            # có thể trả lại nguyên file cũ, không chỉ bản gốc .docm.
            row["existing"] = _display_path(plan["existing"])
        if plan.get("tmp"):
            # Ghi tmp để --restore/quét lại dọn được file tạm mồ côi nếu tool
            # chết giữa chừng (convert_one còn tạo thêm một lớp tmp ".tmp").
            row["tmp"] = _display_path(plan["tmp"])
    with _win_long(path).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _remove_tmp(tmp: str | Path, log) -> bool:
    """Xóa một file tạm đã biết đường dẫn (và lớp .tmp bên trong)."""
    removed = False
    for candidate in (Path(tmp), Path(str(tmp) + ".tmp")):
        try:
            candidate = _win_long(candidate)
            if candidate.exists():
                candidate.unlink()
                log(f"[DỌN TMP] {_display_path(candidate)}")
                removed = True
        except OSError as exc:
            log(f"[CẢNH BÁO] Không xóa được file tạm "
                f"{_display_path(candidate)}: {exc}")
    return removed


def _sweep_journal_tmps(backup_root: Path, *, on_log=None) -> int:
    """Dọn tmp mồ côi có trong nhật ký, CHỈ khi đầu ra đã tồn tại.

    Không quét xóa wildcard trên ổ người dùng: chỉ đường dẫn đã ghi trong
    nhật ký và chỉ khi file đích đã có mặt (tức convert đã xong, tmp là rác).
    Trường hợp mất điện trước os.replace vẫn để lại tmp cho --restore xử lý.
    """
    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    journal_dir = _plain_path(backup_root) / ".journal"
    if not journal_dir.is_dir():
        return 0
    seen: set[str] = set()
    removed = 0
    for path in journal_dir.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            tmp = row.get("tmp")
            returned = row.get("return")
            if not tmp or str(tmp) in seen:
                continue
            seen.add(str(tmp))
            # Chỉ xóa khi có dấu hiệu task đã xong; nếu không, --restore sẽ
            # chép bản gốc về rồi xóa tmp trong cùng một lượt.
            done = row.get("op") in ("done", "replace") or (
                returned and Path(returned).exists()
            )
            if done and _remove_tmp(tmp, log):
                removed += 1
    return removed


def restore_from_journal(journal, *, on_log=None,
                         include_completed: bool = False) -> dict:
    """Khôi phục các bản gốc còn nằm trong backup theo nhật ký.

    Mặc định chỉ khôi phục file bị gián đoạn (crash/đóng GUI) — file đã dọn
    xong có dòng 'replace'/'done' thì bỏ qua. ``include_completed=True`` bỏ
    qua bộ lọc đó để HOÀN TÁC cả những file đã dọn xong (dùng cho nút
    "Gồm file đã dọn xong"); vẫn không bao giờ đè file đang có tại chỗ.
    """
    path = _win_long(Path(journal))
    if not path.exists():
        raise ConversionError(f"Không tìm thấy nhật ký: {_display_path(path)}")

    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    moves: list[dict] = []          # 'move' (cũ) lẫn 'copy' (mới)
    done: set[str] = set()
    replaced: set[str] = set()
    no_backup: set[str] = set()     # đã dọn nhưng AV/lỗi làm mất bản sao lưu
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # dòng cuối có thể bị cụt khi chết đột ngột
        key = str(row.get("src", "")).casefold()
        if row.get("op") in ("move", "copy") and key:
            moves.append(row)
        elif row.get("op") == "done" and key:
            done.add(key)
        elif row.get("op") == "replace" and key:
            replaced.add(key)
        elif row.get("op") == "backup_failed" and key:
            no_backup.add(key)

    restored = 0
    missing = 0
    skipped_no_backup = 0
    for row in reversed(moves):
        key = str(row["src"]).casefold()
        if row.get("tmp"):
            _remove_tmp(row["tmp"], log)
        if key in no_backup:
            if include_completed:
                skipped_no_backup += 1
                log(f"[KHÔNG CÓ BẢN SAO LƯU] {_display_path(Path(row['src']))}: "
                    "lúc dọn không lưu được bản gốc (thường do AV) — "
                    "chỉ còn bản sạch, không khôi phục được.")
            continue
        if not include_completed and (key in done or key in replaced):
            continue
        src = Path(row["src"])
        backup = Path(row["backup"])
        if not backup.exists():
            # Đã dọn xong nhưng chưa kịp ghi 'replace' — không đụng vào.
            done.add(key)
            continue
        if src.exists():
            # Luồng copy: bản gốc chưa bao giờ rời chỗ cũ, backup chỉ là bản
            # sao. Luồng move cũ: đây là bản sạch đã trả về. Đều không đè.
            done.add(key)
            continue
        try:
            if row.get("op") == "copy":
                shutil.copy2(str(_win_long(backup)), str(_win_long(src)))
            else:
                shutil.move(str(_win_long(backup)), str(_win_long(src)))
            restored += 1
            log(f"[KHÔI PHỤC] {_display_path(src)} ← {_display_path(backup)}")
        except OSError as exc:
            missing += 1
            log(f"[LỖI KHÔI PHỤC] {_display_path(src)}: {exc} "
                f"— bản gốc vẫn ở {_display_path(backup)}")

    # Đánh dấu những dòng đã xử lý để chạy lại không khôi phục trùng.
    if restored or missing:
        with _win_long(path).open("a", encoding="utf-8") as fh:
            for row in moves:
                if str(row["src"]).casefold() not in done:
                    fh.write(json.dumps({"op": "done", "src": row["src"]},
                                        ensure_ascii=False) + "\n")
    return {"moves": len(moves), "restored": restored, "unresolved": missing,
            "no_backup": skipped_no_backup}


# Gợi ý dùng chung khi COPY bản gốc thất bại. Nguyên nhân thực tế gặp nhiều
# nhất khi chạy cả ổ: AV (Defender) nhận diện macro trong file .docm vừa được
# sao chép ra chỗ khác rồi xóa/khoá ngay, làm copy2 ném OSError (Errno 22/13).
_AV_COPY_HINT = (
    "thường do phần mềm diệt virus xoá/khoá file .docm ngay khi vừa sao chép "
    "(Defender nhận diện macro trong bản sao)"
)


def _drop_tmp(tmp: Path) -> None:
    try:
        os.unlink(_win_long(tmp))
    except OSError:
        pass


def _quarantine_convert_task(task: tuple) -> dict:
    """Một file: dọn ra file tạm → COPY bản gốc vào backup → os.replace → xóa gốc.

    Thứ tự cố ý: bản sạch được tạo TRƯỚC khi đụng vào bản gốc, bản gốc chỉ bị
    xóa sau khi bản sạch đã nằm đúng chỗ. Nhờ vậy bản sao lưu chỉ là "best
    effort": nếu AV xóa file .docm vừa copy (copy2 ném OSError) thì ta vẫn dọn
    xong file gốc và chỉ cảnh báo là không giữ được bản sao lưu — thay vì bỏ
    dở cả file như trước.

    File không phải OOXML (ZIP hỏng, .doc/.xls đổi đuôi) trả ``unsupported``
    để không bị tính là lỗi.

    Chỉ trả dict — chạy được trong ProcessPoolExecutor, không đụng Tk/console.
    """
    src_s, backup_s, existing_s, return_s, tmp_s, max_mb, deep = task
    src, backup = Path(src_s), Path(backup_s)
    returned = Path(return_s)
    existing = Path(existing_s) if existing_s else None
    # Đường dẫn tmp do luồng chính lập kế hoạch và ghi vào nhật ký; worker chỉ
    # dùng lại, không tự tạo tên theo PID của mình (nếu không nhật ký không dọn
    # được file tạm khi chết giữa chừng).
    tmp = Path(tmp_s)

    # 1) Dọn từ chính bản gốc ra file tạm: chỉ đọc bản gốc, chưa ghi đè gì.
    try:
        report = convert_one(_win_long(src), _win_long(tmp), force=True,
                             max_uncompressed_mb=max_mb, deep=deep,
                             compute_hashes=False)
    except zipfile.BadZipFile as exc:
        _drop_tmp(tmp)
        if _is_zip_source(src):
            # Nguồn là ZIP hợp lệ → lỗi ở đầu ra của tool, không được giấu.
            return {"status": "error", "removed": "", "replaced": False,
                    "warn": "", "backup_warn": "",
                    "error": f"BadZipFile: {exc}"}
        return {"status": "unsupported", "removed": "", "replaced": False,
                "warn": "", "backup_warn": "",
                "error": "không phải file OOXML (ZIP hỏng hoặc .doc/.xls đổi đuôi)"}
    except Exception as exc:
        _drop_tmp(tmp)
        return {"status": "error", "removed": "", "replaced": False,
                "warn": "", "backup_warn": "",
                "error": f"{type(exc).__name__}: {exc}"}

    # 2) Đích cũ (*.replaced) phải giữ được trước khi bị thay; không giữ được
    # thì dừng, tuyệt đối không đè mất file đang có.
    try:
        if existing is not None:
            existing.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(_win_long(returned)), str(_win_long(existing)))
    except Exception as exc:
        _drop_tmp(tmp)
        return {"status": "error", "removed": "", "replaced": False,
                "warn": "", "backup_warn": "",
                "error": f"không sao lưu được đích cũ: {type(exc).__name__}: {exc}"}

    # 3) Bản sao lưu: best-effort (xem docstring). Lỗi ở đây không chặn việc dọn.
    backup_warn = ""
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(_win_long(src)), str(_win_long(backup)))
    except Exception as exc:
        backup_warn = f"{type(exc).__name__}: {exc}"
        # copy2 hỏng giữa chừng có thể để lại bản sao cụt: xóa đi, nếu không
        # "Khôi phục từ nhật ký" sẽ trả file hỏng về chỗ bản gốc đã bị xóa.
        _drop_tmp(backup)

    # 4) Đưa bản sạch vào đúng chỗ, rồi mới xóa bản gốc (nếu đổi đuôi).
    try:
        os.replace(str(_win_long(tmp)), str(_win_long(returned)))
    except Exception as exc:
        _drop_tmp(tmp)
        return {"status": "error", "removed": "", "replaced": False,
                "warn": "", "backup_warn": backup_warn,
                "error": f"{type(exc).__name__}: {exc}"}

    removed = list(report["removed_parts"])
    if report.get("duplicate_parts"):
        removed.append("trùng tên đã bỏ:" + ",".join(report["duplicate_parts"]))
    if report.get("deep_removed"):
        removed.append("dọn sâu:" + ",".join(report["deep_removed"]))
    warn = ""
    if _resolve(returned) != _resolve(src):
        # .docm/.xlsm đổi đuôi: bản gốc phải rời vị trí cũ. Với .docx/.xlsx
        # đích chính là src nên os.replace ở trên đã thay xong, không xóa nữa.
        try:
            src.unlink()
        except OSError as exc:
            warn = f"Không xóa được bản gốc {src.name}: {exc}"
    return {"status": "ok", "removed": ";".join(removed), "error": "",
            "warn": warn, "backup_warn": backup_warn, "replaced": True}


def quarantine_convert(roots, *, backup_root, dry_run=False, excludes=(),
                       force=False, max_uncompressed_mb=512, workers=1,
                       report=None, on_progress=None, on_log=None, deep=False,
                       on_status=None, journal=None, cancel=None,
                       include_onedrive=False, backup_clean=False) -> dict:
    """Quét ổ: dọn ra tạm -> COPY bản gốc vào backup -> os.replace -> xóa bản gốc.

    Bản gốc chỉ bị xóa SAU khi đã có đầu ra sạch tại đích, nên mất điện giữa
    chừng không bao giờ làm mất tài liệu. File bị khóa/lỗi bỏ qua từng file,
    không hủy cả đợt. File đã sạch (không có gì để dọn) không bị dời/ghi lại;
    chỉ khi ``backup_clean=True`` mới copy chúng vào backup (mặc định tắt vì
    quét cả ổ có thể phải copy hàng trăm file .docx vô ích).

    Backup giữ cấu trúc: ``backup_root/<ổ>/<đường dẫn tương đối>``. Bản sao lưu
    là best-effort: AV xóa file .docm vừa copy thì vẫn dọn được file gốc, chỉ
    cảnh báo (xem ``backup_failed`` trong summary).

    Nếu đích đã có file và ``force=True``, file cũ đó cũng được copy vào backup
    với hậu tố ``.replaced`` trước khi thay — ``--restore`` trả lại được cả hai.
    """
    roots = [_win_long(normalize_drive(r)) for r in roots]
    if not roots:
        raise ConversionError("Chưa chỉ định ổ đĩa/thư mục cần quét.")
    backup_root = _win_long(Path(backup_root))
    backup_resolved = _resolve(backup_root)

    stage = _make_stage_reporter(on_status)
    stage("scan", 0, 0, f"Đang quét {', '.join(_display_path(r) for r in roots)}")

    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    skip_counts: dict[str, int] = {}
    skip_examples: dict[str, list[str]] = {}

    def note_skip(path: Path, reason: str) -> None:
        skip_counts[reason] = skip_counts.get(reason, 0) + 1
        examples = skip_examples.setdefault(reason, [])
        if len(examples) < 3:
            examples.append(_display_path(path))

    files, skipped, walk_errors = scan_office_files(
        roots, excludes,
        on_scan=lambda dirs, found: stage("scan", dirs, 0, f"{found} file tìm thấy"),
        on_skip=note_skip,
        include_onedrive=include_onedrive,
    )
    # junction/symlink có thể dẫn ra ngoài ổ đã chọn. _win_long() gọi resolve()
    # nên nếu không chặn ở đây, tool sẽ dời file ở ổ khác dù user chỉ chọn D:.
    # Path.relative_to xử lý đúng cả '\\' (Windows) lẫn '/' (POSIX). So sánh
    # chuỗi với startswith(s + "\\") trước đây làm mọi file bị coi là ngoài
    # phạm vi trên Linux/macOS (found: 0).
    scope = [_resolve(Path(_display_path(r))) for r in roots]
    safe_files: list[Path] = []
    for candidate in files:
        resolved = _resolve(Path(_display_path(candidate)))
        if not _within_any_root(resolved, scope):
            if on_log:
                on_log(f"[BỎ QUA] {_display_path(candidate)}: link dẫn ra ngoài phạm vi quét")
            continue
        safe_files.append(candidate)
    files = safe_files

    # scan trả đường dẫn thường để giữ API; ở đây mở rộng lại cho các thao tác I/O.
    files = [_win_long(p) for p in files]
    skipped = [_win_long(p) for p in skipped]
    odd_names = [p for p in files if os.path.basename(os.fspath(p)) !=
                 os.path.basename(os.fspath(p)).rstrip(" .")]
    # Không tự quét chính thư mục backup nếu nó nằm trên ổ đang quét.
    # Ghi rõ số file bị loại ở đây: nếu backup trùng ổ/phạm vi nguồn thì
    # "Tìm thấy 0 file" mà không có dòng giải thích nào là rất khó chẩn đoán.
    backup_dropped = [p for p in files if _is_within(p, backup_resolved)]
    backup_dropped_count = len(backup_dropped)
    backup_dropped_examples = [_display_path(p) for p in backup_dropped[:3]]
    files = [p for p in files if not _is_within(p, backup_resolved)]
    skipped = [p for p in skipped if not _is_within(p, backup_resolved)]

    total = len(files)
    stage("found", total, total, "Đã lập danh sách file")
    results: list[dict] = []
    journal_path = (Path(journal) if journal
                    else (_journal_path(backup_root) if not dry_run else None))
    if journal_path and not dry_run:
        swept = _sweep_journal_tmps(backup_root, on_log=on_log)
        if swept:
            log(f"[DỌN TMP] Đã xóa {swept} file tạm mồ côi từ nhật ký trước đó.")
    summary = {"found": total, "ok": 0, "error": 0, "unsupported": len(skipped),
               "dry_run": dry_run, "deep": deep, "walk_errors": walk_errors,
               "results": results, "report": str(report) if report else "",
               "restored": 0, "warnings": 0, "already_clean": 0, "force": force,
               "cloud_only": 0, "backup_failed": 0, "backup_clean": backup_clean,
               "journal": _display_path(journal_path) if journal_path else ""}

    mode = "dọn sâu" if deep else "chỉ bỏ macro VBA"
    log(f"Tìm thấy {total} file Office trên "
        f"{', '.join(_display_path(r) for r in roots)} ({mode}). "
        + ("File đã sạch vẫn được sao lưu vào backup, nhưng không dọn/ghi lại tại chỗ."
           if backup_clean else
           "File đã sạch được bỏ qua (không copy/ghi lại) — bật 'Sao lưu cả file đã sạch' nếu cần."))
    if journal_path:
        log(f"[NHẬT KÝ] {_display_path(journal_path)} "
            f"— nếu tool chết giữa chừng: --restore \"{_display_path(journal_path)}\"")
    if backup_dropped_count:
        log(f"[BỎ QUA QUÉT] {backup_dropped_count} file nằm trong thư mục backup; "
            f"ví dụ: {', '.join(backup_dropped_examples)}")
    for reason, count in skip_counts.items():
        log(f"[BỎ QUA QUÉT] {count} mục — {reason}; "
            f"ví dụ: {', '.join(skip_examples[reason])}")
    if odd_names:
        log(f"[TÊN LẠ] {len(odd_names)} file có dấu chấm/cách cuối tên "
            f"(vd: {os.path.basename(os.fspath(odd_names[0]))}) — vẫn xử lý, "
            "bản gốc được thay đúng chỗ.")
    for err in walk_errors:
        log(f"[KHÔNG QUÉT ĐƯỢC] {err}")
    for src in skipped:
        results.append({"src": _display_path(src), "backup": "", "dst": "",
                        "status": "unsupported", "removed": "",
                        "error": f"Định dạng {_office_ext(src)} chưa hỗ trợ"})
        log(f"[BỎ QUA] {src.name}: định dạng {_office_ext(src)} chưa hỗ trợ.")

    used_backups: set[str] = set()
    plans: list[dict] = []
    already_clean: list[dict] = []
    cloud_only: list[Path] = []
    # Vòng lập kế hoạch gọi _needs_cleaning() từng file (chế độ sâu đọc cả XML).
    # Không báo gì ở đây thì GUI đứng im ở "Đã lập danh sách" trước khi copy.
    for index, src in enumerate(files, 1):
        stage("prepare", index, len(files), src.name)
        returned = src.with_name(_restore_name(src).name)
        backup = _unique_path(_backup_subpath(src, roots, backup_root), used_backups)
        # Cùng thư mục với đích để os_replace nguyên tử; tên do luồng chính
        # lập kế hoạch để journal và worker cùng thấy một đường dẫn.
        tmp = returned.with_name(f"{returned.name}.dang-don-{os.getpid()}.tmp")
        # Chạy thử không tải file cloud-only về máy: chỉ lập kế hoạch, không đọc.
        is_cloud = bool(dry_run and _is_cloud_only(src))
        if is_cloud:
            cloud_only.append(src)
        needs = True if is_cloud else _needs_cleaning(src, deep)
        plan = {
            "src": src,
            "backup": backup,
            "return": returned,
            "tmp": tmp,
            "cloud_only": is_cloud,
            # --force ghi đè một file có sẵn: giữ bản cũ lại ở backup.
            "existing": (backup.with_name(backup.name + ".replaced")
                         if needs and _resolve(returned) != _resolve(src) and returned.exists()
                         else None),
            "action": "convert" if needs else "backup",
        }
        if needs:
            plans.append(plan)
        else:
            already_clean.append(plan)

    summary["cloud_only"] = len(cloud_only)
    if cloud_only:
        log(f"[CLOUD] {len(cloud_only)} file chỉ có trên cloud (OneDrive Files "
            "On-Demand) — chạy thử không tải nội dung về máy; chạy thật cần mạng "
            "và đồng bộ không tạm dừng.")

    # Thư mục có thể vừa có a.docm vừa có a.docx cũ (đầu ra lần trước) — cả hai
    # trả về a.docx. Giữ bản macro; bản kia để task --force copy vào backup
    # *.replaced rồi thay, không đưa vào plans (kẻo preflight báo trùng đích).
    by_return: dict[str, dict] = {}
    dropped: list[dict] = []
    for plan in plans:
        key = str(_resolve(plan["return"])).lower()
        other = by_return.get(key)
        if other is None:
            by_return[key] = plan
            continue
        macro_exts = (".docm", ".xlsm")
        plan_macro = _office_ext(plan["src"]) in macro_exts
        other_macro = _office_ext(other["src"]) in macro_exts
        if plan_macro and not other_macro:
            by_return[key] = plan
            skip = other
        else:
            skip = plan
        skip["skip_reason"] = f"trùng đích với {by_return[key]['src'].name}, giữ bản có macro"
        dropped.append(skip)
    if dropped:
        drop_ids = {id(p) for p in dropped}
        plans = [p for p in plans if id(p) not in drop_ids]
        already_clean.extend(dropped)

    # File sạch có cùng đích với plan convert: không backup riêng (tránh trùng),
    # task convert đã copy bản cũ vào *.replaced khi cần.
    plan_returns = {str(_resolve(p["return"])).lower() for p in plans}
    for plan in already_clean:
        if plan.get("skip_reason"):
            continue
        key = str(_resolve(plan["return"])).lower()
        if key in plan_returns:
            plan["skip_reason"] = "trùng đích với file sẽ được chuyển, bản cũ giữ ở *.replaced"

    stopped = False
    dup_skipped: list[dict] = []
    clean_skipped = 0
    for plan in already_clean:
        if cancel and cancel():
            stopped = True
            log("[HỦY] Dừng trước khi sao lưu hết file đã sạch.")
            break
        summary["already_clean"] += 1
        if plan.get("skip_reason"):
            results.append({
                "src": _display_path(plan["src"]), "backup": "", "dst": "",
                "status": "already-clean", "removed": "", "error": "",
            })
            dup_skipped.append(plan)
            continue
        if not backup_clean:
            # Mặc định không copy file đã sạch: quét cả ổ có hàng trăm .docx
            # không có gì để dọn, copy hết vừa lâu vừa không giúp hoàn tác gì.
            results.append({
                "src": _display_path(plan["src"]), "backup": "", "dst": "",
                "status": "already-clean", "removed": "", "error": "",
            })
            clean_skipped += 1
            continue
        if dry_run:
            results.append({
                "src": _display_path(plan["src"]),
                "backup": _display_path(plan["backup"]), "dst": "",
                "status": "backup-only", "removed": "", "error": "",
            })
            log(f"[CHẠY THỬ SAO LƯU] {_display_path(plan['src'])} → backup: "
                f"{_display_path(plan['backup'])} (đã sạch, không dọn/ghi lại)")
            continue
        # File sạch theo chế độ đang chạy: copy vào backup theo yêu cầu
        # "backup toàn bộ file Office", nhưng KHÔNG convert, KHÔNG thay file gốc.
        try:
            plan["backup"].parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(_win_long(plan["src"])), str(_win_long(plan["backup"])))
            _journal_write(journal_path, "done", plan)
            summary["ok"] += 1
            results.append({
                "src": _display_path(plan["src"]),
                "backup": _display_path(plan["backup"]), "dst": "",
                "status": "backed-up-clean", "removed": "", "error": "",
            })
            log(f"[SAO LƯU] {plan['src'].name}: đã sạch, đã copy vào backup "
                f"{_display_path(plan['backup'])} (không dọn/ghi lại).")
        except Exception as exc:
            summary["error"] += 1
            results.append({
                "src": _display_path(plan["src"]),
                "backup": _display_path(plan["backup"]), "dst": "",
                "status": "error", "removed": "",
                "error": f"{type(exc).__name__}: {exc}",
            })
            log(f"[LỖI SAO LƯU] {plan['src'].name}: {exc}")

    # Gộp 2 loại "bỏ qua" thành một dòng: quét cả ổ có thể có hàng trăm file,
    # mỗi file một dòng thì log không đọc được.
    if clean_skipped:
        log(f"[ĐÃ SẠCH] {clean_skipped} file không có gì để dọn — bỏ qua "
            "(không copy, không ghi lại).")
    if dup_skipped:
        names = ", ".join(p["src"].name for p in dup_skipped[:3])
        more = f" … (+{len(dup_skipped) - 3})" if len(dup_skipped) > 3 else ""
        log(f"[BỎ QUA] {len(dup_skipped)} file trùng đích với file sẽ được chuyển — "
            f"bản cũ giữ ở *.replaced trong backup. Ví dụ: {names}{more}")

    # Preflight: đích trùng một bản gốc SẼ bị thay thì hợp lệ, trùng file khác thì không.
    # .docm/.xlsm và .docx/.xlsx sạch cùng tên trả về MỘT đích. File sạch có
    # skip_reason đã được giữ lại trong backup *.replaced bởi task của bản macro.
    moving = {_resolve(p["src"]) for p in plans}
    moving |= {_resolve(p["return"]) for p in already_clean if p.get("skip_reason")}
    returned_keys: set[str] = set()
    collisions: dict[int, str] = {}
    for plan in plans:
        returned = plan["return"]
        key = str(_resolve(returned)).lower()
        if key in returned_keys:
            collisions[id(plan)] = "hai file cùng trả về một đích"
        returned_keys.add(key)
        if returned.exists() and _resolve(returned) not in moving and not force:
            collisions[id(plan)] = f"đích đã tồn tại: {returned}"
        if _is_within(returned, backup_resolved):
            collisions[id(plan)] = f"đích nằm trong thư mục backup: {returned}"
    if collisions and not dry_run:
        first = next(iter(collisions.values()))
        raise ConversionError(
            f"{len(collisions)} file không trả về được. {first}. "
            "Dùng --force nếu muốn ghi đè."
        )

    # File sạch có skip_reason: nếu plan convert bị chặn bởi preflight (dry-run
    # hoặc không force), không gọi nó là *.replaced vì sẽ không có convert.
    blocked_returns = {str(_resolve(p["return"])).lower() for p in plans
                       if id(p) in collisions}
    for plan in already_clean:
        if plan.get("skip_reason") and "replaced" in plan["skip_reason"]:
            key = str(_resolve(plan["return"])).lower()
            if key in blocked_returns:
                plan["skip_reason"] = "trùng đích với file sẽ được chuyển (file convert bị chặn)"

    # total ở trên là số ứng viên (cả file đã sạch) để giữ nghĩa dòng "Tìm thấy".
    # Tiến độ phải đếm theo số file THỰC xử lý, nếu không GUI hiện 1/3 dù chỉ dọn 1 file.
    n = len(plans)

    if dry_run:
        for index, plan in enumerate(plans, 1):
            reason = collisions.get(id(plan), "")
            if not reason and plan.get("cloud_only"):
                reason = "File chỉ có trên cloud — chạy thật sẽ tải về để dọn"
            results.append({
                "src": _display_path(plan["src"]), "backup": _display_path(plan["backup"]),
                "dst": _display_path(plan["return"]),
                "status": "error" if collisions.get(id(plan)) else "dry-run", "removed": "",
                "error": reason,
            })
            log(f"[CHẠY THỬ] {_display_path(plan['src'])} → backup: {_display_path(plan['backup'])}"
                f" → trả về: {_display_path(plan['return'])}"
                + (f"  [{reason}]" if reason else ""))
            stage("dry", index, n, plan["src"].name)
            if on_progress:
                on_progress(index, n)
        _write_quarantine_report(report, results)
        return summary

    # Nhật ký ghi TRƯỚC khi đụng vào từng file, và CHỈ cho file thực sự được
    # nộp: hủy sớm không được để lại dòng 'copy' của file chưa đụng vào.
    stage("clean", 0, n, "Bắt đầu dọn (bản gốc được sao lưu sau khi có bản sạch)")

    def task_for(plan: dict) -> tuple:
        return (str(plan["src"]), str(plan["backup"]),
                str(plan["existing"]) if plan["existing"] else "",
                str(plan["return"]), str(plan["tmp"]), max_uncompressed_mb, deep)

    def handle(plan: dict, outcome: dict, index: int) -> None:
        status = outcome["status"]
        if status == "ok":
            if outcome.get("backup_warn"):
                _journal_write(journal_path, "backup_failed", plan)
            _journal_write(journal_path, "replace", plan)
            _journal_write(journal_path, "done", plan)
            summary["ok"] += 1
            bnote = ""
            src_note = f"(bản gốc ở {_display_path(plan['backup'])})"
            if outcome.get("backup_warn"):
                # AV xóa file .docm vừa copy: vẫn dọn được, chỉ mất bản sao lưu.
                summary["backup_failed"] += 1
                src_note = "(bản gốc KHÔNG còn bản sao lưu)"
                hint = (_AV_COPY_HINT if _office_ext(plan["src"]) in
                        (".docm", ".xlsm") else "kiểm tra dung lượng/quyền ghi")
                bnote = (f" — không lưu được bản sao lưu ({outcome['backup_warn']}; "
                         f"{hint})")
            log(f"[OK] {plan['src'].name} → {_display_path(plan['return'])} "
                f"{src_note}{bnote}")
            if outcome.get("warn"):
                # Đây là lỗi không xóa được bản gốc, KHÔNG phải đã khôi phục.
                summary["warnings"] += 1
                log(f"[CẢNH BÁO] {outcome['warn']} — bản gốc vẫn ở backup")
        elif status == "unsupported":
            summary["unsupported"] += 1
            log(f"[BỎ QUA] {plan['src'].name}: {outcome['error']} — giữ nguyên file gốc.")
        else:
            summary["error"] += 1
            log(f"[LỖI] {plan['src'].name}: {outcome['error']} — bản gốc không bị đụng vào")
        results.append({
            "src": _display_path(plan["src"]), "backup": _display_path(plan["backup"]),
            "dst": _display_path(plan["return"]), "status": outcome["status"],
            "removed": outcome["removed"], "error": outcome["error"],
        })
        stage("convert", index, n, plan["src"].name)
        stage("finish", index, n, plan["src"].name)
        if on_progress:
            on_progress(index, n)

    submitted: list[tuple[dict, object]] = []
    try:
        if workers > 1 and plans:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for plan in plans:
                    if cancel and cancel():
                        stopped = True
                        break
                    _journal_write(journal_path, "copy", plan)
                    stage("clean", len(submitted) + 1, n, plan["src"].name)
                    submitted.append((plan, pool.submit(_quarantine_convert_task,
                                                        task_for(plan))))
                # Hủy không được làm mất kết quả của file đã nộp: thu hết các
                # future rồi mới ghi replace/done và báo cáo.
                for index, (plan, future) in enumerate(submitted, 1):
                    handle(plan, future.result(), index)
        else:
            for index, plan in enumerate(plans, 1):
                if cancel and cancel():
                    stopped = True
                    break
                _journal_write(journal_path, "copy", plan)
                stage("clean", index, n, plan["src"].name)
                handle(plan, _quarantine_convert_task(task_for(plan)), index)
    except BaseException:
        # BrokenProcessPool / Ctrl+C / lỗi callback: bản gốc không nằm trong
        # backup nên không mất. File đang dở thì nhật ký 'copy' đã có sẵn.
        if journal_path:
            log(f"[DỪNG KHẨN CẤP] bản gốc vẫn ở chỗ cũ; nếu có file đang dở, "
                f"chạy --restore \"{_display_path(journal_path)}\"")
        _write_quarantine_report(report, results)
        raise

    if stopped:
        log("[HỦY] Dừng ở điểm an toàn — file đã nộp vẫn được ghi đầy đủ vào nhật ký.")
    stage("done", n, n, "")
    _write_quarantine_report(report, results)
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Chuyển .docm/.xlsm sang .docx/.xlsx, dọn lại .docx/.xlsx có dấu vết "
            "macro — sạch, không thực thi macro."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ví dụ:\n"
            "  python docm_to_docx.py input.docm\n"
            "  python docm_to_docx.py input.docx --deep\n"
            "  python docm_to_docx.py input.xlsm --deep\n"
            "  python docm_to_docx.py input.docm -o sach.docx --force\n"
            "  python docm_to_docx.py *.docm --output-dir ./clean\n"
            "  python docm_to_docx.py --scan-root C:\\Users\\Me\\Documents --dry-run\n"
            "  python docm_to_docx.py --scan-root C:\\Users\\Me --output-root D:\\docm-sach --deep\n"
        ),
    )
    mode = p.add_argument_group("Chế độ dọn")
    mode.add_argument("--deep", action="store_true",
                      help="Dọn sâu: OLE/ActiveX, DDE, link ngoài (cả hyperlink), metadata. "
                           "Mặc định chỉ bỏ macro VBA.")
    p.add_argument("inputs", nargs="*", type=Path,
                   help="File .docm/.docx/.xlsm/.xlsx (chế độ chọn tay).")
    p.add_argument("-o", "--output", type=Path, help="Đường dẫn đầu ra (chỉ với 1 file input).")
    p.add_argument("--output-dir", type=Path, help="Thư mục chứa các file .docx đầu ra.")
    p.add_argument("--force", action="store_true", help="Ghi đè file đầu ra đã tồn tại.")
    p.add_argument("--max-uncompressed-mb", type=int, default=512,
                   help="Giới hạn dung lượng giải nén, mặc định 512 MB.")
    p.add_argument("--allow-other-ext", action="store_true",
                   help="Cho phép input có đuôi khác (vẫn kiểm tra cấu trúc OOXML).")

    bulk = p.add_argument_group("Quét hàng loạt")
    bulk.add_argument("--scan-root", action="append", type=Path, default=[],
                      help="Thư mục gốc cần quét đệ quy (có thể lặp lại).")
    bulk.add_argument("--output-root", type=Path,
                      help="Thư mục đích, giữ nguyên cấu trúc thư mục.")
    bulk.add_argument("--in-place", action="store_true",
                      help="Ghi bản sạch cạnh file gốc (docx/xlsx -> ..._sach.*).")
    bulk.add_argument("--dry-run", action="store_true",
                      help="Chỉ liệt kê file sẽ xử lý, không ghi gì.")
    bulk.add_argument("--exclude", action="append", default=[],
                      help="Tên/glob thư mục hoặc file cần bỏ qua (có thể lặp lại).")
    bulk.add_argument("--include-onedrive", action="store_true",
                      help="Quét cả thư mục OneDrive (mặc định bị loại). Chỉ dùng khi "
                           "thực sự muốn dọn file trong OneDrive; file cloud-only sẽ "
                           "được tải về khi chạy thật.")
    bulk.add_argument("--workers", type=int, default=1,
                      help="Số tiến trình chuyển đổi song song, mặc định 1.")
    bulk.add_argument("--report", type=Path,
                      help="Ghi bảng kết quả ra file CSV (UTF-8 có BOM).")
    bulk.add_argument("--quarantine", type=Path,
                      help="Sau khi chuyển xong, dời bản gốc vào thư mục này.")
    bulk.add_argument("--scan-drive", action="append", default=[],
                      help="Ổ đĩa cần quét, có thể lặp lại (VD: D:). Dùng với --backup-root.")
    bulk.add_argument("--backup-root", type=Path,
                      help="Luồng cách ly: COPY bản gốc vào đây, dọn, rồi trả file sạch "
                           "về đúng chỗ. Dùng với --scan-drive hoặc --scan-root.")
    bulk.add_argument("--backup-clean", action="store_true",
                      help="Luồng cách ly: copy cả file đã sạch vào backup "
                           "(mặc định bỏ qua để chạy nhanh).")
    bulk.add_argument("--restore", type=Path, metavar="NHAT_KY",
                      help="Khôi phục bản gốc từ nhật ký JSONL nếu lần chạy trước bị ngắt.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.restore:
        try:
            result = restore_from_journal(args.restore, on_log=print)
        except ConversionError as exc:
            print(f"LỖI: {exc}", file=sys.stderr)
            return 2
        print(f"\nKhôi phục: {result['restored']}/{result['moves']} file "
              f"| chưa xử lý được: {result['unresolved']}"
              + (f" | không có bản sao lưu: {result['no_backup']}"
                 if result.get("no_backup") else ""))
        return 1 if result["unresolved"] else 0

    if args.output and args.output_dir:
        print("Lỗi: không dùng --output và --output-dir cùng lúc.", file=sys.stderr)
        return 2
    if args.output and len(args.inputs) > 1:
        print("Lỗi: --output chỉ dùng được với một file input.", file=sys.stderr)
        return 2

    drive_mode = bool(args.scan_drive)
    bulk_mode = bool(args.scan_root) or drive_mode
    if bulk_mode and args.inputs:
        print("Lỗi: không dùng --scan-root/--scan-drive cùng danh sách file input.",
              file=sys.stderr)
        return 2
    if not bulk_mode and not args.inputs:
        print("Lỗi: hãy truyền file .docm/.docx/.xlsm/.xlsx hoặc dùng "
              "--scan-root/--scan-drive.", file=sys.stderr)
        return 2
    if bulk_mode and (args.output or args.output_dir):
        print("Lỗi: chế độ quét dùng --output-root / --in-place, không dùng -o / --output-dir.",
              file=sys.stderr)
        return 2
    if drive_mode and args.scan_root:
        print("Lỗi: không dùng --scan-drive cùng --scan-root.", file=sys.stderr)
        return 2
    if drive_mode and not args.backup_root:
        print("Lỗi: --scan-drive cần --backup-root (nơi chứa bản gốc đã cách ly).",
              file=sys.stderr)
        return 2
    if args.backup_root and not bulk_mode:
        print("Lỗi: --backup-root cần --scan-drive hoặc --scan-root.", file=sys.stderr)
        return 2
    if args.backup_root and (args.output_root or args.in_place or args.quarantine):
        print("Lỗi: --backup-root không dùng với --output-root / --in-place / --quarantine.",
              file=sys.stderr)
        return 2
    if args.workers < 1:
        print("Lỗi: --workers phải >= 1.", file=sys.stderr)
        return 2

    # Luồng cách ly: dời bản gốc vào backup -> dọn -> trả file sạch về chỗ cũ.
    if drive_mode or (bulk_mode and args.backup_root):
        try:
            summary = quarantine_convert(
                args.scan_drive if drive_mode else args.scan_root,
                backup_root=args.backup_root,
                dry_run=args.dry_run,
                excludes=args.exclude,
                force=args.force,
                max_uncompressed_mb=args.max_uncompressed_mb,
                workers=args.workers,
                report=args.report,
                deep=args.deep,
                on_log=print,
                include_onedrive=args.include_onedrive,
                backup_clean=args.backup_clean,
            )
        except ConversionError as exc:
            print(f"LỖI: {exc}", file=sys.stderr)
            return 2
        # Core đã in [KHÔNG QUÉT ĐƯỢC] qua on_log=print — không in lại lần 2.
        tail = " (chạy thử)" if summary["dry_run"] else ""
        print(f"\nTổng: {summary['found']} file | OK: {summary['ok']} | "
              f"Lỗi: {summary['error']} | Đã khôi phục: {summary['restored']}{tail}")
        if summary.get("warnings"):
            print(f"Cảnh báo: {summary['warnings']} file không xóa được bản gốc "
                  "(bản gốc vẫn ở thư mục backup).")
        if summary.get("backup_failed"):
            print(f"Cảnh báo: {summary['backup_failed']} file đã dọn nhưng KHÔNG lưu được "
                  "bản sao lưu (thường do AV xóa file .docm vừa copy).")
        if summary["unsupported"]:
            print(f"Bỏ qua: {summary['unsupported']} file không phải OOXML / định dạng "
                  "chưa hỗ trợ (giữ nguyên, xem báo cáo CSV nếu có).")
        if summary.get("already_clean"):
            print(f"Đã sạch: {summary['already_clean']} file — không cần dọn"
                  + (", đã sao lưu vào backup." if summary.get("backup_clean")
                     else ", bỏ qua (không copy)."))
        if summary["dry_run"]:
            planned = sum(1 for r in summary["results"] if r.get("status") == "dry-run")
            print(f"Sẽ dọn: {planned} file (chạy thật sẽ COPY vào backup, dọn rồi "
                  "thay tại chỗ).")
        if summary.get("cloud_only"):
            print(f"Cloud-only: {summary['cloud_only']} file — chạy thử không tải về; "
                  "chạy thật cần mạng và đồng bộ không tạm dừng.")
        if summary["report"]:
            print(f"Báo cáo CSV: {summary['report']}")
        return 1 if summary["error"] else 0

    if bulk_mode:
        try:
            summary = bulk_convert(
                args.scan_root,
                output_root=args.output_root,
                in_place=args.in_place,
                dry_run=args.dry_run,
                excludes=args.exclude,
                force=args.force,
                max_uncompressed_mb=args.max_uncompressed_mb,
                workers=args.workers,
                report=args.report,
                quarantine=args.quarantine,
                deep=args.deep,
                on_log=print,
                include_onedrive=args.include_onedrive,
            )
        except ConversionError as exc:
            print(f"LỖI: {exc}", file=sys.stderr)
            return 2
        # Core đã in [KHÔNG QUÉT ĐƯỢC] qua on_log=print — không in lại lần 2.
        tail = " (chạy thử)" if summary["dry_run"] else ""
        print(f"\nTổng: {summary['found']} file | OK: {summary['ok']} | Lỗi: {summary['error']}{tail}")
        if summary.get("warnings"):
            print(f"Cảnh báo: {summary['warnings']} file không dời được bản gốc "
                  "vào quarantine (bản gốc vẫn ở chỗ cũ).")
        if summary["unsupported"]:
            print(f"Bỏ qua: {summary['unsupported']} file định dạng chưa hỗ trợ "
                  "(xem báo cáo CSV nếu có).")
        if summary.get("already_clean"):
            print(f"Đã sạch: {summary['already_clean']} file "
                  "— đã sao lưu vào backup, không dọn/ghi lại tại chỗ.")
        if summary.get("cloud_only"):
            print(f"Cloud-only: {summary['cloud_only']} file — chạy thử không tải về; "
                  "chạy thật cần mạng và đồng bộ không tạm dừng.")
        if summary["report"]:
            print(f"Báo cáo CSV: {summary['report']}")
        return 1 if summary["error"] else 0

    failures = 0
    for src in args.inputs:
        if args.output:
            dst = args.output
        else:
            odd_ext = args.allow_other_ext and _office_ext(src) not in SUPPORTED_INPUT_EXTS
            dst = default_destination(src, args.output_dir,
                                      sniff_output_ext(src) if odd_ext else None)
        try:
            _print_report(convert_one(
                src, dst, force=args.force,
                max_uncompressed_mb=args.max_uncompressed_mb,
                deep=args.deep, allow_other_ext=args.allow_other_ext,
            ))
        except (ConversionError, OSError, zipfile.BadZipFile, RuntimeError) as exc:
            failures += 1
            print(f"LỖI {src}: {exc}", file=sys.stderr)

    if failures:
        print(f"\nHoàn tất với {failures} lỗi.", file=sys.stderr)
        return 1
    return 0


def _print_report(report: dict) -> None:
    mode = "DỌN SÂU" if report.get("mode") == "deep" else "Chỉ bỏ macro VBA"
    print(f"[OK] {report['input']}  ->  {report['output']}  [{mode}]")
    print(f"     Đã xóa: {', '.join(report['removed_parts']) or '(không có phần VBA)'}")
    if report.get("deep_removed"):
        print(f"     Dọn sâu: {', '.join(report['deep_removed'])}")
    print(f"     Đã sửa: {', '.join(report['changed_parts']) or '(không thay đổi)'}")
    if report.get("duplicate_parts"):
        print(f"     Trùng tên đã bỏ: {', '.join(report['duplicate_parts'])}")
    print(f"     SHA-256: {report['sha256_input'][:16]}... -> {report['sha256_output'][:16]}...")


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
