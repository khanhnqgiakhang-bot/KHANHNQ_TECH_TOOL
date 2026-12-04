"""
khanh_tool.features.docx
Engine don macro Office (docm -> docx, xlsm -> xlsx).

Nguon: tool "Conver docx" (docm_to_docx.py + deep_clean.py).
Chi chay tren OOXML nhu file ZIP - KHONG bao gio mo bang Word/Excel/COM,
nen macro khong the tu chay trong luc don.

- engine.convert_one(src, dst, deep=...)  : don 1 file
- engine.bulk_convert([root], ...)        : quet thu muc va don hang loat
- engine.scan_office_files([root])        : liet ke file truoc khi don
"""
from __future__ import annotations

from khanh_tool.features.docx import deep_clean  # noqa: F401
from khanh_tool.features.docx import engine
from khanh_tool.features.docx.engine import (
    SUPPORTED_INPUT_EXTS,
    ConversionError,
    bulk_convert,
    convert_one,
    default_destination,
    quarantine_convert,
    restore_from_journal,
    scan_office_files,
    sniff_output_ext,
)

__all__ = [
    "SUPPORTED_INPUT_EXTS",
    "ConversionError",
    "bulk_convert",
    "convert_one",
    "default_destination",
    "quarantine_convert",
    "restore_from_journal",
    "scan_office_files",
    "sniff_output_ext",
    "deep_clean",
    "engine",
]
