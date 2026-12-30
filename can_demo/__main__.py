import argparse
import sys

from PySide6.QtWidgets import QApplication

from . import APP_TITLE
from .window import MainWindow


def main():
    parser = argparse.ArgumentParser(description=f"Quectel Pi M2 {APP_TITLE}")
    parser.add_argument("--simulate", action="store_true", help="Start the built-in simulation without hardware")
    parser.add_argument("--channel", default="can0", help="Linux SocketCAN interface (default: can0)")
    parser.add_argument("--fd", action="store_true", help="Enable CAN FD")
    parser.add_argument("--fullscreen", action="store_true", help="Full screen (press Esc to leave full screen)")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    window = MainWindow(simulate=args.simulate, channel=args.channel, fd=args.fd)
    if args.fullscreen:
        from PySide6.QtGui import QKeySequence, QShortcut

        shortcut = QShortcut(QKeySequence("Esc"), window)
        shortcut.activated.connect(window.showNormal)
        window.showFullScreen()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
