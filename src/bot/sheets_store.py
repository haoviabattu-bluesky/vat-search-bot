"""SheetsStore — đọc/ghi VAT trực tiếp trên Google Sheet (thay cho file Excel).

Layout cột (mặc định):
    G = LTD NAME      (nguồn tìm kiếm)
    I = LTD ADDRESS   (để tách zipcode)
    J = VAT           (bot ghi kết quả vào đây)

Layout riêng theo tab — khai TAB_LAYOUTS trong .env (xem .env.example).

Dòng "pending" = có tên công ty ở cột LTD và ô VAT còn trống.

AN TOÀN DỮ LIỆU — module này CHỈ dùng values().get (đọc) và values().update
ghi ĐÚNG 1 ô VAT của 1 dòng. Không có deleteDimension / deleteRange / clear ở
bất kỳ đâu, nên không thể xoá dòng hay cột nào.
"""
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Iterator, Optional

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from . import settings  # noqa: F401  — nạp .env trước khi đọc os.getenv
from .excel_store import Row


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

def parse_layouts(spec: str) -> dict:
    """"Tab A:E,G,K,4; Tab B:A,B,C,2" -> {"Tab A": ("E", "G", "K", 4), ...}"""
    out = {}
    for part in filter(None, (p.strip() for p in (spec or "").split(";"))):
        tab, _, cols = part.rpartition(":")
        ltd, addr, vat, first = (c.strip() for c in cols.split(","))
        out[tab.strip()] = (ltd.upper(), addr.upper(), vat.upper(), int(first))
    return out


# Cột mặc định — layout (col_ltd, col_addr, col_vat, first_data_row)
DEFAULT_LAYOUT = ("G", "I", "J", 2)   # dòng 1 là header
# Layout riêng theo tab: (cột tên công ty, cột địa chỉ, cột VAT, dòng data đầu)
TAB_LAYOUTS = parse_layouts(os.getenv("TAB_LAYOUTS", ""))
MAX_SCAN_ROWS = 5000        # trần quét, đủ rộng cho mọi tab hiện có


def _col_index(col: str) -> int:
    """'A' -> 1, 'K' -> 11 — dùng tính offset giữa các cột."""
    n = 0
    for ch in (col or "").upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def _user_root() -> Path:
    """Cạnh exe khi frozen, project root khi chạy source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def resolve_key_path(explicit: Optional[str] = None) -> Path:
    """Tìm file service-account JSON theo thứ tự ưu tiên.

    1. Tham số truyền vào / biến môi trường GSHEET_KEY_PATH (.env)
    2. google-sheets-key.json cạnh exe (hoặc project root khi dev)
    """
    cands = []
    if explicit:
        cands.append(Path(explicit))
    env = os.getenv("GSHEET_KEY_PATH", "").strip()
    if env:
        cands.append(Path(env))
    cands.append(_user_root() / "google-sheets-key.json")
    for p in cands:
        if p.exists():
            return p
    raise FileNotFoundError(
        "Không tìm thấy service-account key của Google Sheets. Đặt file "
        "google-sheets-key.json cạnh exe, hoặc khai GSHEET_KEY_PATH trong .env."
    )


def parse_spreadsheet_id(value: str) -> str:
    """Nhận cả ID trần lẫn URL đầy đủ của Google Sheet."""
    v = (value or "").strip()
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_\-]+)", v)
    if m:
        return m.group(1)
    return v.strip().strip("/")


def _service(key_path: Optional[str] = None):
    creds = Credentials.from_service_account_file(
        str(resolve_key_path(key_path)), scopes=SCOPES
    )
    try:
        return build("sheets", "v4", credentials=creds, cache_discovery=False)
    except Exception:
        # Bản đóng gói thiếu discovery document tĩnh -> tải qua mạng
        return build("sheets", "v4", credentials=creds,
                     cache_discovery=False, static_discovery=False)


def _quote(tab: str) -> str:
    """A1 notation: tên tab có dấu cách / ký tự lạ phải bọc nháy đơn."""
    if re.fullmatch(r"[A-Za-z0-9_]+", tab or ""):
        return tab
    safe = (tab or "").replace("'", "''")
    return "'" + safe + "'"


def _retry(fn, tries: int = 4):
    """Google API thỉnh thoảng trả 429/500/503 — thử lại có backoff."""
    last = None
    for i in range(1, tries + 1):
        try:
            return fn()
        except HttpError as e:
            code = getattr(getattr(e, "resp", None), "status", 0)
            last = e
            if code not in (429, 500, 502, 503, 504) or i == tries:
                raise
            time.sleep(min(2 ** i, 16) + random.uniform(0, 1))
        except Exception as e:
            last = e
            if i == tries:
                raise
            time.sleep(2 * i)
    raise last  # pragma: no cover


def list_tabs(spreadsheet_id: str, key_path: Optional[str] = None) -> list:
    svc = _service(key_path)
    meta = _retry(lambda: svc.spreadsheets().get(
        spreadsheetId=parse_spreadsheet_id(spreadsheet_id),
        fields="sheets.properties.title",
    ).execute())
    return [s["properties"]["title"] for s in meta.get("sheets", [])]


class SheetsStore:
    """Cùng interface với ExcelStore: get_row / iter_pending / write_vat / save."""

    def __init__(self, spreadsheet_id: str, sheet_name: str,
                 key_path: Optional[str] = None):
        self.spreadsheet_id = parse_spreadsheet_id(spreadsheet_id)
        self.sheet_name = (sheet_name or "").strip()
        if not self.spreadsheet_id:
            raise ValueError("Thiếu Spreadsheet ID")
        if not self.sheet_name:
            raise ValueError("Thiếu tên tab (sheet)")
        # Layout cột theo tab (fallback = mặc định G/I/J, data từ dòng 2)
        (self.col_ltd, self.col_addr, self.col_vat,
         self.first_data_row) = TAB_LAYOUTS.get(self.sheet_name, DEFAULT_LAYOUT)
        self._ltd_off = 0
        self._addr_off = _col_index(self.col_addr) - _col_index(self.col_ltd)
        self._vat_off = _col_index(self.col_vat) - _col_index(self.col_ltd)
        self.svc = _service(key_path)
        self._grid = None
        self._verify_tab()

    # ---------- meta ----------
    @property
    def label(self) -> str:
        return self.sheet_name

    def _verify_tab(self) -> None:
        tabs = list_tabs(self.spreadsheet_id)
        if self.sheet_name not in tabs:
            raise ValueError(
                "Tab '{}' không có trong file. Các tab hiện có: {}".format(
                    self.sheet_name, ", ".join(tabs))
            )

    # ---------- đọc ----------
    def _fetch(self, force: bool = False) -> list:
        if self._grid is not None and not force:
            return self._grid
        rng = "{}!{}1:{}{}".format(
            _quote(self.sheet_name), self.col_ltd, self.col_vat, MAX_SCAN_ROWS)
        res = _retry(lambda: self.svc.spreadsheets().values().get(
            spreadsheetId=self.spreadsheet_id, range=rng,
        ).execute())
        self._grid = res.get("values", [])
        return self._grid

    @staticmethod
    def _cell(row: list, offset: int) -> str:
        """offset tính từ cột LTD (self.col_ltd): col_ltd=0, col_ltd+1=1, ..."""
        return str(row[offset]).strip() if len(row) > offset else ""

    def _read(self, idx: int) -> Row:
        grid = self._fetch()
        raw = grid[idx - 1] if 0 < idx <= len(grid) else []
        return Row(
            idx=idx,
            ltd=self._cell(raw, self._ltd_off),
            address=self._cell(raw, self._addr_off),
            vat=self._cell(raw, self._vat_off) or None,
        )

    def get_row(self, idx: int) -> Row:
        return self._read(idx)

    def iter_pending(self, start: Optional[int] = None,
                     end: Optional[int] = None) -> Iterator[Row]:
        if start is None:
            start = self.first_data_row
        grid = self._fetch(force=True)
        last = len(grid) if end is None else min(end, len(grid))
        for idx in range(max(start, self.first_data_row), last + 1):
            row = self._read(idx)
            if not row.ltd:
                continue
            if row.vat:
                continue
            yield row

    def total_rows(self) -> int:
        return len(self._fetch())

    # ---------- ghi ----------
    def _locate(self, idx: int, ltd: str) -> int:
        """Dòng HIỆN TẠI của công ty `ltd` (có người chèn/xoá dòng giữa lúc chạy)."""
        self._fetch(force=True)
        if self._read(idx).ltd == ltd:
            return idx
        hits = [i for i in range(self.first_data_row, len(self._grid) + 1)
                if self._read(i).ltd == ltd]
        if len(hits) != 1:
            raise RuntimeError(
                f"dòng {idx} không còn là {ltd!r}, tìm thấy {len(hits)} dòng trùng tên → không ghi")
        return hits[0]

    def write_vat(self, idx: int, vat: str, ltd: Optional[str] = None) -> int:
        """Ghi ĐÚNG 1 ô VAT (cột self.col_vat), không đụng ô nào khác.

        Có `ltd` → kiểm lại tên công ty ngay trước khi ghi, sheet bị lệch dòng thì
        ghi vào dòng mới của công ty đó; ô đã có giá trị thì không ghi đè.
        Trả về số dòng thật đã ghi.
        """
        if ltd is not None:
            idx = self._locate(idx, ltd)
            if self._read(idx).vat:
                return idx
        rng = "{}!{}{}".format(_quote(self.sheet_name), self.col_vat, idx)
        _retry(lambda: self.svc.spreadsheets().values().update(
            spreadsheetId=self.spreadsheet_id,
            range=rng,
            valueInputOption="USER_ENTERED",
            body={"values": [[vat]]},
        ).execute())
        # đồng bộ cache trong RAM
        if self._grid is not None and 0 < idx <= len(self._grid):
            r = self._grid[idx - 1]
            need = max(4, self._vat_off + 1)
            while len(r) < need:
                r.append("")
            r[self._vat_off] = vat
        return idx

    def save(self) -> None:
        """No-op: write_vat đã ghi thẳng lên Sheet (checkpoint từng dòng)."""
        return None
