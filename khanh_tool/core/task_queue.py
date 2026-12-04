"""
khanh_tool.core.task_queue
TaskQueue - quan ly concurrency an toan:
- Moi "slot" (tab/chuc nang) co 1 lock rieng
- Khong the spam click tao nhieu thread
- Ho tro cancel task dang chay
- Callback on_done chay tren main thread (tkinter-safe)
"""
from __future__ import annotations

import threading
import queue
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Callable, Any
from dataclasses import dataclass, field

from khanh_tool.core.logger import log_event


@dataclass
class TaskResult:
    success: bool
    value: Any = None
    error: str = ""


class SlotLock:
    """
    Mot 'slot' = mot nhom chuc nang (vd: backup, repair, network...).
    Bao dam chi co 1 task chay tai 1 thoi diem cho moi slot.
    Neu task dang chay -> tu choi tat ca request moi.
    """

    def __init__(self, name: str) -> None:
        self.name    = name
        self._lock   = threading.Lock()
        self._active = False
        self._cancel_flag = threading.Event()

    @property
    def is_busy(self) -> bool:
        return self._active

    def request_cancel(self) -> None:
        """Gui tin hieu cancel den task dang chay."""
        self._cancel_flag.set()
        log_event(f"Cancel requested: slot={self.name}", "INFO")

    def is_cancelled(self) -> bool:
        return self._cancel_flag.is_set()

    def acquire(self) -> bool:
        """
        Thu chiem slot. Tra ve True neu thanh cong, False neu dang ban.
        """
        with self._lock:
            if self._active:
                return False
            self._active = True
            self._cancel_flag.clear()
            return True

    def release(self) -> None:
        with self._lock:
            self._active = False


class TaskQueue:
    """
    Quan ly tat ca background task cua tool.

    Dung:
        tq = TaskQueue(root)                 # truyen tk.Tk root de after() callback
        tq.submit("backup", fn, args,
                  on_done=lambda r: ...)     # chay fn(*args) trong thread
        tq.cancel("backup")                  # gui cancel
        tq.is_busy("backup")                 # True/False

    on_done(result: TaskResult) duoc goi tren main thread (an toan voi Tkinter).
    """

    MAX_WORKERS = 6

    def __init__(self, root: Any) -> None:  # root: tk.Tk
        self._root    = root
        self._slots:  dict[str, SlotLock] = {}
        self._pool    = ThreadPoolExecutor(max_workers=self.MAX_WORKERS,
                                           thread_name_prefix="KhanhTask")
        self._futures: dict[str, Future] = {}

    # ── Slot management ───────────────────────────────────────────
    def _get_slot(self, name: str) -> SlotLock:
        if name not in self._slots:
            self._slots[name] = SlotLock(name)
        return self._slots[name]

    def is_busy(self, slot: str) -> bool:
        return self._get_slot(slot).is_busy

    def cancel(self, slot: str) -> None:
        self._get_slot(slot).request_cancel()

    def is_cancelled(self, slot: str) -> bool:
        return self._get_slot(slot).is_cancelled()

    # ── Submit task ───────────────────────────────────────────────
    def submit(
        self,
        slot: str,
        fn: Callable[..., Any],
        *args: Any,
        on_done: Callable[[TaskResult], None] | None = None,
        on_busy: Callable[[], None] | None = None,
        **kwargs: Any,
    ) -> bool:
        """
        Chay fn(*args, **kwargs) trong thread pool.

        slot   : ten nhom (vi du: "backup", "repair")
        on_done: callback(TaskResult) chay tren main thread sau khi xong
        on_busy: goi neu slot dang ban (tuy chon)

        Tra ve True neu da submit, False neu slot dang ban.
        """
        sl = self._get_slot(slot)
        if not sl.acquire():
            log_event(f"TaskQueue: slot '{slot}' busy - reject", "WARNING")
            if on_busy:
                on_busy()
            return False

        def _worker():
            try:
                value = fn(*args, **kwargs)
                result = TaskResult(success=True, value=value)
            except Exception as e:
                log_event(f"TaskQueue worker error [{slot}]: {e}", "ERROR")
                result = TaskResult(success=False, error=str(e))
            finally:
                sl.release()
            if on_done and self._root:
                try:
                    self._root.after(0, lambda r=result: on_done(r))
                except Exception:
                    pass

        fut = self._pool.submit(_worker)
        self._futures[slot] = fut
        return True

    # ── Shutdown ──────────────────────────────────────────────────
    def shutdown(self, wait: bool = False) -> None:
        """Goi khi dong app."""
        self._pool.shutdown(wait=wait, cancel_futures=True)
