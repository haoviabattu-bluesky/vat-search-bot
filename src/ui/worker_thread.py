"""QThread bridge giữa PySide6 GUI và bot.worker.BotWorker.

source (dict) quyết định nguồn dữ liệu:
    {"kind": "sheet", "spreadsheet_id": "...", "tabs": ["Tab1", "Tab2"]}
    {"kind": "excel", "path": ".../vatsearch.xlsx"}
"""
import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal

from bot.worker import BotWorker
from bot.zones import ZoneRunner
from bot.excel_store import ExcelStore, Row
from bot.chrome_driver import kill_bot_chrome


class _QtLogHandler(logging.Handler):
    def __init__(self, signal):
        super().__init__()
        self.signal = signal

    def emit(self, record):
        try:
            self.signal.emit(record.levelname, self.format(record))
        except Exception:
            pass


def build_stores(source: dict) -> list:
    """Dựng danh sách store từ mô tả nguồn (dùng chung cho GUI + preflight)."""
    kind = (source or {}).get("kind", "excel")
    if kind == "sheet":
        from bot.sheets_store import SheetsStore
        sid = source.get("spreadsheet_id", "")
        tabs = [t for t in source.get("tabs", []) if t]
        if not tabs:
            raise RuntimeError("Chưa nhập tên tab nào (vd: Tab1,Tab2)")
        return [SheetsStore(sid, t) for t in tabs]
    path = Path(source.get("path", ""))
    if not path.exists():
        raise RuntimeError(f"File không tồn tại: {path}")
    return [ExcelStore(path)]


class WorkerThread(QThread):
    started_run = Signal(int)         # total pending rows
    row_done = Signal(str, str)       # "Tab1 row 77", value
    log = Signal(str, str)            # level, formatted message
    finished_run = Signal(dict)       # {"total": N, "ok": N, "err": N}
    failed = Signal(str)              # exception message

    def __init__(self, source: dict, max_rows: Optional[int] = None,
                 domain: str = "", country: str = "gb",
                 row_range: Optional[tuple] = None, split: int = 0):
        super().__init__()
        self.source = source or {}
        self.max_rows = max_rows
        self.row_range = row_range
        self.split = split   # >0: đa luồng, mỗi vùng `split` dòng (chỉ Google Sheet)
        self.domain = domain
        self.country = country
        self._bot: Optional[BotWorker] = None
        self._force_killed = False

    def run(self):
        handler = _QtLogHandler(self.log)
        handler.setFormatter(logging.Formatter("%(asctime)s %(zone)s%(message)s", "%H:%M:%S"))
        logger = logging.getLogger("vatbot")
        logger.addHandler(handler)
        try:
            if self.split and self.source.get("kind") == "sheet" and not self.max_rows:
                self._bot = ZoneRunner(lambda: build_stores(self.source), self.split,
                                       domain=self.domain, country=self.country,
                                       row_range=self.row_range, on_progress=self._on_row)
                self.started_run.emit(len(self._bot.collect_pending()))
                result = self._bot.run()
            else:
                self._bot = BotWorker(build_stores(self.source), domain=self.domain,
                                      on_progress=self._on_row, country=self.country,
                                      row_range=self.row_range)
                self.started_run.emit(len(self._bot.collect_pending(self.max_rows)))
                result = self._bot.run(max_rows=self.max_rows)
            if self._force_killed:
                self.failed.emit("Đã dừng bởi user")
            else:
                self.finished_run.emit(result)
        except Exception as e:
            if self._force_killed:
                self.failed.emit("Đã dừng bởi user")
            else:
                self.failed.emit(f"{e.__class__.__name__}: {e}")
        finally:
            logger.removeHandler(handler)

    def _on_row(self, label: str, row: Row, value: str) -> None:
        self.row_done.emit(f"{label} row {row.idx}", value)

    def request_stop(self) -> int:
        """Stop instant: kill bot Chrome NGAY, worker.run() sẽ raise và thread kết thúc."""
        self._force_killed = True
        if self._bot:
            self._bot.stop()
        return kill_bot_chrome()
