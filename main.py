

import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import apply_theme


def main():
    app = QApplication(sys.argv)  # every PyQt program needs one QApplication
    apply_theme(app)  # colours, fonts and rounded cards (ui/theme.py)

    window = MainWindow()
    window.show()
    window.load_default_data()  # open data/wildlife_records.csv if it exists

    if "--smoke-test" in sys.argv:
        print(f"Window opened. Records loaded: {len(window.full_records)}", flush=True)
        QTimer.singleShot(3000, window.close)  # close the window after 3 seconds

    sys.exit(app.exec())  # run the GUI until the window is closed


if __name__ == "__main__":
    main()
