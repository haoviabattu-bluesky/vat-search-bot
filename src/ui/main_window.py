"""PySide6 MainWindow — theme dark navy + sidebar."""
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QProgressBar, QPushButton, QRadioButton, QSpinBox,
    QTextEdit, QVBoxLayout, QWidget,
)

from bot import settings
from .worker_thread import WorkerThread


def _user_root() -> Path:
    """Folder cho user data (Excel, log) — cạnh exe khi frozen, project root khi dev."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def _resource(rel: str) -> Path:
    """Resource bundled (icon, ...) — _MEIPASS khi frozen, project root khi dev."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parents[2] / rel


USER_ROOT = _user_root()
DEFAULT_XLSX = str(USER_ROOT / "vatsearch.xlsx")
DEFAULT_SHEET_ID = settings.SHEET_ID
DEFAULT_TABS = settings.SHEET_TABS
ICON_PATH = _resource("icon.ico")        # cho window/taskbar
LOGO_IMG = _resource("icon.jpg")          # cho hiển thị (sắc nét hơn)
CONFIG_PATH = USER_ROOT / "config.json"


def _load_config() -> dict:
    try:
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


def _validate_domain(domain: str) -> str:
    d = domain.strip().lstrip("@").strip()
    if not d:
        return "Domain không được trống"
    if "@" in d or " " in d:
        return "Domain không được chứa '@' hoặc khoảng trắng"
    if "." not in d:
        return "Domain phải có ít nhất 1 dấu chấm (vd example.com)"
    return ""

LEVEL_COLOR = {
    "INFO": "#4dc4ff",
    "WARNING": "#ffb74d",
    "ERROR": "#ff6b6b",
    "SUCCESS": "#4ade80",
}


QSS = """
* { font-family: "Segoe UI"; color: #e6f0ff; }

QMainWindow, QWidget#central {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #0a1628, stop:1 #0d1f3a);
}

/* ===== Sidebar ===== */
QWidget#sidebar {
    background: #07111f;
    border-right: 1px solid #1a2942;
}
QLabel#brand_title { font-size: 18px; font-weight: 700; color: #e6f0ff; }
QLabel#brand_sub   { font-size: 11px; color: #6b7d99; }
QLabel#brand_app   { font-size: 14px; font-weight: 700; color: #ffffff; }
QPushButton#nav_item {
    background: transparent; color: #b8c5d6;
    text-align: left; padding: 10px 16px;
    border: none; border-radius: 8px;
    font-size: 13px; font-weight: 500;
}
QPushButton#nav_item:hover { background: #112340; color: #e6f0ff; }
QPushButton#nav_active {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #6b3aff, stop:1 #4f46e5);
    color: white; text-align: left;
    padding: 10px 16px; border: none; border-radius: 8px;
    font-size: 13px; font-weight: 700;
}
QFrame#status_panel {
    background: #0c1a2e; border: 1px solid #1a2942; border-radius: 10px;
}
QLabel#status_label { font-size: 11px; color: #6b7d99; }
QLabel#status_value { font-size: 13px; font-weight: 600; color: #4ade80; }
QLabel#time_value   { font-size: 13px; font-weight: 600; color: #e6f0ff; }

/* ===== Cards ===== */
QFrame#card {
    background: #0e1f3c;
    border: 1px solid #1f3a64;
    border-radius: 12px;
}
QLabel#card_title { font-size: 16px; font-weight: 700; color: #e6f0ff; }
QLabel#card_desc  { font-size: 12px; color: #6b7d99; }
QLabel#section_title { font-size: 14px; font-weight: 600; color: #e6f0ff; }

/* ===== Inputs ===== */
QLineEdit, QSpinBox {
    background: #0a1628; color: #e6f0ff;
    border: 1px solid #1f3a64; border-radius: 8px;
    padding: 0 14px; min-height: 38px; font-size: 12px;
}
QLineEdit:focus, QSpinBox:focus { border: 1px solid #4f46e5; }

/* ===== Buttons ===== */
QPushButton#btn_primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #6b3aff, stop:1 #4f46e5);
    color: white; border: none; border-radius: 10px;
    padding: 0 28px; min-height: 42px;
    font-size: 13px; font-weight: 700;
}
QPushButton#btn_primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #7d4dff, stop:1 #6157ee);
}
QPushButton#btn_primary:disabled { background: #2a3a5e; color: #6b7d99; }

QPushButton#btn_browse {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #6b3aff, stop:1 #4f46e5);
    color: white; border: none; border-radius: 8px;
    padding: 0 22px; min-height: 38px; font-size: 12px; font-weight: 600;
}
QPushButton#btn_browse:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #7d4dff, stop:1 #6157ee);
}

QPushButton#btn_stop {
    background: #1a2942; color: #b8c5d6; border: 1px solid #2a3a5e;
    border-radius: 10px; padding: 0 28px; min-height: 42px;
    font-size: 13px; font-weight: 700;
}
QPushButton#btn_stop:hover:enabled { background: #ff6b6b; color: white; border-color: #ff6b6b; }
QPushButton#btn_stop:disabled { color: #4b5876; }

QPushButton#btn_clear {
    background: transparent; color: #b8c5d6; border: 1px solid #2a3a5e;
    border-radius: 8px; padding: 0 14px; min-height: 32px; font-size: 11px;
}
QPushButton#btn_clear:hover { color: #ff6b6b; border-color: #ff6b6b; }

/* ===== Country selector (pill radios) ===== */
QRadioButton#country_pill {
    background: #0a1628; color: #b8c5d6;
    border: 1px solid #1f3a64; border-radius: 10px;
    padding: 10px 30px; min-height: 22px;
    font-size: 15px; font-weight: 700;
    spacing: 0;
}
QRadioButton#country_pill::indicator {
    width: 0px; height: 0px; margin: 0px; border: none;
    image: none; background: transparent;
}
QRadioButton#country_pill:hover { border: 1px solid #4f46e5; color: #e6f0ff; }
QRadioButton#country_pill:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #6b3aff, stop:1 #4f46e5);
    color: white; border: 1px solid #6b3aff;
}
QRadioButton#country_pill:disabled { color: #4b5876; }

/* ===== Progress ===== */
QProgressBar {
    background: #0a1628; border: 1px solid #1f3a64; border-radius: 10px;
    text-align: center; min-height: 26px; color: #ffffff;
    font-weight: 700; font-size: 12px;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #22c55e, stop:1 #4ade80);
    border-radius: 8px;
}

/* ===== Stats chips ===== */
QLabel#chip_ok {
    background: rgba(74, 222, 128, 0.12); color: #4ade80;
    border: 1px solid rgba(74, 222, 128, 0.4);
    padding: 4px 14px; border-radius: 12px;
    font-size: 12px; font-weight: 700;
}
QLabel#chip_err {
    background: rgba(255, 107, 107, 0.12); color: #ff6b6b;
    border: 1px solid rgba(255, 107, 107, 0.4);
    padding: 4px 14px; border-radius: 12px;
    font-size: 12px; font-weight: 700;
}
QLabel#chip_total {
    background: rgba(180, 200, 230, 0.08); color: #b8c5d6;
    border: 1px solid #2a3a5e;
    padding: 4px 14px; border-radius: 12px;
    font-size: 12px; font-weight: 700;
}

/* ===== Logs ===== */
QFrame#card_logs { background: #060d1a; border: 1px solid #1f3a64; border-radius: 12px; }
QTextEdit#logview {
    background: #060d1a; color: #cdd9eb; border: none;
    selection-background-color: #4f46e5;
}

/* ===== Bottom bar ===== */
QFrame#bottombar {
    background: #07111f; border-top: 1px solid #1a2942;
}
QLabel#bottom_text { color: #b8c5d6; font-size: 12px; }
QLabel#bottom_left { color: #4ade80; font-size: 12px; font-weight: 600; }
"""


def _h_line() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("background:#1a2942;max-height:1px;")
    return line


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VAT Search Bot")
        self.resize(1280, 780)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        self.thread: WorkerThread | None = None
        self._stats = {"ok": 0, "err": 0, "total": 0, "done": 0}
        self._start_ts: datetime | None = None

        central = QWidget(objectName="central")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setSpacing(0)
        outer.setContentsMargins(0, 0, 0, 0)

        # Body: sidebar + content
        body = QHBoxLayout()
        body.setSpacing(0)
        body.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(body, 1)

        body.addWidget(self._build_sidebar())
        body.addLayout(self._build_content(), 1)

        # Bottom bar
        outer.addWidget(self._build_bottom_bar())

        # Clock
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick)
        self._clock.start(1000)
        self._tick()

        self.setStyleSheet(QSS)

    # ---------- Sidebar ----------
    def _build_sidebar(self) -> QWidget:
        bar = QWidget(objectName="sidebar")
        bar.setFixedWidth(240)
        v = QVBoxLayout(bar)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(12)

        # Brand top — dùng icon.jpg cho sắc nét
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_src = LOGO_IMG if LOGO_IMG.exists() else ICON_PATH
        if brand_src.exists():
            brand_icon = QLabel()
            pix = QPixmap(str(brand_src)).scaled(
                32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            brand_icon.setPixmap(pix)
            brand_row.addWidget(brand_icon)
        brand_row.addWidget(QLabel("VAT SEARCH BOT", objectName="brand_title"), 1)
        v.addLayout(brand_row)

        # Big logo center — dùng icon.jpg để giữ chi tiết
        logo_box = QVBoxLayout()
        logo_box.setSpacing(6)
        logo_box.setAlignment(Qt.AlignCenter)
        if brand_src.exists():
            logo = QLabel()
            logo.setPixmap(QPixmap(str(brand_src)).scaled(
                160, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            logo.setAlignment(Qt.AlignCenter)
            logo_box.addWidget(logo)
        app_lbl = QLabel("VAT SEARCH BOT", objectName="brand_app")
        app_lbl.setAlignment(Qt.AlignCenter)
        logo_box.addWidget(app_lbl)
        sub_lbl = QLabel("Excel VAT Lookup Tool", objectName="brand_sub")
        sub_lbl.setAlignment(Qt.AlignCenter)
        logo_box.addWidget(sub_lbl)
        v.addLayout(logo_box)
        v.addSpacing(8)

        # Nav items (chỉ SEARCH active, các nav khác visual)
        for label, active in [
            ("🔍  SEARCH", True),
            ("📁  FILE", False),
            ("📊  LOGS", False),
            ("⚙  SETTINGS", False),
            ("ⓘ  ABOUT", False),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("nav_active" if active else "nav_item")
            btn.setEnabled(active)
            btn.setCursor(Qt.ArrowCursor)
            v.addWidget(btn)

        v.addStretch(1)

        # Status panel bottom
        panel = QFrame(objectName="status_panel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(14, 12, 14, 12)
        pv.setSpacing(6)
        st_row = QHBoxLayout()
        st_row.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet("color:#4ade80; font-size:16px;")
        st_row.addWidget(dot)
        st_col = QVBoxLayout()
        st_col.setSpacing(0)
        st_col.addWidget(QLabel("Status", objectName="status_label"))
        self.lbl_status = QLabel("Ready", objectName="status_value")
        st_col.addWidget(self.lbl_status)
        st_row.addLayout(st_col, 1)
        pv.addLayout(st_row)

        tm_row = QHBoxLayout()
        tm_row.setSpacing(8)
        tm_icon = QLabel("⏱")
        tm_icon.setStyleSheet("color:#4dc4ff; font-size:16px;")
        tm_row.addWidget(tm_icon)
        tm_col = QVBoxLayout()
        tm_col.setSpacing(0)
        tm_col.addWidget(QLabel("Thời gian", objectName="status_label"))
        self.lbl_time = QLabel("--", objectName="time_value")
        tm_col.addWidget(self.lbl_time)
        tm_row.addLayout(tm_col, 1)
        pv.addLayout(tm_row)
        v.addWidget(panel)

        return bar

    # ---------- Content ----------
    def _build_content(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Load config
        cfg = _load_config()

        # Card 1: Nguồn dữ liệu (Google Sheet | Excel)
        card1 = QFrame(objectName="card")
        c1v = QVBoxLayout(card1)
        c1v.setContentsMargins(20, 18, 20, 18)
        c1v.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        ic = QLabel("📊")
        ic.setStyleSheet("font-size:28px;")
        head.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(QLabel("Nguồn dữ liệu", objectName="card_title"))
        col.addWidget(QLabel("Đọc cột G (LTD NAME) + I (LTD ADDRESS), ghi VAT vào cột J",
                             objectName="card_desc"))
        head.addLayout(col, 1)
        c1v.addLayout(head)

        # Radio chọn nguồn
        src_row = QHBoxLayout()
        src_row.setSpacing(10)
        src_row.addWidget(QLabel("Nguồn:", objectName="card_desc"))
        self.source_group = QButtonGroup(self)
        self.rb_sheet = QRadioButton("Google Sheet", objectName="country_pill")
        self.rb_excel = QRadioButton("Excel", objectName="country_pill")
        self.source_group.addButton(self.rb_sheet, 0)
        self.source_group.addButton(self.rb_excel, 1)
        saved_source = (cfg.get("source") or "sheet").lower()
        (self.rb_excel if saved_source == "excel" else self.rb_sheet).setChecked(True)
        src_row.addWidget(self.rb_sheet)
        src_row.addWidget(self.rb_excel)
        src_row.addStretch(1)
        c1v.addLayout(src_row)

        # Google Sheet: ID + tabs
        self.sheet_box = QWidget()
        sb = QVBoxLayout(self.sheet_box)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(6)
        sb.addWidget(QLabel("Spreadsheet ID (dán được cả URL):", objectName="card_desc"))
        self.sheet_id_edit = QLineEdit(cfg.get("sheet_id") or DEFAULT_SHEET_ID)
        self.sheet_id_edit.setPlaceholderText(DEFAULT_SHEET_ID)
        sb.addWidget(self.sheet_id_edit)
        sb.addWidget(QLabel("Tab (nhiều tab cách nhau bằng dấu phẩy):", objectName="card_desc"))
        self.tabs_edit = QLineEdit(cfg.get("tabs") or DEFAULT_TABS)
        self.tabs_edit.setPlaceholderText(DEFAULT_TABS)
        sb.addWidget(self.tabs_edit)
        c1v.addWidget(self.sheet_box)

        # Excel: path + browse
        self.excel_box = QWidget()
        eb = QHBoxLayout(self.excel_box)
        eb.setContentsMargins(0, 0, 0, 0)
        eb.setSpacing(10)
        self.path_edit = QLineEdit(cfg.get("xlsx") or DEFAULT_XLSX)
        eb.addWidget(self.path_edit, 1)
        self.browse_btn = QPushButton("📂  Browse…", objectName="btn_browse")
        self.browse_btn.clicked.connect(self._on_browse)
        eb.addWidget(self.browse_btn)
        c1v.addWidget(self.excel_box)

        self.rb_sheet.toggled.connect(self._on_source_toggle)
        self._on_source_toggle()
        layout.addWidget(card1)

        # Card 2: Mail Domain
        card_dom = QFrame(objectName="card")
        cdv = QVBoxLayout(card_dom)
        cdv.setContentsMargins(20, 18, 20, 18)
        cdv.setSpacing(10)
        dh = QHBoxLayout()
        dh.setSpacing(12)
        di = QLabel("📧")
        di.setStyleSheet("font-size:28px;")
        dh.addWidget(di)
        dc = QVBoxLayout()
        dc.setSpacing(2)
        dc.addWidget(QLabel("Mail Domain", objectName="card_title"))
        dc.addWidget(QLabel("Domain forward về Gmail master (vd: example.com)",
                            objectName="card_desc"))
        dh.addLayout(dc, 1)
        cdv.addLayout(dh)
        self.domain_edit = QLineEdit(cfg.get("domain") or settings.MAIL_DOMAIN)
        self.domain_edit.setPlaceholderText("example.com")
        cdv.addWidget(self.domain_edit)
        layout.addWidget(card_dom)

        # Row: Max rows + Start + Stop
        ctl_row = QHBoxLayout()
        ctl_row.setSpacing(12)
        ctl_row.addWidget(QLabel("⚡  Max rows (0 = all pending):", objectName="card_desc"))
        self.max_spin = QSpinBox()
        self.max_spin.setRange(0, 10000)
        self.max_spin.setValue(0)
        self.max_spin.setMinimumWidth(90)
        ctl_row.addWidget(self.max_spin)
        ctl_row.addSpacing(16)
        ctl_row.addWidget(QLabel("🎯  Dòng (vd 58-87, trống = tất cả):", objectName="card_desc"))
        self.rows_edit = QLineEdit(cfg.get("rows", ""))
        self.rows_edit.setPlaceholderText("58-87")
        self.rows_edit.setMaximumWidth(110)
        ctl_row.addWidget(self.rows_edit)
        ctl_row.addSpacing(16)
        ctl_row.addWidget(QLabel("🧵  Dòng/luồng (0 = 1 luồng):", objectName="card_desc"))
        self.split_spin = QSpinBox()
        self.split_spin.setRange(0, 1000)
        self.split_spin.setSingleStep(10)
        self.split_spin.setValue(int(cfg.get("split", 100)))
        self.split_spin.setToolTip("Chạy đa luồng: chia thành các vùng N dòng, tối đa 3 Chrome "
                                   "cùng lúc. Chỉ với Google Sheet và khi Max rows = 0.")
        ctl_row.addWidget(self.split_spin)
        ctl_row.addStretch(1)

        # ===== Country selector (UK / DE) — vùng giữa, cạnh nút START =====
        ctry_box = QVBoxLayout()
        ctry_box.setSpacing(4)
        hint = QLabel("Chọn chính xác quốc gia cần tìm", objectName="card_desc")
        hint.setAlignment(Qt.AlignCenter)
        ctry_box.addWidget(hint)
        ctry_pills = QHBoxLayout()
        ctry_pills.setSpacing(10)
        ctry_pills.addWidget(QLabel("🌍  Quốc gia:", objectName="card_desc"))
        self.country_group = QButtonGroup(self)
        self.rb_uk = QRadioButton("UK", objectName="country_pill")
        self.rb_de = QRadioButton("DE", objectName="country_pill")
        self.country_group.addButton(self.rb_uk, 0)
        self.country_group.addButton(self.rb_de, 1)
        saved_country = (cfg.get("country") or "gb").lower()
        (self.rb_de if saved_country == "de" else self.rb_uk).setChecked(True)
        ctry_pills.addWidget(self.rb_uk)
        ctry_pills.addWidget(self.rb_de)
        ctry_box.addLayout(ctry_pills)
        ctl_row.addLayout(ctry_box)
        ctl_row.addStretch(1)

        self.start_btn = QPushButton("▶  START", objectName="btn_primary")
        self.start_btn.setMinimumWidth(140)
        self.start_btn.clicked.connect(self._on_start)
        ctl_row.addWidget(self.start_btn)
        self.stop_btn = QPushButton("■  STOP", objectName="btn_stop")
        self.stop_btn.setMinimumWidth(120)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        ctl_row.addWidget(self.stop_btn)
        layout.addLayout(ctl_row)

        # Progress + chips
        prog_row = QHBoxLayout()
        prog_row.setSpacing(12)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("%v / %m  (%p%)")
        prog_row.addWidget(self.progress, 1)
        self.chip_ok = QLabel("OK: 0", objectName="chip_ok")
        self.chip_err = QLabel("ERR: 0", objectName="chip_err")
        self.chip_total = QLabel("TOTAL: 0", objectName="chip_total")
        for w in (self.chip_ok, self.chip_err, self.chip_total):
            prog_row.addWidget(w)
        layout.addLayout(prog_row)

        # Card 3: Live Logs
        logs_card = QFrame(objectName="card_logs")
        lv = QVBoxLayout(logs_card)
        lv.setContentsMargins(16, 12, 16, 12)
        lv.setSpacing(8)
        log_head = QHBoxLayout()
        log_head.setSpacing(8)
        log_head.addWidget(QLabel("💻  Live Logs", objectName="section_title"))
        log_head.addStretch(1)
        clear_btn = QPushButton("🗑  Clear Logs", objectName="btn_clear")
        clear_btn.clicked.connect(lambda: self.log_view.clear())
        log_head.addWidget(clear_btn)
        lv.addLayout(log_head)
        self.log_view = QTextEdit(objectName="logview")
        self.log_view.setReadOnly(True)
        f = QFont("Consolas", 10)
        f.setStyleHint(QFont.Monospace)
        self.log_view.setFont(f)
        lv.addWidget(self.log_view, 1)
        layout.addWidget(logs_card, 1)

        return layout

    # ---------- Bottom bar ----------
    def _build_bottom_bar(self) -> QWidget:
        bar = QFrame(objectName="bottombar")
        bar.setFixedHeight(38)
        h = QHBoxLayout(bar)
        h.setContentsMargins(20, 0, 20, 0)
        self.bottom_left = QLabel("● Sẵn sàng", objectName="bottom_left")
        h.addWidget(self.bottom_left)
        h.addStretch(1)
        self.bottom_runtime = QLabel("Thời gian chạy:  00:00:00", objectName="bottom_text")
        h.addWidget(self.bottom_runtime)
        h.addSpacing(40)
        self.bottom_right = QLabel("⚡ Sẵn sàng", objectName="bottom_text")
        h.addWidget(self.bottom_right)
        return bar

    # ---------- Slots ----------
    def _tick(self):
        now = datetime.now()
        self.lbl_time.setText(now.strftime("%d/%m/%Y %H:%M:%S"))
        if self._start_ts and self.thread:
            d = now - self._start_ts
            tot = int(d.total_seconds())
            h, m, s = tot // 3600, (tot % 3600) // 60, tot % 60
            self.bottom_runtime.setText(f"Thời gian chạy:  {h:02d}:{m:02d}:{s:02d}")

    def _on_browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file Excel", self.path_edit.text(), "Excel files (*.xlsx)"
        )
        if path:
            self.path_edit.setText(path)

    def _on_source_toggle(self):
        use_sheet = self.rb_sheet.isChecked()
        self.sheet_box.setVisible(use_sheet)
        self.excel_box.setVisible(not use_sheet)

    def _build_source(self) -> dict:
        """Đọc form → mô tả nguồn dữ liệu cho WorkerThread. Raise nếu form sai."""
        if self.rb_sheet.isChecked():
            sid = self.sheet_id_edit.text().strip()
            if not sid:
                raise ValueError("Chưa nhập Spreadsheet ID")
            tabs = [t.strip() for t in self.tabs_edit.text().split(",") if t.strip()]
            if not tabs:
                raise ValueError("Chưa nhập tên tab (vd: Tab1,Tab2)")
            return {"kind": "sheet", "spreadsheet_id": sid, "tabs": tabs}
        xlsx = Path(self.path_edit.text().strip())
        if not xlsx.exists():
            raise ValueError(f"File không tồn tại: {xlsx}")
        return {"kind": "excel", "path": str(xlsx)}

    def _parse_rows(self) -> Optional[tuple]:
        """Ô "Dòng": "58-87" -> (58, 87); "58" -> (58, 58); "58-" -> (58, None)."""
        txt = self.rows_edit.text().strip().replace(" ", "")
        if not txt:
            return None
        try:
            if "-" not in txt:
                n = int(txt)
                return (n, n)
            a, _, b = txt.partition("-")
            start = int(a) if a else 2
            end = int(b) if b else None
        except ValueError:
            raise ValueError(f"Ô Dòng không hợp lệ: {txt!r} (đúng dạng: 58-87)")
        if start < 2:
            raise ValueError("Dòng đầu phải >= 2 (dòng 1 là header)")
        if end is not None and end < start:
            raise ValueError(f"Ô Dòng {txt!r}: dòng cuối nhỏ hơn dòng đầu")
        return (start, end)

    def _on_start(self):
        try:
            source = self._build_source()
            row_range = self._parse_rows()
        except ValueError as e:
            self._append_log("ERROR", str(e))
            return
        domain = self.domain_edit.text().strip()
        verr = _validate_domain(domain)
        if verr:
            self._append_log("ERROR", f"Mail Domain: {verr}")
            return
        country = self._selected_country()
        # Save config
        _save_config({
            "source": "sheet" if self.rb_sheet.isChecked() else "excel",
            "sheet_id": self.sheet_id_edit.text().strip(),
            "tabs": self.tabs_edit.text().strip(),
            "xlsx": self.path_edit.text().strip(),
            "rows": self.rows_edit.text().strip(),
            "split": self.split_spin.value(),
            "domain": domain,
            "country": country,
        })

        max_rows = self.max_spin.value() or None
        self._stats = {"ok": 0, "err": 0, "total": 0, "done": 0}
        self.progress.setValue(0)
        self.progress.setMaximum(100)
        self._update_chips()
        self.log_view.clear()
        self._start_ts = datetime.now()

        self._append_log("INFO", f"Quốc gia tra cứu: {country.upper()}")
        if source["kind"] == "sheet":
            self._append_log("INFO",
                             "Nguồn: Google Sheet — tab " + ", ".join(source["tabs"]))
        else:
            self._append_log("INFO", f"Nguồn: Excel — {source['path']}")
        if row_range:
            lo, hi = row_range
            self._append_log("INFO", f"Chỉ chạy dòng {lo}-{hi if hi else 'hết'} "
                                     f"(dòng ngoài khoảng không bị đụng tới)")
        self.thread = WorkerThread(source, max_rows, domain=domain, country=country,
                                   row_range=row_range, split=self.split_spin.value())
        self.thread.started_run.connect(self._on_started)
        self.thread.row_done.connect(self._on_row_done)
        self.thread.log.connect(self._append_log)
        self.thread.finished_run.connect(self._on_finished)
        self.thread.failed.connect(self._on_failed)
        self.thread.start()

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self._set_form_enabled(False)
        self.lbl_status.setText("Running")
        self.lbl_status.setStyleSheet("color:#ffb74d;")
        self.bottom_left.setText("● Đang chạy")
        self.bottom_left.setStyleSheet("color:#ffb74d;")

    def _selected_country(self) -> str:
        """Trả về 'de' nếu chọn DE, ngược lại 'gb' (UK)."""
        return "de" if self.rb_de.isChecked() else "gb"

    def _on_stop(self):
        if not self.thread:
            return
        self._append_log("WARNING", "STOP — kill bot Chrome ngay...")
        killed = self.thread.request_stop()
        self._append_log("INFO", f"Đã kill {killed} Chrome bot process.")
        self.stop_btn.setEnabled(False)

    def _on_started(self, total: int):
        self._stats["total"] = total
        self.progress.setMaximum(max(total, 1))
        self._update_chips()
        self._append_log("INFO", f"Tổng số dòng cần xử lý: {total}")

    def _on_row_done(self, location: str, value: str):
        self._stats["done"] += 1
        if value.startswith("ERROR"):
            self._stats["err"] += 1
            self._append_log("ERROR", f"{location} → {value} (ô VAT giữ trống)")
        else:
            self._stats["ok"] += 1
            self._append_log("SUCCESS", f"{location} → {value}")
        self.progress.setValue(self._stats["done"])
        self._update_chips()

    def _update_chips(self):
        self.chip_ok.setText(f"OK: {self._stats['ok']}")
        self.chip_err.setText(f"ERR: {self._stats['err']}")
        self.chip_total.setText(f"TOTAL: {self._stats['total']}")

    def _on_finished(self, result: dict):
        self._append_log("SUCCESS",
            f"Hoàn tất. OK={result.get('ok')} ERR={result.get('err')} TOTAL={result.get('total')}")
        self._reset_buttons("Hoàn tất", "#4ade80")

    def _on_failed(self, msg: str):
        self._append_log("ERROR", f"Worker dừng: {msg}")
        self._reset_buttons("Stopped", "#ff6b6b")

    def _set_form_enabled(self, on: bool):
        for w in (self.browse_btn, self.max_spin, self.rows_edit, self.split_spin, self.domain_edit,
                  self.rb_uk, self.rb_de, self.rb_sheet, self.rb_excel,
                  self.sheet_id_edit, self.tabs_edit, self.path_edit):
            w.setEnabled(on)

    def _reset_buttons(self, status_text: str, color: str):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._set_form_enabled(True)
        self.lbl_status.setText(status_text)
        self.lbl_status.setStyleSheet(f"color:{color};")
        self.bottom_left.setText(f"● {status_text}")
        self.bottom_left.setStyleSheet(f"color:{color};")
        self.thread = None

    def _append_log(self, level: str, msg: str):
        color = LEVEL_COLOR.get(level, "#cdd9eb")
        ts = datetime.now().strftime("%H:%M:%S")
        safe = msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.log_view.append(
            f'<span style="color:#6b7d99">[{ts}]</span> '
            f'<span style="color:{color}; font-weight:700">[{level}]</span> '
            f'<span style="color:#cdd9eb">{safe}</span>'
        )
        self.log_view.moveCursor(QTextCursor.End)

    def closeEvent(self, event):
        # Khi đóng cửa sổ, kill bot Chrome còn sót
        if self.thread:
            try:
                self.thread.request_stop()
            except Exception:
                pass
        event.accept()
