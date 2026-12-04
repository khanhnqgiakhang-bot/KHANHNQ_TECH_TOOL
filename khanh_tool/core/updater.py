from __future__ import annotations

import json
import re
import urllib.request
import webbrowser
from dataclasses import dataclass

from khanh_tool.core.constants import APP_VERSION, GITHUB_RELEASES_API, GITHUB_RELEASES_URL, GITHUB_REPO


@dataclass
class UpdateInfo:
    has_update: bool
    current: str
    latest: str
    url: str
    notes: str = ""
    asset_url: str = ""


def _norm(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", v or "")]
    return tuple(nums or [0])


def check_for_update(timeout: int = 8) -> UpdateInfo:
    current = APP_VERSION
    if "YOUR_GITHUB_USER" in (GITHUB_REPO or ""):
        return UpdateInfo(False, current, current, GITHUB_RELEASES_URL, "Chưa cấu hình GITHUB_REPO.")
    req = urllib.request.Request(
        GITHUB_RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "KHANHNQ-Tech-Tool-Updater"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    latest = tag or current
    html_url = str(data.get("html_url") or GITHUB_RELEASES_URL)
    notes = str(data.get("body") or "")
    asset_url = ""
    for a in data.get("assets") or []:
        name = str(a.get("name") or "").lower()
        if name.endswith(".zip") or name.endswith(".exe"):
            asset_url = str(a.get("browser_download_url") or "")
            break
    has_update = _norm(latest) > _norm(current)
    return UpdateInfo(has_update, current, latest, html_url, notes, asset_url)


def open_release_page(url: str | None = None) -> None:
    webbrowser.open(url or GITHUB_RELEASES_URL)
