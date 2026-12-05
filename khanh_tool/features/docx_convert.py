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
    def _docx_build_section(self, parent) -> None:
        px = self._px
        g = self._section(parent, "🧼 Dọn macro Office (.docm → .docx)")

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
    def _docx_build_quarantine_section(self, parent) -> None:
        """Dọn TẠI CHỖ: copy bản gốc vào backup → thay file sạch → có nhật ký."""
        px = self._px
        g = self._section(parent, "🗄 Cách ly & dọn tại chỗ (có hoàn tác)")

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
            r5, text="Gồm cả file đã dọn xong (hoàn tác)",
            variable=self._docx_q_undo_done_var,
            bg=C["panel"], fg=C["text"], selectcolor=C["success"],
            activebackground=C["panel"], font=self._fn, cursor="hand2",
        ).pack(side=tk.LEFT, padx=px(2))
        self._btn(r5, "📂 Mở nhật ký", self._docx_q_open_journal_dir)

        tk.Label(
            g,
            text=("Bản gốc được COPY vào Backup trước, chỉ xóa sau khi đã có file sạch "
                  "tại chỗ (đổi tên .docm → .docx). Chạy thử để xem trước. "
                  "Khôi phục = chọn file .jsonl trong <Backup>\\.journal\\; file đang "
                  "có tại chỗ không bao giờ bị đè."),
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
                    self._off_log(f"✘ {src.name}: {e}", util=True)
                    log_event(f"docx_clean error: {src} - {e}", "WARNING")
                self._docx_progress(i, total)
            return {"found": total, "ok": ok, "error": err, "mode": "files"}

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
                messagebox.showwarning("Dọn macro",
                                       f"Xong nhưng có {err} file lỗi.\nXem log để biết chi tiết.")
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
                self._docx_prog_lbl.set("Lỗi")
                self._off_log(f"[LỖI] {err}", util=True)
                messagebox.showerror("Cách ly", f"Không chạy được:\n{err}{hint}")
                return
            s = res.value or {}
            journal = s.get("journal", "") or ""
            if journal:
                self._docx_last_journal = journal
            line = (f"Tổng: {s.get('found', 0)} | OK: {s.get('ok', 0)} | "
                    f"Lỗi: {s.get('error', 0)} | Bỏ qua: {s.get('unsupported', 0)}")
            self._docx_prog_lbl.set(
                ("Chạy thử xong — " if s.get("dry_run") else "Xong — ") + line)
            self._off_log(line, util=True)
            if journal:
                self._off_log(f"[NHẬT KÝ] {journal}", util=True)
            messagebox.showinfo(
                "Cách ly & dọn tại chỗ",
                ("CHẠY THỬ — chưa đụng file nào.\n\n" if s.get("dry_run") else "")
                + line
                + ("\n\nNhật ký:\n" + journal if journal else "")
                + "\n\nKhôi phục bằng nút '↩ Khôi phục từ nhật ký'.")
            if s.get("error"):
                messagebox.showwarning("Cách ly",
                                       f"Có {s['error']} file lỗi — xem log để biết chi tiết.")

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
                   + (f", {s.get('unresolved', 0)} lỗi" if s.get("unresolved") else ""))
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
