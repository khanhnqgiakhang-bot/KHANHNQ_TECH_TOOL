#!/usr/bin/env python3
"""Trợ lý dọn sâu cho docm_to_docx.py — OLE / ActiveX / DDE / link / metadata.

Module này chỉ chứa hàm thuần, không đọc/ghi file. Khi ``deep=False``,
docm_to_docx.py không gọi vào đây nên luồng "chỉ bỏ macro VBA" giữ nguyên.

Nguyên tắc: cắt bằng regex trên byte XML thay vì parse lại bằng ElementTree.
ET đổi prefix namespace (w: -> ns0:) và có thể làm hỏng mc:Ignorable của Word.
Khi bỏ hyperlink thì MỞ nội dung (giữ chữ), không xóa cả đoạn văn.

Fail-closed: XML lạ (UTF-16, entity/DTD, không decode được) bị TỪ CHỐI thay vì
âm thầm bỏ qua — nếu không, kẻ gửi file có thể né toàn bộ khâu dọn sâu.
"""

from __future__ import annotations

import html
import posixpath
import re
from xml.etree import ElementTree as ET

RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

# Part bị xóa ở chế độ dọn sâu.
DEEP_PART_MARKERS = (
    "/embeddings/",      # đối tượng OLE nhúng
    "/activex/",         # điều khiển ActiveX
    "/ctrlprops/",       # điều khiển form
    "/externallinks/",   # link ngoài của Excel
    "/customxml/",       # XML tùy biến (hay chứa payload)
    "/_xmlsignatures/",  # chữ ký cũ, sau khi sửa file đã vô hiệu
    "/docprops/",        # metadata tiêu đề/tác giả/lịch sử
    "/querytables/",     # truy vấn dữ liệu ngoài
    "/printersettings/", # cấu hình máy in (có thể lộ UNC)
    "/glossary/",       # AutoText/bảng mẫu ít dùng
    "/webextensions/",  # add-in web nhúng
    "/xl/macrosheets/",  # macro Excel 4.0 (core cũng xóa ở cả 2 chế độ)
    "/xl/dialogsheets/",
    "/xl/intlmacrosheets/",
)
DEEP_PART_SUFFIXES = (
    "/connections.xml",
    "/people.xml",
    "/comments.xml",
    ".odttf",            # font nhúng mã hóa (có thể giấu payload)
)
# Excel đôi khi đánh số các part comment (commentsExtended1.xml, commentsIds2.xml).
# So khớp regex trên tên đã lower() — viết hoa hằng số cũ làm chúng sống sót.
_COMMENT_PART_RE = re.compile(r"/comments(?:extended|ids|extensible)\d*\.xml$")

# Loại relationship bị xóa, kể cả hyperlink web (theo yêu cầu dọn sạch link).
# customUI/ui/extensibility được core xóa ở MỌI chế độ vì là callback của VBA;
# có mặt ở đây để chế độ sâu cũng tự kiểm chứng được (phòng file không chuẩn).
BAD_REL_TYPE_MARKERS = (
    "vba", "oleobject", "externallink", "attachedtemplate",
    "hyperlink", "comment", "people", "connection", "querytable",
    "ui/extensibility", "customui",
)

_PREFIX = r"(?:[\w.-]+:)?"
_DROP = lambda m: ""  # noqa: E731
_UNWRAP = lambda m: m.group(1)  # noqa: E731

# (regex, cách thay) — "field"/"formula" chỉ cắt khi có chỉ dẫn nguy hiểm.
_XML_RULES: tuple[tuple[re.Pattern, object, str], ...] = (
    # Tempered dot: không nuốt một <object> khác. Pattern `.*?</object>` cũ
    # quét tới cuối file cho MỖI thẻ mở khi thiếu </object> -> O(n^2) trên
    # document có hàng ngàn <w:object> bị hỏng cấu trúc.
    (re.compile(
        rf"<{_PREFIX}object\b[^>]*>"
        rf"(?:(?!</?{_PREFIX}object\b).)*"
        rf"</{_PREFIX}object\s*>", re.I | re.S), _DROP, "ole"),
    (re.compile(rf"<{_PREFIX}object\b[^>]*/>", re.I), _DROP, "ole"),
    (re.compile(rf"<{_PREFIX}control\b[^>]*>.*?</{_PREFIX}control\s*>", re.I | re.S), _DROP, "ole"),
    (re.compile(rf"<{_PREFIX}control\b[^>]*/>", re.I), _DROP, "ole"),
    (re.compile(rf"<{_PREFIX}OLEObject\b[^>]*/>", re.I), _DROP, "ole"),
    (re.compile(rf"<{_PREFIX}dde\b[^>]*>.*?</{_PREFIX}dde\s*>", re.I | re.S), _DROP, "dde"),
    (re.compile(rf"<{_PREFIX}dde\b[^>]*/>", re.I), _DROP, "dde"),
    (re.compile(rf"<{_PREFIX}hlink(?:Click|Hover)\b[^>]*/>", re.I), _DROP, "link"),
    (re.compile(rf"<{_PREFIX}hyperlink\b[^>]*/>", re.I), _DROP, "link_always"),
    # Giữ lại chữ trong hyperlink, chỉ bỏ vỏ link + r:id.
    (re.compile(rf"<{_PREFIX}hyperlink\b[^>]*>(.*?)</{_PREFIX}hyperlink\s*>", re.I | re.S), _UNWRAP, "link_always"),
    # Sau khi bóc vỏ, <w:hyperlinks> có thể còn trống — để lại vỏ rỗng làm
    # Word/Excel báo repair. Chạy sau hai rule hyperlink ở trên.
    (re.compile(rf"<{_PREFIX}hyperlinks\b[^>]*>\s*</{_PREFIX}hyperlinks\s*>", re.I), _DROP, "link_always"),
    # altChunk/subDoc nhúng cả một gói khác — phải bỏ ở chế độ sâu.
    (re.compile(rf"<{_PREFIX}altChunk\b[^>]*>.*?</{_PREFIX}altChunk\s*>", re.I | re.S), _DROP, "embed"),
    (re.compile(rf"<{_PREFIX}altChunk\b[^>]*/>", re.I), _DROP, "embed"),
    (re.compile(rf"<{_PREFIX}subDoc\b[^>]*/>", re.I), _DROP, "link_always"),
    # Comments/customXml bị xóa hẳn thì không được để tham chiếu treo lại.
    (re.compile(rf"<{_PREFIX}commentRangeStart\b[^>]*/>", re.I), _DROP, "comment_ref"),
    (re.compile(rf"<{_PREFIX}commentRangeEnd\b[^>]*/>", re.I), _DROP, "comment_ref"),
    (re.compile(rf"<{_PREFIX}commentReference\b[^>]*/>", re.I), _DROP, "comment_ref"),
    (re.compile(rf"<{_PREFIX}dataBinding\b[^>]*/>", re.I), _DROP, "databinding"),
    (re.compile(rf"<{_PREFIX}fldSimple\b[^>]*>(.*?)</{_PREFIX}fldSimple\s*>", re.I | re.S), _UNWRAP, "field"),
    # "field_group" được xử lý riêng: gom instrText theo fldChar begin..end.
    (re.compile(rf"<{_PREFIX}instrText\b[^>]*>.*?</{_PREFIX}instrText\s*>", re.I | re.S), _DROP, "field_group"),
    (re.compile(r"<f(?:\s[^>]*)?>.*?</f>", re.I | re.S), _DROP, "formula"),
    (re.compile(rf"<{_PREFIX}externalReference\b[^>]*/>", re.I), _DROP, "link_always"),
    (re.compile(rf"<{_PREFIX}definedName\b[^>]*>.*?</{_PREFIX}definedName\s*>", re.I | re.S), _DROP, "formula"),
    # Metadata nằm trong settings.xml — giữ lại phần còn lại của file.
    (re.compile(rf"<{_PREFIX}attachedTemplate\b[^>]*/>", re.I), _DROP, "metadata"),
    (re.compile(rf"<{_PREFIX}rsids\b[^>]*>.*?</{_PREFIX}rsids\s*>", re.I | re.S), _DROP, "metadata"),
    (re.compile(rf"<{_PREFIX}docVars\b[^>]*>.*?</{_PREFIX}docVars\s*>", re.I | re.S), _DROP, "metadata"),
)

# Thuộc tính tham chiếu tới relationship đã bị xóa (r:id, r:embed, r:link…).
_RID_ATTR = re.compile(
    rf'\s{_PREFIX}(?:id|embed|link|rlink|r:id)\s*=\s*"(rId\d+)"',
    re.I,
)


def is_deep_dangerous_part(name: str) -> bool:
    """True nếu part nên bị xóa ở chế độ dọn sâu."""
    n = "/" + name.lower().replace("\\", "/")
    if any(marker in n for marker in DEEP_PART_MARKERS):
        return True
    if any(n.endswith(suffix) for suffix in DEEP_PART_SUFFIXES):
        return True
    if _COMMENT_PART_RE.search(n):
        return True
    return False


def serialize_relationships(root: ET.Element) -> bytes:
    """Ghi .rels với namespace mặc định, giữ style OOXML."""
    xml = ET.tostring(root, encoding="unicode")
    xml = xml.replace(f'xmlns:ns0="{RELATIONSHIPS_NS}"', 'xmlns="' + RELATIONSHIPS_NS + '"')
    xml = xml.replace("ns0:", "")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + xml).encode("utf-8")


def _owner_of_rels(rels_name: str) -> str | None:
    """word/_rels/document.xml.rels -> word/document.xml; _rels/.rels -> None."""
    name = rels_name.replace("\\", "/").lower()
    marker = "/_rels/"
    if marker in name:
        base, _, tail = name.partition(marker)
        return (base + "/" + tail[:-5]) if base else None  # bỏ ".rels"
    return None


def _resolve_target(owner: str | None, target: str) -> str:
    """Giải target tương đối của relationship thành đường dẫn part đầy đủ."""
    t = target.replace("\\", "/").split("#", 1)[0]
    if t.startswith("/"):
        return posixpath.normpath(t.lstrip("/")).lower()
    if not owner:
        return posixpath.normpath(t).lower()
    return posixpath.normpath(posixpath.join(posixpath.dirname(owner), t)).lower()


# Tên công khai để core xác định part chủ của một file .rels và giải target.
rels_owner = _owner_of_rels
resolve_target = _resolve_target


def strip_relationships(data: bytes, part_name: str,
                        removed_parts: frozenset[str] | set[str] = ()) -> tuple[bytes, bool, set[str]]:
    """Xóa relationship nguy hiểm hoặc trỏ tới part sắp bị xóa.

    Trả về (xml, changed, removed_rids). removed_rids là rId cục bộ của
    chính part này — caller phải dùng nó khi sửa XML của part tương ứng.
    """
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"{part_name} không hợp lệ: {exc}") from exc

    owner = _owner_of_rels(part_name)
    removed: set[str] = set()
    deleted = frozenset(p.lower() for p in removed_parts)

    for child in list(root):
        if child.tag.rsplit("}", 1)[-1] != "Relationship":
            continue
        type_value = (child.get("Type") or "").lower()
        mode = (child.get("TargetMode") or "").lower()
        target = _resolve_target(owner, child.get("Target") or "")
        bad = (
            mode == "external"
            or any(m in type_value for m in BAD_REL_TYPE_MARKERS)
            or (deleted and target in deleted)
        )
        if bad:
            rid = child.get("Id") or ""
            if rid:
                removed.add(rid)
            root.remove(child)

    if not removed:
        return data, False, removed
    return serialize_relationships(root), True, removed


# Từ khóa field/công thức buộc xóa. Entity số (&amp;#68;DE;) được giải mã trước
# khi so khớp nên không né được bằng cách viết mã ký tự.
# So khớp theo ranh giới từ: substring thuần nhận nhầm "HidDDEn", "DateAdded",
# "LINKed" -> xóa công thức/definedName hợp lệ (mất dữ liệu thật).
_DANGEROUS_WORDS = (
    "DDEAUTO", "DDE", "HYPERLINK", "OLEOBJECT", "MACROBUTTON",
    "INCLUDETEXT", "INCLUDEPICTURE", "LINK", "IMPORT", "DATABASE",
)
# Đây là chuỗi ký tự (URL/UNC) chứ không phải từ —— giữ so khớp substring.
_DANGEROUS_MARKERS = ("HTTP://", "HTTPS://", "FILE://", "\\\\")
_DANGEROUS_WORD_RE = re.compile(
    "(?:" + "|".join(rf"\b{re.escape(word)}\b" for word in _DANGEROUS_WORDS) + ")"
)
_XML_DECL = re.compile(rb"<\?xml[^>]*\bencoding\s*=\s*[\"']([^\"']+)[\"']", re.I)
_DTD = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)
_ALLOWED_XML_ENCODINGS = frozenset({"utf-8", "utf8", "us-ascii", "ascii"})
_FIELD_BEGIN = re.compile(
    rf"<{_PREFIX}fldChar\b[^>]*\bfldCharType\s*=\s*[\"']begin[\"'][^>]*>", re.I)
_FIELD_END = re.compile(
    rf"<{_PREFIX}fldChar\b[^>]*\bfldCharType\s*=\s*[\"']end[\"'][^>]*>", re.I)
_INSTR = re.compile(
    rf"<{_PREFIX}instrText\b[^>]*>(.*?)</{_PREFIX}instrText\s*>", re.I | re.S)
_SHARED_FORMULA = re.compile(r"\bt\s*=\s*[\"']shared[\"']", re.I)
# Master của shared formula: <f t="shared" si="0">NOI DUNG</f>. Con trỏ tới
# master bằng <f t="shared" si="0"/> (không có nội dung). Phải xóa CẢ ô con —
# để lại con mà mất master là Excel báo "repair" ngay khi mở.
_SHARED_MASTER = re.compile(
    r"<f\b(?=[^>]*\bt\s*=\s*[\"']shared[\"'])"
    r"[^>]*\bsi\s*=\s*[\"'](\d+)[\"'][^>]*>(.*?)</f\s*>", re.I | re.S)
_SHARED_SI_REF = re.compile(
    r"<f\b[^>]*\bsi\s*=\s*[\"'](\d+)[\"'][^>]*>", re.I)
# Nhánh tự đóng phải ĐỨNG TRƯỚC: nếu không, với re.S nhánh `<c ...>.*?</c>`
# nuốt luôn các ô <c .../> đứng giữa cho tới </c> sau cùng.
_CELL = re.compile(r"<c\b[^>]*/>|<c\b[^>]*>.*?</c\s*>", re.I | re.S)
_F_SELF = re.compile(r"<f\b[^>]*/>", re.I)
_F_WITH_BODY = re.compile(r"<f\b[^>]*>.*?</f\s*>", re.I | re.S)


def _normalize_instruction(text: str) -> str:
    """Giải mã entity rồi GỘP khoảng trắng thành một dấu cách trước khi so khớp.

    Không được xóa hết khoảng trắng: ``DDE calc.exe`` biến thành ``DDECALC.EXE``
    thì ``\\bDDE\\b`` không khớp nữa — đây là hồi quy bảo mật. Ngược lại cũng
    không được chèn dấu cách khi nối instrText: ``DD`` + ``E calc.exe`` phải
    thành ``DDE calc.exe`` để bắt lệnh bị tách qua nhiều run. Vì vậy thứ tự là:
    nối nguyên văn (ở _dangerous_instr_spans) → unescape → collapse whitespace.
    """
    decoded = text
    # Giải mã nhiều lớp (&amp;#68;DE; -> &#68;DE; -> DDE) nhưng giới hạn 3 lượt
    # để không bị vòng lặp trên nội dung lạ.
    for _ in range(3):
        nxt = html.unescape(decoded)
        if nxt == decoded:
            break
        decoded = nxt
    return re.sub(r"\s+", " ", decoded).upper()


def _is_dangerous_command(upper: str) -> bool:
    """Chỉ lệnh/URL nguy hiểm — KHÔNG gồm tham chiếu ngoài [1]Sheet!A1."""
    return bool(_DANGEROUS_WORD_RE.search(upper)
                or any(marker in upper for marker in _DANGEROUS_MARKERS))


def _is_dangerous_instruction(text: str) -> bool:
    upper = _normalize_instruction(text)
    if _is_dangerous_command(upper):
        return True
    # Tham chiếu ngoài kiểu Excel: [1]Sheet1!A1, 'C:\path\[file.xlsx]Sheet1'!A1
    # Chỉ áp dụng cho công thức thường. Shared formula dạng [1]Sheet!A1 vẫn
    # được giữ (xóa master mà nhỡ ô con si= làm Excel repair).
    return bool(re.search(r"\[\d+\]", upper))


def _dangerous_instr_spans(text: str) -> set[tuple[int, int]]:
    """Gom instrText trong cặp fldChar begin..end rồi mới phân loại.

    Word thường tách một lệnh field thành nhiều <w:r><w:instrText>; so khớp
    từng đoạn riêng lẻ có thể bỏ sót lệnh bị chia ở hai thẻ kề nhau.

    Quét một lượt theo thứ tự vị trí bằng stack thay vì search lại từ đầu cho
    mỗi ``begin`` — cách cũ tốn O(n^2) với tài liệu có nhiều field (n begin
    dùng chung một end). Field lẻ ở cuối vẫn được xét khi kết thúc.
    """
    instrs = list(_INSTR.finditer(text))
    if not instrs:
        return set()

    # (vị trí, ưu tiên, loại, payload). finditer đã trả về thứ tự tăng dần.
    events: list[tuple[int, int, str, int]] = []
    for m in _FIELD_BEGIN.finditer(text):
        events.append((m.start(), 0, "begin", 0))
    for idx, m in enumerate(instrs):
        events.append((m.start(), 1, "instr", idx))
    for m in _FIELD_END.finditer(text):
        events.append((m.start(), 2, "end", 0))
    events.sort(key=lambda e: (e[0], e[1]))

    spans: set[tuple[int, int]] = set()
    stack: list[list[int]] = []

    def finish(frame: list[int]) -> None:
        if not frame:
            return
        joined = "".join(instrs[j].group(1) for j in frame)
        if _is_dangerous_instruction(joined):
            for j in frame:
                spans.add((instrs[j].start(), instrs[j].end()))

    for _, _, kind, payload in events:
        if kind == "begin":
            stack.append([])
        elif kind == "instr":
            if stack:
                stack[-1].append(payload)
        elif stack:
            finish(stack.pop())
    while stack:
        finish(stack.pop())
    return spans


def assert_safe_xml(data: bytes, part_name: str = "XML") -> None:
    """Fail-closed: từ chối XML encoding lạ / DTD / NUL / không decode được UTF-8."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError(f"{part_name}: XML UTF-16 (có BOM) không được hỗ trợ")
    if b"\x00" in data:
        # UTF-16LE không BOM, nội dung ASCII: NUL là byte UTF-8 hợp lệ nên
        # decode() không lỗi và mọi regex đều bị vô hiệu —— từ chối outright.
        # XML 1.0 hợp lệ không chứa NUL, nên check này không đụng file thật.
        raise ValueError(f"{part_name}: XML chứa byte NUL (UTF-16?) — từ chối")
    decl = _XML_DECL.search(data[:512])
    if decl:
        enc = decl.group(1).decode("ascii", "replace").lower()
        if enc not in _ALLOWED_XML_ENCODINGS:
            raise ValueError(f"{part_name}: encoding XML '{enc}' không được hỗ trợ")
    if _DTD.search(data):
        raise ValueError(f"{part_name}: XML chứa DOCTYPE/ENTITY — từ chối")
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{part_name}: XML không giải mã được UTF-8 ({exc})") from exc
    if not decoded.lstrip().startswith("<"):
        raise ValueError(f"{part_name}: XML không bắt đầu bằng thẻ mở")


def sanitize_xml(data: bytes, removed_rids: frozenset[str] | set[str] = ()) -> tuple[bytes, list[str]]:
    """Cắt phần tử nguy hiểm khỏi XML. Trả về (xml, danh mục đã xóa)."""
    assert_safe_xml(data)
    text = data.decode("utf-8-sig")

    removed_kinds: list[str] = []
    danger_spans: set[tuple[int, int]] = set()

    # Shared formula: nếu master nguy hiểm thì xóa master VÀ mọi ô dùng chung
    # nó (si=). Làm trước vòng rules để rule <f> không còn thấy các ô này.
    dangerous_si = {m.group(1) for m in _SHARED_MASTER.finditer(text)
                    if _is_dangerous_command(_normalize_instruction(m.group(2)))}
    if dangerous_si:
        def drop_f(match: re.Match) -> str:
            ref = _SHARED_SI_REF.search(match.group(0))
            if ref and ref.group(1) in dangerous_si:
                removed_kinds.append("formula")
                return ""
            return match.group(0)

        def drop_shared_cell(match: re.Match) -> str:
            # Chỉ bỏ công thức, GIỮ ô và giá trị cache <v> (chữ hiển thị của
            # HYPERLINK nằm ở <v>). Xóa cả <c> làm mất dữ liệu thật của user.
            cell = _F_SELF.sub(drop_f, match.group(0))
            return _F_WITH_BODY.sub(drop_f, cell)

        text = _CELL.sub(drop_shared_cell, text)

    for pattern, repl, kind in _XML_RULES:
        if kind == "field_group":
            danger_spans = _dangerous_instr_spans(text)

        def substitute(match: re.Match) -> str:
            if kind == "field_group":
                if (match.start(), match.end()) not in danger_spans \
                        and not _is_dangerous_instruction(match.group(0)):
                    return match.group(0)
            elif kind in ("field", "formula"):
                if not _is_dangerous_instruction(match.group(0)):
                    return match.group(0)
            if kind == "formula" and _SHARED_FORMULA.search(match.group(0)):
                # Xóa master của shared formula mà để lại các ô theo sau (si=)
                # làm Excel báo "repair" — giữ nguyên công thức dùng chung.
                return match.group(0)
            removed_kinds.append(kind)
            return repl(match)

        text = pattern.sub(substitute, text)

    if removed_rids:
        def drop_attr(match: re.Match) -> str:
            if match.group(1) in removed_rids:
                removed_kinds.append("rid")
                return ""
            return match.group(0)

        text = _RID_ATTR.sub(drop_attr, text)

    if not removed_kinds:
        return data, []
    return text.encode("utf-8"), sorted(set(removed_kinds))


def find_deep_threats(names: list[str], body: dict[str, bytes]) -> list[str]:
    """Danh sách vi phạm còn lại sau dọn sâu — dùng để tự kiểm chứng."""
    threats: list[str] = []
    for name in names:
        if is_deep_dangerous_part(name):
            threats.append(f"còn part nguy hiểm: {name}")
            continue
        if name.lower().endswith(".rels"):
            low = body.get(name, b"").lower()
            if b'targetmode="external"' in low:
                threats.append(f"còn relationship ngoài: {name}")
    return threats
