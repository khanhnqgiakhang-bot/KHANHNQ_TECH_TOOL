"""Phần "Sức khoẻ máy" trong báo cáo bàn giao HTML."""
from __future__ import annotations

import html
import re

from khanh_tool.services import health_score

_LEVEL = {
    "ok":      ("#166534", "#dcfce7", "Đạt"),
    "warn":    ("#92400e", "#fef3c7", "Cảnh báo"),
    "bad":     ("#991b1b", "#fee2e2", "Lỗi"),
    "info":    ("#1e40af", "#dbeafe", "Thông tin"),
    "unknown": ("#374151", "#f3f4f6", "Chưa rõ"),
}
_TREND = {"better": ("#166534", "▲ Tốt hơn"), "worse": ("#991b1b", "▼ Kém hơn"),
          "same": ("#6b7280", "Không đổi")}


def _esc(v) -> str:
    return html.escape(str(v), quote=True)


def health_section(snap: dict, before: dict | None) -> str:
    s = snap["score"]
    value = s["value"]
    color = ("#374151" if value is None else "#166534" if value >= 90 else
             "#1e40af" if value >= 75 else "#92400e" if value >= 50 else "#991b1b")
    minus = "".join(f"<li><strong>−{m['points']}</strong> {_esc(m['title'])}: {_esc(m['reason'])}</li>"
                    for m in s["minus"])
    if not minus and value is not None:
        minus = "<li>Không có mục nào bị trừ điểm</li>"
    skipped = (f"<p class='dim'>Không tính vào điểm (chưa đọc được): {_esc(', '.join(s['skipped']))}</p>"
               if s["skipped"] else "")

    rows = []
    for c in snap["checks"]:
        fg, bg, label = _LEVEL[c["level"]]
        # Tên nút trong ngoặc vuông chỉ có nghĩa với kỹ thuật viên
        note = _esc(re.sub(r"\s*\[[^\]]*\]", "", c["note"]))
        note = f"<br><span style='color:#6b7280;font-size:11px'>{note}</span>" if note else ""
        rows.append(f"<tr><td><strong>{_esc(c['title'])}</strong></td>"
                    f"<td><span style='background:{bg};color:{fg};padding:2px 8px;"
                    f"border-radius:4px;font-size:11px'>{label}</span></td>"
                    f"<td>{_esc(c['value'])}{note}</td></tr>")

    changes = ""
    if before and before["taken"] <= snap["taken"]:
        body = []
        for r in health_score.compare(before, snap):
            fg, text = _TREND[r["trend"]]
            body.append(f"<tr><td><strong>{_esc(r['label'])}</strong></td><td>{_esc(r['before'])}</td>"
                        f"<td>{_esc(r['after'])}</td><td style='color:{fg};font-weight:600'>{text}</td></tr>")
        if body:
            changes = f"""
  <div class="section">
    <div class="section-title">🔁 So sánh trước và sau khi sửa</div>
    <table>
      <thead><tr><th>Mục</th><th>Trước ({_esc(before['taken'])})</th>
        <th>Sau ({_esc(snap['taken'])})</th><th>Thay đổi</th></tr></thead>
      <tbody>{''.join(body)}</tbody>
    </table>
  </div>"""

    coverage = f" {_esc(snap['coverage'])}" if snap.get("coverage") else ""
    return f"""<!-- Health -->
  <div class="section">
    <div class="section-title">💯 Sức khoẻ máy</div>
    <div style="display:flex;gap:28px;align-items:center;margin-bottom:14px">
      <div style="text-align:center;color:{color};min-width:120px">
        <div style="font-size:40px;font-weight:700;line-height:1">{'—' if value is None else value}<span
          style="font-size:15px">/100</span></div>
        <div style="font-weight:600;margin-top:4px">{_esc(s['grade'])}</div>
      </div>
      <div><ul style="margin-left:16px">{minus}</ul>{skipped}</div>
    </div>
    <table>
      <thead><tr><th style="width:190px">Kiểm tra</th><th style="width:90px">Kết quả</th>
        <th>Chi tiết</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    <p style="font-size:11px;color:#6b7280;margin-top:8px">
      Đo lúc {_esc(snap['taken'])}. Lịch sử lỗi tính trong {health_score.EVENT_DAYS} ngày gần nhất,
      nên lỗi cũ vẫn trừ điểm một thời gian sau khi đã sửa.{coverage}
    </p>
  </div>{changes}"""
