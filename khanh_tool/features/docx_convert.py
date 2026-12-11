"""
khanh_tool.features.docx_convert
UI + worker: dọn macro Office (.docm -> .docx, .xlsm -> .xlsx).

Engine: khanh_tool.features.docx (vendored từ tool "Conver docx").
Nguyên tắc: chỉ đọc file như ZIP/OOXML, KHÔNG mở bằng Word/Excel/COM
=> macro không thể tự chạy trong lúc dọn.
"""
from __future__ import annotations

import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from khanh_tool.core.constants import C
from khanh_tool.core.logger import log_event


class DocxConvertMixin:
    """Được OfficeMixin gọi trong _build_office_tab; toàn bộ method ở đây."""

    # ── UI ───────────────────────────────────────────────────────
    def _docx_build_section(self, parent, box=None) -> None:
        px = self._px
        g = box if box is not None else self._section(parent, "🧼 Dọn macro Office (.docm → .docx)")

        r1 = self._row(g, pady=(px(4), px(2)))
        self._label(r1, "Nguồn:")
        self._entry(r1, self._docx_src_var, width=26)
        self._btn(r1, "📄 File", self._docx_pick_files)
        self._btn(r1, "📁 Thư mục", self._docx_pick_dir)

        r2 = self._row(g, pady=px(2))
        self._label(r2, "Đích:")
        self._entry(r2, self._docx_out_var, width=26)
        self._btn(r2, "📁", self._docx_pick_out)
        self._btn(r2, "✖", lambda: self._docx_out_var.set(""))

        r3 = self._row(g, pady=px(2))
        for text, var in [
            ("Dọn sâu (OLE/DDE/link/metadata)", self._docx_deep_var),
            ("Ghi đè file đích", self._docx_force_var),
        ]:
            tk.Checkbutton(r3, text=text, variable=var,
                           bg=C["panel"], fg=C["text"], selectcolor=C["success"],
                           activebackground=C["panel"], font=self._fn,
                           cursor="hand2").pack(side=tk.LEFT, padx=px(2))

        r4 = self._row(g, pady=px(3))
        self._btn(r4, "▶ Dọn ngay", self._docx_run, accent=True)
        self._btn(r4, "⏹ Hủy", self._docx_cancel_run)
        self._btn(r4, "📂 Mở kết quả", self._docx_open_out)

        r5 = self._row(g, pady=(px(1), px(2)))
        self._docx_prog = ttk.Progressbar(
            r5, variable=self._docx_prog_var, maximum=100, length=px(170))
        self._docx_prog.pack(side=tk.LEFT, padx=(0, px(6)))
        tk.Label(r5, textvariable=self._docx_prog_lbl, bg=C["panel"],
                 fg=C["text_dim"], font=self._fd).pack(side=tk.LEFT)

        tk.Label(
            g,
            text=("Để trống Đích = ghi bản sạch cạnh file gốc (*_sach). "
                  "Chỉ đọc file như ZIP nên macro không chạy. "
                  "Dọn sâu sẽ xóa cả link/nhúng/metadata — xem lại file đích trước khi dùng."),
            bg=C["panel"], fg=C["text_dim"], font=self._fd,
            justify=tk.LEFT, wraplength=px(400),
        ).pack(anchor=tk.W, padx=px(8), pady=(0, px(4)))

    # ── UI: cách ly + hoàn tác ──────────────────────────────────
    def _docx_build_quarantine_section(self, parent, box=None) -> None:
        """Dọn TẠI CHỖ: copy bản gốc vào backup → thay file sạch → có nhật ký."""
        px = self._px
        g = box if box is not None else self._section(parent, "🗄 Cách ly & dọn tại chỗ (có hoàn tác)")

        r1 = self._row(g, pady=(px(4), px(2)))
        self._label(r1, "Nguồn:")
        self._entry(r1, self._docx_q_src_var, width=26)
        self._btn(r1, "📁", lambda: self._docx_pick_dir_to(self._docx_q_src_var,
                                                          "Chọn ổ/thư mục cần quét"))

        r2 = self._row(g, pady=px(2))
        self._label(r2, "Backup:")
        self._entry(r2, self._docx_q_bak_var, width=26)
        self._btn(r2, "📁", lambda: self._docx_pick_dir_to(self._docx_q_bak_var,
                                                          "Chọn thư mục backup"))
        self._btn(r2, "📂", self._docx_q_open_backup)

        r3 = self._row(g, pady=px(2))
        for text, var in [
            ("Chạy thử (không đụng file)", self._docx_q_dry_var),
            ("Dọn sâu", self._docx_q_deep_var),
            ("Ghi đè đích đã có", self._docx_q_force_var),
        ]:
            tk.Checkbutton(r3, text=text, variable=var,
                           bg=C["panel"], fg=C["text"], selectcolor=C["success"],
                           activebackground=C["panel"], font=self._fn,
                           cursor="hand2").pack(side=tk.LEFT, padx=px(2))

        r4 = self._row(g, pady=px(3))
        self._btn(r4, "▶ Cách ly & dọn", self._docx_q_run, accent=True)
        self._btn(r4, "↩ Khôi phục từ nhật ký", self._docx_q_restore)

        r5 = self._row(g, pady=(px(1), px(2)))
        tk.Checkbutton(
            r5, text="Sao lưu cả file đã sạch",
            variable=self._docx_q_backup_clean_var,
            bg=C["panel"], fg=C["text"], selectcolor=C["success"],
            activebackground=C["panel"], font=self._fn, cursor="hand2",
        ).pack(side=tk.LEFT, padx=px(2))
        tk.Checkbutton(
            r5, text="Gồm cả file đã dọn xong (hoàn tác)",
            variable=self._docx_q_undo_done_var,
            bg=C["panel"], fg=C["text"], selectcolor=C["success"],
            activebackground=C["panel"], font=self._fn, cursor="hand2",
        ).pack(side=tk.LEFT, padx=px(2))
        self._btn(r5, "📂 Mở nhật ký", self._docx_q_open_journal_dir)

        # ── Defender: AV hay báo virus chính file .docm gốc ──────
        r6 = self._row(g, pady=(px(1), px(2)))
        self._btn(r6, "🛡 Kiểm tra Defender", self._docx_defender_report)
        self._btn(r6, "➕ Loại trừ Backup", self._docx_defender_exclude_add)
        self._btn(r6, "➖ Bỏ loại trừ", self._docx_defender_exclude_remove)

        tk.Label(
            g,
            text=("Bản gốc được COPY vào Backup trước, chỉ xóa sau khi đã có file sạch "
                  "tại chỗ (đổi tên .docm → .docx). Chạy thử để xem trước. "
                  "Khôi phục = chọn file .jsonl trong <Backup>\\.journal\\; file đang "
                  "có tại chỗ không bao giờ bị đè.\n"
                  "Nếu AV báo virus: đó thường là file .docm gốc (file nhiễm) bị AV bắt "
                  "khi tool sao chép — bản .docx sạch không còn VBA. AV xóa bản sao thì "
                  "tool vẫn dọn xong file gốc và cảnh báo (không lưu được backup). Xem "
                  "file nào bị bắt bằng nút 🛡 Kiểm tra Defender."),
            bg=C["panel"], fg=C["text_dim"], font=self._fd,
            justify=tk.LEFT, wraplength=px(400),
        ).pack(anchor=tk.W, padx=px(8), pady=(0, px(4)))

    def _docx_pick_dir_to(self, var, title: str) -> None:
        p = filedialog.askdirectory(title=title)
        if p:
            var.set(p)

    # ── Chọn đường dẫn ──────────────────────────────────────────
    def _docx_pick_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Chọn file Office cần dọn",
            filetypes=[("Office có/không macro", "*.docm *.docx *.xlsm *.xlsx"),
                       ("Tất cả", "*.*")],
        )
        if not paths:
            return
        self._docx_files = [str(p) for p in paths]
        self._docx_src_var.set(
            self._docx_files[0] if len(self._docx_files) == 1
            else f"({len(self._docx_files)} file đã chọn)")

    def _docx_pick_dir(self) -> None:
        p = filedialog.askdirectory(title="Chọn thư mục cần dọn")
        if p:
            self._docx_files = []
            self._docx_src_var.set(p)

    def _docx_pick_out(self) -> None:
        p = filedialog.askdirectory(title="Chọn thư mục đích")
        if p:
            self._docx_out_var.set(p)

    def _docx_open_out(self) -> None:
        src = self._docx_src_var.get().strip()
        out = self._docx_out_var.get().strip()
        target = out or (str(Path(src).parent) if src else "")
        if not target or not Path(target).is_dir():
            messagebox.showwarning("Mở thư mục", "Chưa có thư mục kết quả hợp lệ.")
            return
        try:
            os.startfile(target)  # noqa: S606 - mo Explorer, duong dan do nguoi dung chon
        except Exception as e:
            messagebox.showerror("Mở thư mục", str(e))

    # ── Chạy ────────────────────────────────────────────────────
    def _docx_dst(self, src: Path, out: str) -> Path:
        """Đích cho chế độ chọn file tay."""
        if out:
            from khanh_tool.features.docx import engine as E
            return E.default_destination(src, out)
        ext = src.suffix.lower()
        if ext == ".docm":
            return src.with_suffix(".docx")
        if ext == ".xlsm":
            return src.with_suffix(".xlsx")
        return src.with_name(f"{src.stem}_sach{ext}")

    def _docx_reset_ui(self, text: str) -> None:
        self._docx_prog_var.set(0)
        self._docx_prog_lbl.set(text)

    @staticmethod
    def _docx_av_hint(err: object, src: Path | None = None) -> str:
        """Gợi ý khi lỗi có dấu hiệu do phần mềm diệt virus (file .docm bị bắt)."""
        text = str(err).lower()
        keywords = (
            "access is denied", "being used by another process",
            "the process cannot access", "permission denied", "0x80070005",
            "virus", "threat", "quarantin", "operation did not complete",
            "không tìm thấy file", "khong tim thay file",
        )
        deleted = src is not None and not Path(src).exists()
        if not (deleted or any(k in text for k in keywords)):
            return ""
        return ("Có thể phần mềm diệt virus đang khóa/xóa file .docm gốc khi tool sao chép — "
                "file nhiễm bị AV bắt là bình thường. Mở lịch sử bảo vệ của AV để khôi phục "
                "file, hoặc bấm '🛡 Kiểm tra Defender' để xem file nào bị bắt.")

    def _docx_run(self) -> None:
        from khanh_tool.features.docx import engine as E

        if self.tq.is_busy("docx_job"):
            messagebox.showwarning("Đang chạy", "Đang dọn file, vui lòng chờ...")
            return

        src_text = self._docx_src_var.get().strip()
        out = self._docx_out_var.get().strip()
        deep = bool(self._docx_deep_var.get())
        force = bool(self._docx_force_var.get())

        files = [Path(p) for p in (self._docx_files or []) if Path(p).is_file()]
        root: Path | None = None
        if src_text and not files:
            p = Path(src_text)
            if p.is_dir():
                root = p
            elif p.is_file():
                files = [p]

        if not files and root is None:
            messagebox.showwarning("Thiếu nguồn",
                                   "Chọn file hoặc thư mục cần dọn trước.")
            return

        if deep and not messagebox.askyesno(
            "Dọn sâu",
            "Dọn sâu sẽ XÓA THẬT: OLE/ActiveX, DDE, link ngoài, siêu liên kết, "
            "metadata, chữ ký số...\n\nFile gốc vẫn giữ nguyên, chỉ file đầu ra "
            "bị lược bỏ các phần này.\n\nTiếp tục?",
        ):
            return

        if root is not None and not messagebox.askyesno(
            "Dọn cả thư mục",
            f"Quét toàn bộ:\n{root}\n\n"
            + ("Ghi file sạch vào: " + out if out else "Ghi bản *_sach cạnh file gốc.")
            + "\n\nTiếp tục?",
        ):
            return

        self._docx_cancel = threading.Event()
        self._docx_reset_ui("Đang quét...")
        self._off_log("── DỌN MACRO OFFICE ──", util=True)

        total = len(files)

        def _worker():
            if root is not None:
                return E.bulk_convert(
                    [root],
                    output_root=out or None,
                    in_place=not out,
                    force=force,
                    deep=deep,
                    on_log=lambda m: self._off_log(m, util=True),
                    on_progress=self._docx_progress,
                    on_status=self._docx_status,
                    cancel=self._docx_cancel.is_set,
                )
            ok = err = 0
            av_hits = 0
            for i, src in enumerate(files, 1):
                if self._docx_cancel.is_set():
                    self._off_log("[HỦY] Dừng theo yêu cầu.", util=True)
                    break
                dst = self._docx_dst(src, out)
                self._docx_status("convert", f"{src.name} ({i}/{total})")
                try:
                    E.convert_one(src, dst, force=force, deep=deep)
                    ok += 1
                    self._off_log(f"✔ {src.name} → {dst.name}", util=True)
                except Exception as e:
                    err += 1
                    hint = self._docx_av_hint(e, src)
                    if hint:
                        av_hits += 1
                    self._off_log(
                        f"✘ {src.name}: {e}" + (f"\n   ↳ {hint}" if hint else ""), util=True)
                    log_event(f"docx_clean error: {src} - {e}", "WARNING")
                self._docx_progress(i, total)
            return {"found": total, "ok": ok, "error": err, "mode": "files",
                    "av": av_hits}

        def _done(res):
            self._docx_prog_var.set(100 if res.success else 0)
            if not res.success:
                self._docx_prog_lbl.set("Lỗi")
                messagebox.showerror("Dọn macro", f"Không dọn được:\n{res.error}")
                return
            s = res.value or {}
            found = s.get("found", 0)
            ok = s.get("ok", 0)
            err = s.get("error", 0)
            extra = []
            if s.get("unsupported"):
                extra.append(f"bỏ qua {s['unsupported']}")
            if s.get("already_clean"):
                extra.append(f"đã sạch {s['already_clean']}")
            tail = ("  (" + ", ".join(extra) + ")") if extra else ""
            self._docx_prog_lbl.set(f"Xong: {ok}/{found} file")
            self._off_log(f"Tổng: {found} file | OK: {ok} | Lỗi: {err}{tail}", util=True)
            if err:
                extra_av = ""
                if s.get("av"):
                    extra_av = ("\n\nCó file bị AV khóa/xóa khi đang dọn — mở lịch sử bảo vệ "
                                "của phần mềm diệt virus, hoặc dùng nút 🛡 Kiểm tra Defender.")
                messagebox.showwarning("Dọn macro",
                                       f"Xong nhưng có {err} file lỗi.\n"
                                       f"Xem log để biết chi tiết.{extra_av}")
            else:
                messagebox.showinfo("Dọn macro",
                                    f"Hoàn tất {ok}/{found} file.\n"
                                    + (f"Đầu ra: {out}" if out else
                                       "Bản sạch nằm cạnh file gốc (cùng tên, đuôi "
                                       ".docx/.xlsx; file .docx/.xlsx đã sạch thành *_sach)."))

        self.tq.submit("docx_job", _worker, on_done=_done)

    def _docx_cancel_run(self) -> None:
        ev = getattr(self, "_docx_cancel", None)
        if ev is not None:
            ev.set()
            self._off_log("[HỦY] Đã gửi yêu cầu dừng — chờ file hiện tại xong.", util=True)

    # ── Microsoft Defender (AV hay báo virus khi dọn file có macro) ──
    _DEFENDER_REPORT_PS = (
        "$ErrorActionPreference='SilentlyContinue'\n"
        # PS 5.1 ghi stdout theo codepage OEM -> tiếng Việt bị hỏng khi Python đọc.
        "try { [Console]::OutputEncoding = "
        "New-Object System.Text.UTF8Encoding $false } catch { }\n"
        "if (-not (Get-Command Get-MpComputerStatus -ErrorAction SilentlyContinue)) {\n"
        "  Write-Output 'NO_DEFENDER'; exit 0 }\n"
        "$st = Get-MpComputerStatus\n"
        "$names = @{}\n"
        "Get-MpThreat | ForEach-Object { if ($_.ThreatID) { "
        "$names[[string]$_.ThreatID] = \"$($_.ThreatName)\" } }\n"
        "$det = @(Get-MpThreatDetection | Sort-Object InitialDetectionTime "
        "-Descending | Select-Object -First 5 | ForEach-Object {\n"
        "  $res = @($_.Resources)\n"
        "  [pscustomobject]@{ time = \"$($_.InitialDetectionTime)\"; "
        "threat = \"$($_.ThreatID)\"; "
        "name = \"$($names[[string]$_.ThreatID])\"; "
        "files = (($res | Select-Object -First 5) -join '; '); "
        "more = [Math]::Max(0, $res.Count - 5) } })\n"
        "$pref = Get-MpPreference\n"
        "[pscustomobject]@{ antivirus = [bool]$st.AntivirusEnabled; "
        "realtime = [bool]$st.RealTimeProtectionEnabled; "
        "exclusions = @($pref.ExclusionPath | Where-Object { $_ }); "
        "detections = $det } "
        "| ConvertTo-Json -Depth 4 -Compress\n"
    )

    @staticmethod
    def _ps_q(value: str) -> str:
        """Bọc chuỗi thành literal PowerShell (an toàn với dấu nháy)."""
        return "'" + str(value).replace("'", "''") + "'"

    @staticmethod
    def _docx_short_path(text: str, limit: int = 88) -> str:
        """Rút gọn đường dẫn cho hộp thoại: giữ tên file, cắt bớt thư mục giữa."""
        p = text.replace("containerfile:", "").replace("file:", "").strip().lstrip("_")
        if len(p) <= limit:
            return p
        head, _, tail = p.rpartition("\\")
        return f"{head[:max(0, limit - len(tail) - 4)]}…\\{tail}"

    def _docx_defender_report(self) -> None:
        from khanh_tool.core.command_runner import runner

        if self.tq.is_busy("docx_job") or self.tq.is_busy("docx_defender"):
            messagebox.showwarning("Đang chạy", "Đang có tác vụ, vui lòng chờ...")
            return

        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        self._off_log("── KIỂM TRA MICROSOFT DEFENDER ──", util=True)

        def _worker():
            return runner.ps(self._DEFENDER_REPORT_PS, timeout=45)

        def _done(res):
            if not res.success:
                self._off_log(f"[LỖI] {res.error}", util=True)
                messagebox.showerror("Defender", f"Không chạy được PowerShell:\n{res.error}")
                return
            out = (res.value.stdout or "").strip()
            if not out or out.startswith("NO_DEFENDER"):
                msg = ("Không thấy Microsoft Defender (có thể máy dùng AV khác).\n\n"
                       "Xem lịch sử cách ly trong phần mềm diệt virus đang dùng; "
                       "file bị bắt thường chính là .docm gốc.")
                self._off_log(msg.replace("\n", " "), util=True)
                messagebox.showinfo("Defender", msg)
                return
            try:
                import json
                data = json.loads(out)
            except Exception:
                self._off_log(out, util=True)
                messagebox.showinfo("Defender", out[:2000])
                return

            lines = [
                "Real-time Protection: " + ("BẬT" if data.get("realtime") else "TẮT"),
                f"Backup: {bak}",
            ]
            exclusions = [str(x) for x in (data.get("exclusions") or []) if str(x).strip()
                          and str(x).lower() != "none"]
            if exclusions:
                lines.append("Thư mục đang được loại trừ:")
                lines += [f"  • {x}" for x in exclusions[:10]]
            else:
                lines.append("Chưa có thư mục nào được loại trừ.")
            hits = data.get("detections") or []
            if hits:
                lines.append("")
                lines.append(f"Lần phát hiện gần đây ({len(hits)}):")
                for h in hits:
                    name = str(h.get("name") or "").strip()
                    threat = str(h.get("threat") or "?")
                    label = f"{name} ({threat})" if name else f"threat {threat}"
                    files = str(h.get("files") or "").strip()
                    lines.append(f"  • {h.get('time', '?')} — {label}")
                    for f in [p.strip() for p in files.split(";") if p.strip()]:
                        lines.append(f"      {self._docx_short_path(f, 88)}")
                    more = int(h.get("more") or 0)
                    if more:
                        lines.append(f"      … và {more} file khác")
            else:
                lines.append("")
                lines.append("Không có bản ghi phát hiện nào trong Defender.")

            text = "\n".join(lines)
            for line in lines:
                self._off_log(line, util=True)
            messagebox.showinfo("Microsoft Defender", text[:2500])

        self.tq.submit("docx_defender", _worker, on_done=_done)

    def _docx_defender_exclude_add(self) -> None:
        from khanh_tool.core.command_runner import runner

        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        if not Path(bak).is_dir():
            messagebox.showwarning(
                "Loại trừ Backup",
                f"Thư mục Backup chưa tồn tại:\n{bak}\n\nChạy cách ly ít nhất một lần trước.")
            return
        if not messagebox.askyesno(
            "Loại trừ Defender",
            f"Thêm thư mục Backup vào danh sách loại trừ của Microsoft Defender?\n\n{bak}\n\n"
            "Chỉ nên làm khi AV liên tục cách ly bản gốc trong Backup khiến bạn không "
            "hoàn tác được.\n\n"
            "Lưu ý: thư mục này CHỨA FILE NHIỄM MACRO (đó là bản gốc để khôi phục). "
            "Chỉ loại trừ đúng thư mục Backup — tuyệt đối không loại trừ cả ổ đĩa.",
            icon="warning",
        ):
            return

        script = (f"Add-MpPreference -ExclusionPath {self._ps_q(bak)} "
                  "-ErrorAction Stop; if ($?) { 'OK' }")
        r = runner.ps(script, timeout=90)
        if not r.ok:
            messagebox.showerror("Loại trừ Defender",
                                 f"Không thêm được loại trừ:\n{(r.stderr or r.stdout).strip()}")
            return
        self._off_log(f"[DEFENDER] Đã loại trừ thư mục: {bak}", util=True)
        log_event(f"defender exclusion added: {bak}", "INFO")
        messagebox.showinfo("Loại trừ Defender",
                            f"Đã loại trừ:\n{bak}\n\n"
                            "AV sẽ không cách ly bản gốc trong Backup nữa, "
                            "nút hoàn tác hoạt động ổn định.")

    def _docx_defender_exclude_remove(self) -> None:
        from khanh_tool.core.command_runner import runner

        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        if not messagebox.askyesno(
            "Bỏ loại trừ",
            f"Bỏ loại trừ Defender cho thư mục:\n{bak}\n\n"
            "Sau đó AV có thể cách ly bản gốc trong Backup (không hoàn tác được).\n"
            "Tiếp tục?",
        ):
            return
        script = (f"Remove-MpPreference -ExclusionPath {self._ps_q(bak)} "
                  "-ErrorAction Stop; if ($?) { 'OK' }")
        r = runner.ps(script, timeout=90)
        if not r.ok:
            messagebox.showerror("Bỏ loại trừ",
                                 f"Không bỏ được loại trừ:\n{(r.stderr or r.stdout).strip()}")
            return
        self._off_log(f"[DEFENDER] Đã bỏ loại trừ: {bak}", util=True)
        log_event(f"defender exclusion removed: {bak}", "INFO")
        messagebox.showinfo("Bỏ loại trừ", f"Đã bỏ loại trừ:\n{bak}")

    # ── Cách ly tại chỗ + khôi phục ─────────────────────────────
    def _docx_q_default_backup(self) -> str:
        return str(Path(os.environ.get("USERPROFILE", "C:\\")) / "KhanhToolQuarantine")

    def _docx_q_open_backup(self) -> None:
        p = self._docx_q_bak_var.get().strip()
        if p and Path(p).is_dir():
            try:
                os.startfile(p)  # noqa: S606 - mo Explorer
            except Exception as e:
                messagebox.showerror("Backup", str(e))
        else:
            messagebox.showwarning("Backup", "Thư mục backup chưa tồn tại.")

    def _docx_q_run(self) -> None:
        from khanh_tool.features.docx import engine as E

        if self.tq.is_busy("docx_job"):
            messagebox.showwarning("Đang chạy", "Đang có tác vụ dọn file, vui lòng chờ...")
            return

        src = self._docx_q_src_var.get().strip()
        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        dry = bool(self._docx_q_dry_var.get())
        deep = bool(self._docx_q_deep_var.get())
        force = bool(self._docx_q_force_var.get())
        backup_clean = bool(self._docx_q_backup_clean_var.get())

        if not src:
            messagebox.showwarning("Thiếu nguồn", "Chọn ổ đĩa hoặc thư mục cần quét.")
            return
        if not Path(src).is_dir():
            messagebox.showwarning("Sai đường dẫn", f"Không phải thư mục:\n{src}")
            return

        self._docx_q_bak_var.set(bak)
        try:
            Path(bak).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Backup", f"Không tạo được thư mục backup:\n{e}")
            return
        try:
            if Path(bak).resolve() == Path(src).resolve():
                messagebox.showwarning("Sai đường dẫn",
                                       "Thư mục backup không được trùng thư mục nguồn.")
                return
        except OSError:
            pass

        if not dry:
            msg = (f"Quét: {src}\nBackup: {bak}\n\n"
                   "Tool sẽ COPY bản gốc vào Backup, tạo file sạch rồi THAY THẾ file gốc "
                   "tại đúng vị trí cũ (.docm → .docx).\n"
                   "Hoàn tác được bằng nút '↩ Khôi phục từ nhật ký'.\n")
            if deep:
                msg += ("\n⚠ DỌN SÂU: xóa thật OLE/ActiveX, DDE, link, hyperlink, "
                        "metadata, chữ ký số khỏi file đầu ra.\n")
            if force:
                msg += ("\n⚠ GHI ĐÈ: nếu đích đã tồn tại nhưng KHÔNG nằm trong lần quét này, "
                        "tool vẫn thay và giữ bản cũ trong Backup (*.replaced).\n")
            msg += "\nTiếp tục?"
            if not messagebox.askyesno("Cách ly & dọn tại chỗ", msg, icon="warning"):
                return

        self._docx_cancel = threading.Event()
        self._docx_reset_ui("Đang quét...")
        self._off_log(
            f"── CÁCH LY{' (CHẠY THỬ)' if dry else ''}: {src} → {bak} ──", util=True)

        def _worker():
            return E.quarantine_convert(
                [src],
                backup_root=bak,
                dry_run=dry,
                deep=deep,
                force=force,
                backup_clean=backup_clean,
                on_log=lambda m: self._off_log(m, util=True),
                on_progress=self._docx_progress,
                on_status=self._docx_status,
                cancel=self._docx_cancel.is_set,
            )

        def _done(res):
            self._docx_prog_var.set(100 if res.success else 0)
            if not res.success:
                err = str(res.error)
                hint = ""
                if "--force" in err:
                    hint = ("\n\nBật ô 'Ghi đè đích đã có' rồi chạy lại, hoặc bỏ qua "
                            "file đang có đích trùng.")
                av = self._docx_av_hint(err)
                if av:
                    hint += f"\n\n{av}"
                self._docx_prog_lbl.set("Lỗi")
                self._off_log(f"[LỖI] {err}" + (f"\n   ↳ {av}" if av else ""), util=True)
                messagebox.showerror("Cách ly", f"Không chạy được:\n{err}{hint}")
                return
            s = res.value or {}
            journal = s.get("journal", "") or ""
            if journal:
                self._docx_last_journal = journal
            line = (f"Tổng: {s.get('found', 0)} | OK: {s.get('ok', 0)} | "
                    f"Lỗi: {s.get('error', 0)} | Bỏ qua: {s.get('unsupported', 0)}")
            if s.get("already_clean"):
                line += f" | Đã sạch: {s['already_clean']}"
            if s.get("dry_run"):
                planned = sum(1 for r in s.get("results", [])
                              if r.get("status") == "dry-run")
                line += f" | Sẽ dọn: {planned}"
            self._docx_prog_lbl.set(
                ("Chạy thử xong — " if s.get("dry_run") else "Xong — ") + line)
            self._off_log(line, util=True)
            if journal:
                self._off_log(f"[NHẬT KÝ] {journal}", util=True)

            notes = []
            if s.get("backup_failed"):
                notes.append(
                    f"{s['backup_failed']} file đã dọn xong nhưng KHÔNG lưu được bản sao "
                    "lưu — thường do phần mềm diệt virus xóa file .docm ngay khi vừa "
                    "copy. Bản .docx sạch ở đúng chỗ cũ; bản gốc .docm của các file "
                    "này không còn trong Backup nên không hoàn tác được.")
            if s.get("warnings"):
                notes.append(
                    f"{s['warnings']} file đã dọn nhưng không xóa được bản gốc .docm "
                    "(file đang bị khóa) — bản gốc vẫn nằm cạnh file sạch.")
            if notes:
                self._off_log("[CẢNH BÁO] " + " ".join(notes), util=True)
            messagebox.showinfo(
                "Cách ly & dọn tại chỗ",
                ("CHẠY THỬ — chưa đụng file nào.\n\n" if s.get("dry_run") else "")
                + line
                + "".join("\n\n⚠ " + n for n in notes)
                + ("\n\nNhật ký:\n" + journal if journal else "")
                + "\n\nKhôi phục bằng nút '↩ Khôi phục từ nhật ký'.")
            if s.get("error"):
                messagebox.showwarning(
                    "Cách ly",
                    f"Có {s['error']} file lỗi — xem log để biết chi tiết.\n\n"
                    "Nếu lỗi kiểu 'Access is denied' / 'file đang được dùng' thì thường do "
                    "phần mềm diệt virus khóa file .docm — bấm 🛡 Kiểm tra Defender để xem.")
            elif s.get("backup_failed"):
                messagebox.showwarning(
                    "Cách ly",
                    f"{s['backup_failed']} file không lưu được bản sao lưu.\n\n"
                    "Đây thường là Defender phát hiện macro trong file .docm vừa copy "
                    "và xóa bản sao đó — file gốc vẫn đã được dọn thành .docx sạch.\n\n"
                    "Bấm 🛡 Kiểm tra Defender để xem tên mối đe dọa cụ thể.")

        self.tq.submit("docx_job", _worker, on_done=_done)

    def _docx_q_open_journal_dir(self) -> None:
        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        p = Path(bak) / ".journal"
        if p.is_dir():
            try:
                os.startfile(str(p))  # noqa: S606 - mo Explorer
            except Exception as e:
                messagebox.showerror("Nhật ký", str(e))
        else:
            messagebox.showinfo("Nhật ký",
                                f"Chưa có nhật ký nào trong:\n{p}")

    def _docx_q_restore(self) -> None:
        from khanh_tool.features.docx import engine as E

        if self.tq.is_busy("docx_job"):
            messagebox.showwarning("Đang chạy", "Đang có tác vụ, vui lòng chờ...")
            return

        undo_done = bool(self._docx_q_undo_done_var.get())
        bak = self._docx_q_bak_var.get().strip() or self._docx_q_default_backup()
        jdir = Path(bak) / ".journal"
        initial = jdir if jdir.is_dir() else Path(bak)
        path = filedialog.askopenfilename(
            title="Chọn nhật ký cách ly (.jsonl)",
            initialdir=str(initial) if Path(initial).is_dir() else None,
            filetypes=[("Nhật ký", "*.jsonl"), ("Tất cả", "*.*")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "Khôi phục",
            f"Khôi phục bản gốc từ backup theo nhật ký:\n{path}\n\n"
            + ("Gồm cả file đã dọn xong (hoàn tác toàn bộ).\n" if undo_done else
               "Chỉ khôi phục file bị gián đoạn (chưa dọn xong).\n")
            + "File đã có sẵn tại chỗ sẽ KHÔNG bị đè.\nTiếp tục?",
        ):
            return

        self._docx_reset_ui("Đang khôi phục...")
        self._off_log(f"── KHÔI PHỤC: {path} ──", util=True)

        def _worker():
            return E.restore_from_journal(path,
                                          on_log=lambda m: self._off_log(m, util=True),
                                          include_completed=undo_done)

        def _done(res):
            if not res.success:
                self._docx_prog_lbl.set("Lỗi khôi phục")
                messagebox.showerror("Khôi phục", f"Không khôi phục được:\n{res.error}")
                return
            s = res.value or {}
            restored = s.get("restored", 0)
            moves = s.get("moves", 0)
            txt = (f"Đã khôi phục {restored}/{moves} file"
                   + (f", {s.get('unresolved', 0)} lỗi" if s.get("unresolved") else "")
                   + (f", {s['no_backup']} file không có bản sao lưu"
                      if s.get("no_backup") else ""))
            self._docx_prog_lbl.set(txt)
            self._off_log(txt, util=True)
            if restored == 0 and moves:
                tip = ("Không có file nào cần khôi phục ở chế độ hiện tại.\n\n"
                       "Nếu muốn lấy lại cả bản gốc của những file đã dọn xong, "
                       "bật ô 'Gồm cả file đã dọn xong (hoàn tác)' rồi chạy lại.\n"
                       "Bản gốc luôn nằm sẵn trong thư mục Backup.")
                self._off_log(tip.replace("\n", " "), util=True)
                messagebox.showinfo("Khôi phục", txt + "\n\n" + tip)
                return
            messagebox.showinfo("Khôi phục", txt)

        self.tq.submit("docx_job", _worker, on_done=_done)

    # ── Callback thread-safe từ worker ──────────────────────────
    def _docx_progress(self, done: int, total: int) -> None:
        pct = int(done * 100 / total) if total else 0
        def _ui():
            try:
                self._docx_prog_var.set(max(0, min(100, pct)))
                if total:
                    self._docx_prog_lbl.set(f"{done}/{total} file")
            except Exception:
                pass
        try:
            self.root.after(0, _ui)
        except Exception:
            pass

    def _docx_status(self, stage: str, done: int = 0, total: int = 0,
                     note: str = "") -> None:
        """Engine gọi on_status(stage, done, total, note) — xem _make_stage_reporter."""
        text = note or stage
        if total:
            text = f"{done}/{total} — {text}" if text else f"{done}/{total}"

        def _ui():
            try:
                self._docx_prog_lbl.set(text)
            except Exception:
                pass
        try:
            self.root.after(0, _ui)
        except Exception:
            pass
