"""
Các nút chẩn đoán sức khoẻ máy: lịch sử lỗi, độ chai pin, bảo mật,
chụp trạng thái trước khi sửa. Mọi thao tác chỉ đọc hệ thống.
"""
from __future__ import annotations

from tkinter import messagebox

from khanh_tool.services import (
    battery_health, event_history, health_score, security_status,
)


class HealthMixin:
    """Mixin — methods được inject vào TechTool."""

    def _health_run(self, log_w, title: str, fn) -> None:
        """Chạy fn() -> list dòng log trên worker thread."""
        def task():
            self.log(log_w, "═" * 52)
            self.log(log_w, title)
            for line in fn():
                self.log(log_w, f"  {line}")
            self.log(log_w, "═" * 52)

        def done(res):
            if not res.success:
                self.log(log_w, f"  ❌ Lỗi: {res.error}")

        self.tq.submit("general", task, on_done=done,
                       on_busy=lambda: self.log(log_w, "⏳ Đang có việc khác chạy — đợi xong rồi bấm lại."))

    def _health_history(self, days: int) -> None:
        self._health_run(self.log_bsod, f"🕘 Lịch sử lỗi {days} ngày gần nhất …",
                         lambda: event_history.report_lines(event_history.collect(days)))

    def _health_battery_wear(self) -> None:
        self._health_run(self.log_net, "🔋 Độ chai pin …",
                         lambda: health_score.check_lines(battery_health.checks(battery_health.collect())))

    def _health_security(self) -> None:
        self._sys_nb.select(self._sys_sec_text.master.master)
        self._clear_log(self._sys_sec_text)
        self._health_run(self._sys_sec_text, "🛡 Trạng thái bảo mật (chỉ xem) …",
                         lambda: health_score.check_lines(security_status.checks(security_status.collect())))

    def _health_take_before(self) -> None:
        old = health_score.load_before()
        if old and not messagebox.askyesno(
                "Chụp trước khi sửa",
                f"Đã có bản chụp lúc {old['taken']}.\n\n"
                "Nếu đã bắt đầu sửa máy thì chọn No để giữ bản cũ.\nChụp lại và thay bản này?"):
            return

        def run():
            snap = health_score.collect()
            health_score.save_before(snap)
            return health_score.report_lines(snap) + [
                f"✅ Đã lưu trạng thái trước khi sửa ({snap['taken']}). "
                "Khởi động lại máy vẫn còn, dùng được trong 7 ngày."]

        self._health_run(self.log_handover, "📸 Chụp trạng thái trước khi sửa …", run)
