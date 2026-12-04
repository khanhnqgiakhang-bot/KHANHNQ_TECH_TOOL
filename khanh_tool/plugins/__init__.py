"""
khanh_tool.plugins
Auto-loader cho plugins.
Drop file .py vao thu muc nay -> tu dong load khi khoi dong.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from pathlib import Path
from typing import Type

from khanh_tool.core.base_feature import BaseFeature
from khanh_tool.core.logger import log_event

_PLUGINS_DIR = Path(__file__).parent
_loaded: dict[str, BaseFeature] = {}


def discover() -> list[type]:
    """
    Quet thu muc plugins/ va tra ve danh sach class ke thua BaseFeature.
    Bo qua __init__.py va file bat dau bang _.
    """
    found = []
    for fpath in sorted(_PLUGINS_DIR.glob("*.py")):
        if fpath.name.startswith("_"):
            continue
        module_name = f"khanh_tool.plugins.{fpath.stem}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, fpath)
            mod  = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = mod
            spec.loader.exec_module(mod)
            for attr_name in dir(mod):
                attr = getattr(mod, attr_name)
                if (isinstance(attr, type)
                        and issubclass(attr, BaseFeature)
                        and attr is not BaseFeature):
                    found.append(attr)
                    log_event(f"Plugin found: {attr.name} v{attr.version}", "INFO")
        except Exception as e:
            log_event(f"Plugin load error [{fpath.name}]: {e}", "WARNING")
    return found


def load_all() -> dict[str, BaseFeature]:
    """
    Load va khoi tao tat ca plugin.
    Tra ve dict {name: instance}.
    """
    global _loaded
    _loaded = {}
    for cls in discover():
        try:
            instance = cls()
            instance.setup()
            _loaded[cls.name] = instance
            log_event(f"Plugin loaded: {cls.name}", "INFO")
        except Exception as e:
            log_event(f"Plugin init error [{cls.name}]: {e}", "WARNING")
    return _loaded


def get(name: str) -> BaseFeature | None:
    return _loaded.get(name)


def get_by_category(category: str) -> list[BaseFeature]:
    return [p for p in _loaded.values() if p.category == category]


def all_plugins() -> list[BaseFeature]:
    return list(_loaded.values())
