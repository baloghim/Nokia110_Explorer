import argparse
import sys

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication

from nokia110.main_window import MainWindow, icon
from nokia110.version import VERSION


def main():
    parser = argparse.ArgumentParser(description="Nokia110 Explorer")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Nokia110 Explorer")
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(icon("phone"))
    if sys.platform == "win32":
        from ctypes import windll
        windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nokia110Explorer.App")
    window = MainWindow()
    window.show()
    if args.smoke_test:
        def finish():
            ready = window.isVisible() and window.tabs.count() == 2 and not icon("phone").pixmap(32, 32).isNull()
            app.exit(0 if ready else 1)

        QTimer.singleShot(100, finish)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
