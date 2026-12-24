"""VAT-Search bot — GUI entry point.

Cách chạy:
    python src/main_gui.py

Hoặc đóng gói thành .exe (xem build.bat).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# AppUserModelID phải set TRƯỚC khi tạo QApplication để taskbar icon đúng
try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VATSearch.Bot.1.0")
except Exception:
    pass

from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.main_window import MainWindow, ICON_PATH  # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("VAT Search Bot")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    win = MainWindow()
    win.show()
    win.raise_()
    win.activateWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
