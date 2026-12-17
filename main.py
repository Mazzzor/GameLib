"""程序入口。

启动：python main.py
打包：pyinstaller --noconsole --onefile --name 游戏库 main.py
"""

from __future__ import annotations

import sys
import traceback

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMessageBox

from gamelib.store import data_dir, icons_dir, log_line
from gamelib.updater import APP_VERSION
from gamelib.window import MainWindow


def _install_excepthook() -> None:
    """未捕获异常写日志 + 弹窗，避免静默崩溃。"""
    def hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_line("CRASH:", text)
        try:
            QMessageBox.critical(
                None, "出错了",
                f"{exc_type.__name__}: {exc_value}\n\n详情已写入日志：\n{data_dir() / 'launcher.log'}",
            )
        except Exception:
            pass
    sys.excepthook = hook


def main() -> int:
    log_line("=== start, Python 版", APP_VERSION)

    app = QApplication(sys.argv)
    app.setApplicationName("游戏库-私人游戏库")
    # 不靠"最后一个窗口关闭"来退出：Toast 等浮层销毁时可能误触发，
    # 导致主窗口还开着程序就退了。改由主窗口 closeEvent 显式退出。
    app.setQuitOnLastWindowClosed(False)

    _install_excepthook()

    # 图标
    ico = data_dir() / "app.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))

    win = MainWindow()
    win.show()

    log_line("window shown")
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
