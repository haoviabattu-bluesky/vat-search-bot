from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from openpyxl import load_workbook
from openpyxl.workbook import Workbook


COL_LTD = 1   # A
COL_ADDR = 3  # C
COL_VAT = 4   # D


@dataclass
class Row:
    idx: int
    ltd: str
    address: str
    vat: Optional[str]


class ExcelStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.wb: Workbook = load_workbook(self.path)
        self.ws = self.wb.active
        if self.ws.cell(row=1, column=COL_VAT).value in (None, ""):
            self.ws.cell(row=1, column=COL_VAT).value = "VAT"

    @property
    def label(self) -> str:
        """Nhãn hiển thị trong log (đồng bộ với SheetsStore.label)."""
        return self.path.name

    def _read(self, idx: int) -> Row:
        return Row(
            idx=idx,
            ltd=str(self.ws.cell(row=idx, column=COL_LTD).value or "").strip(),
            address=str(self.ws.cell(row=idx, column=COL_ADDR).value or "").strip(),
            vat=(self.ws.cell(row=idx, column=COL_VAT).value or None),
        )

    def get_row(self, idx: int) -> Row:
        return self._read(idx)

    def iter_pending(self, start: int = 2, end: Optional[int] = None) -> Iterator[Row]:
        last = self.ws.max_row if end is None else min(end, self.ws.max_row)
        for r in range(max(start, 2), last + 1):
            row = self._read(r)
            if not row.ltd:
                continue
            if row.vat:
                continue
            yield row

    def write_vat(self, idx: int, vat: str, ltd: Optional[str] = None) -> None:
        self.ws.cell(row=idx, column=COL_VAT).value = vat

    def save(self) -> None:
        self.wb.save(self.path)

    def total_rows(self) -> int:
        return self.ws.max_row
