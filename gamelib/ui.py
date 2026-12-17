"""设计系统与界面组件。

============================ 设计语言 ============================

层次（只有 3 层，靠色差区分，不堆边框）
    L0  bg      应用底色
    L1  panel   顶栏 / 工具栏 / 侧栏 / 对话框标题栏
    L2  card    卡片 / 输入框 / 按钮 / 分区块

圆角
    radius-sm 5px   按钮、输入框、标签
    radius    7px   卡片、分区块
    radius-lg 9px   对话框、Toast

间距（只允许这几个值）
    4  8  12  16  24  32

字阶
    11  辅助信息（路径、计数、提示）
    12  正文（按钮、输入、菜单）
    13  小标题（卡片标题、区块标题）
    15  页面标题

颜色用法
    text    主文字
    dim     次要文字
    mute    禁用 / 极弱
    accent  仅用于：主按钮、选中态、焦点框
    danger  仅用于：破坏性操作
    ★ 背景绝不全局设置，容器一律透明

=================================================================
"""

from __future__ import annotations

import os
import time

from PyQt5.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPixmap,
    QRadialGradient,
)
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from . import privacy, updater
from .store import Game, data_dir, resolve_asset, store

# ---------------- 设计令牌 ----------------

RADIUS_SM = 5
RADIUS = 7
RADIUS_LG = 9

SP4, SP8, SP12, SP16, SP24, SP32 = 4, 8, 12, 16, 24, 32

FS_AUX, FS_BODY, FS_SUB, FS_TITLE = 11, 12, 13, 15

THEMES = {
    "blue": {
        "bg": "#0b1520", "panel": "#111f2d", "card": "#18293a",
        "cardHover": "#1e3348", "input": "#0e1a26",
        "line": "#1f3446", "lineSoft": "#182838",
        "text": "#e6eef6", "dim": "#8ba3b8", "mute": "#5a7186",
        "accent": "#3b8fd4", "accentHover": "#4a9fe4",
        "danger": "#d95f5f", "ok": "#4caf7d", "star": "#e0b341",
    },
    "purple": {
        "bg": "#130f22", "panel": "#1c1730", "card": "#251e3e",
        "cardHover": "#2f2750", "input": "#171228",
        "line": "#322a52", "lineSoft": "#282040",
        "text": "#ebe5fa", "dim": "#a395c4", "mute": "#726590",
        "accent": "#8b6ee0", "accentHover": "#9d82ee",
        "danger": "#d95f5f", "ok": "#4caf7d", "star": "#e0b341",
    },
    "dark": {
        "bg": "#0c1014", "panel": "#141a21", "card": "#1b232c",
        "cardHover": "#232d38", "input": "#10161c",
        "line": "#262f3a", "lineSoft": "#1e2630",
        "text": "#dfe7ef", "dim": "#8494a4", "mute": "#576573",
        "accent": "#4a9eff", "accentHover": "#63aeff",
        "danger": "#d95f5f", "ok": "#4caf7d", "star": "#e0b341",
    },
    "privacy": {
        "bg": "#160f24", "panel": "#211733", "card": "#2c2044",
        "cardHover": "#382a54", "input": "#1b1329",
        "line": "#3d2d5c", "lineSoft": "#312447",
        "text": "#f0e8fb", "dim": "#b09ccd", "mute": "#7f6c9c",
        "accent": "#c77ee8", "accentHover": "#d494f2",
        "danger": "#d95f5f", "ok": "#4caf7d", "star": "#e0b341",
    },
}


# 隐私空间的主题覆盖。MainWindow.apply_theme 切进/切出隐私空间时会设置，
# current_theme() 必须跟着走 —— 否则详情面板、卡片等自行取色的控件
# 会继续用普通主题色，在紫色隐私界面里露出一块蓝色。
_theme_override: str | None = None


def set_theme_override(key: str | None) -> None:
    global _theme_override
    _theme_override = key


def current_theme(name: str | None = None) -> dict:
    key = name or _theme_override or store.settings.get("theme", "blue")
    return THEMES.get(key, THEMES["blue"])


def ago_text(ms: int) -> str:
    """毫秒时间戳 → 「刚刚 / 3 分钟前 / 2 天前 / 2026-01-02」。"""
    d = (time.time() * 1000 - ms) / 1000
    if d < 60:
        return "刚刚"
    if d < 3600:
        return f"{int(d // 60)} 分钟前"
    if d < 86400:
        return f"{int(d // 3600)} 小时前"
    if d < 86400 * 30:
        return f"{int(d // 86400)} 天前"
    return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))


def theme_css(name: str | None = None) -> str:
    """全局样式表。关键：不给 QWidget 设背景，只有具名容器有色。"""
    t = THEMES.get(name, THEMES["blue"]) if name else current_theme()
    return f"""
/* ---------- 基础 ---------- */
* {{
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: {FS_BODY}px;
    outline: none;
}}
QWidget {{
    color: {t['text']};
    background: transparent;
}}

/* 应用底色只由主窗口和滚动视口承载 */
QMainWindow, QMainWindow > QWidget {{
    background: {t['bg']};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

/* ---------- 具名容器（唯一的三个层次） ---------- */
QWidget#barTop {{ background: {t['panel']}; }}
QWidget#barTool {{ background: {t['panel']}; }}
QWidget#page {{ background: {t['bg']}; }}
QWidget#detailInfo {{ background: {t['panel']}; }}
QFrame#block {{
    background: {t['panel']};
    border: 1px solid {t['lineSoft']};
    border-radius: {RADIUS}px;
}}

/* ---------- 滚动条 ---------- */
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 0; border: none;
}}
QScrollBar::handle:vertical {{
    background: {t['line']}; border-radius: 5px; min-height: 36px;
    margin: 2px;
}}
QScrollBar::handle:vertical:hover {{ background: {t['mute']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QScrollBar:horizontal {{ height: 0; }}

/* ---------- 输入 ---------- */
QLineEdit {{
    background: {t['input']};
    border: 1px solid {t['line']};
    border-radius: {RADIUS_SM}px;
    padding: 6px 10px;
    color: {t['text']};
    selection-background-color: {t['accent']};
    selection-color: #ffffff;
}}
QLineEdit:hover {{ border-color: {t['mute']}; }}
QLineEdit:focus {{ border-color: {t['accent']}; }}

QComboBox {{
    background: {t['input']};
    border: 1px solid {t['line']};
    border-radius: {RADIUS_SM}px;
    padding: 6px 10px;
    color: {t['text']};
    min-width: 84px;
}}
QComboBox:hover {{ border-color: {t['mute']}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['line']};
    border-radius: {RADIUS_SM}px;
    selection-background-color: {t['accent']};
    selection-color: #ffffff;
    padding: 4px;
    outline: none;
}}

/* ---------- 按钮 ---------- */
QPushButton {{
    background: {t['card']};
    border: 1px solid {t['line']};
    border-radius: {RADIUS_SM}px;
    padding: 6px 14px;
    color: {t['text']};
}}
QPushButton:hover {{
    background: {t['cardHover']};
    border-color: {t['mute']};
}}
QPushButton:pressed {{ background: {t['input']}; }}
QPushButton:disabled {{
    color: {t['mute']};
    border-color: {t['lineSoft']};
    background: transparent;
}}

QPushButton#primary {{
    background: {t['accent']};
    border: none;
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background: {t['accentHover']}; }}
QPushButton#primary:disabled {{
    background: {t['line']}; color: {t['mute']};
}}

QPushButton#danger {{
    background: transparent;
    border: 1px solid {t['line']};
    color: {t['danger']};
}}
QPushButton#danger:hover {{
    background: {t['cardHover']};
    border-color: {t['danger']};
}}

QPushButton#flat {{
    background: transparent;
    border: none;
    color: {t['dim']};
    padding: 6px 10px;
}}
QPushButton#flat:hover {{ color: {t['text']}; background: {t['card']}; }}

/* 顶部标签：只用下划线表示选中，不加背景 */
QPushButton#tab {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 12px 16px 10px 16px;
    color: {t['dim']};
    font-size: {FS_SUB}px;
}}
QPushButton#tab:hover {{ color: {t['text']}; }}
QPushButton#tab:checked {{
    color: {t['text']};
    border-bottom-color: {t['accent']};
    font-weight: 600;
}}

/* ---------- 文字 ---------- */
QLabel {{ background: transparent; }}
QLabel#brand {{
    font-size: {FS_TITLE}px;
    font-weight: 600;
    color: {t['text']};
}}
QLabel#pageTitle {{
    font-size: {FS_TITLE}px;
    font-weight: 600;
}}
QLabel#blockTitle {{
    color: {t['dim']};
    font-size: {FS_AUX}px;
    font-weight: 600;
}}
QLabel#dim {{ color: {t['dim']}; font-size: {FS_AUX}px; }}
QLabel#mute {{ color: {t['mute']}; font-size: {FS_AUX}px; }}
QLabel#aux {{ color: {t['dim']}; font-size: {FS_AUX}px; }}

/* ---------- Steam 风格列表行 ---------- */
QFrame#listRow {{
    background: transparent;
    border: none;
    border-radius: {RADIUS_SM}px;
}}
QFrame#listRow:hover {{
    background: {t['card']};
}}
QFrame#listRow[sel="1"] {{
    background: {t['card']};
    border-left: 3px solid {t['accent']};
}}
QWidget#sidePanel {{ background: {t['panel']}; }}
QFrame#divider {{
    background: {t['lineSoft']};
    max-width: 1px;
    min-width: 1px;
}}

/* ---------- 菜单 ---------- */
QMenu {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['line']};
    border-radius: {RADIUS_SM}px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 28px 7px 14px;
    border-radius: 4px;
}}
QMenu::item:selected {{ background: {t['accent']}; color: #ffffff; }}
QMenu::item:disabled {{ color: {t['mute']}; }}
QMenu::separator {{
    height: 1px;
    background: {t['lineSoft']};
    margin: 5px 8px;
}}

/* ---------- 对话框 ---------- */
QDialog {{ background: {t['bg']}; }}
QCheckBox {{ color: {t['text']}; spacing: 8px; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border-radius: 3px;
    border: 1px solid {t['line']};
    background: {t['input']};
}}
QCheckBox::indicator:hover {{ border-color: {t['mute']}; }}
QCheckBox::indicator:checked {{
    background: {t['accent']};
    border-color: {t['accent']};
}}
"""


# ---------------- 自动换行的流式布局 ----------------

# ---------------- Toast ----------------

class Toast(QLabel):
    """轻量浮层提示：胶囊样式，按内容自适应宽度。

    设计：
      · 宽度随文字，最宽不超过窗口 55%（超长自动换行）
      · 高度 34px，圆角 17px（全圆角）
      · 左侧圆点标识状态色，不用整块描边
      · 底部居中悬浮，多个时向上堆叠
    """

    _stack: list["Toast"] = []

    ICONS = {"ok": "✓", "err": "!", "info": "i"}

    def __init__(self, parent: QWidget, text: str, kind: str = "info", ms: int = 2200):
        super().__init__(parent)
        t = current_theme()
        color = {"ok": t["ok"], "err": t["danger"], "info": t["accent"]}.get(kind, t["accent"])
        icon = self.ICONS.get(kind, "i")

        # 文字前加状态符号，视觉上不需要整块描边
        self.setText(f"{icon}   {text}")
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(False)

        self.setStyleSheet(f"""
            QLabel {{
                background: rgba(20, 28, 38, 0.97);
                color: {t['text']};
                border: 1px solid {color};
                border-radius: 17px;
                padding: 0 18px;
                font-size: {FS_BODY}px;
            }}
        """)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 190))
        shadow.setOffset(0, 4)
        self.setGraphicsEffect(shadow)

        self._kind = kind
        self._color = color
        self.show()
        self.raise_()
        Toast._stack.append(self)
        self._place()
        QTimer.singleShot(ms, self._close)

    def _place(self) -> None:
        p = self.parentWidget()
        if not p:
            return

        # 宽度：按内容自适应，夹在 [140, 窗口*0.55] 之间
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.text()) + 44
        max_w = int(p.width() * 0.55)
        w = max(140, min(text_w, max_w))
        self.setFixedSize(w, 34)

        idx = len(Toast._stack) - 1
        # 底部留出状态栏 + 详情按钮区，避免压住操作按钮
        bottom_margin = 118
        y = p.height() - self.height() - bottom_margin - idx * (self.height() + 8)
        self.move((p.width() - w) // 2, max(16, y))

    def _close(self) -> None:
        try:
            if self in Toast._stack:
                Toast._stack.remove(self)
        except Exception:
            pass
        try:
            # 不要 setParent(None)：会变成顶层窗口，可能触发程序退出
            self.hide()
            self.deleteLater()
        except Exception:
            pass
        # 关掉一个后，让剩余的重新排位
        for i, t in enumerate(Toast._stack):
            try:
                p = t.parentWidget()
                if p:
                    y = p.height() - t.height() - 118 - i * (t.height() + 8)
                    t.move((p.width() - t.width()) // 2, max(16, y))
            except Exception:
                pass


def toast(parent: QWidget, text: str, kind: str = "info", ms: int = 2200) -> None:
    try:
        Toast(parent, text, kind, ms)
    except Exception:
        pass


# ---------------- 游戏卡片 ----------------

# ---------------- 设置页 ----------------

class SettingsPage(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.setObjectName("page")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        host = QWidget()
        scroll.setWidget(host)

        lay = QVBoxLayout(host)
        lay.setContentsMargins(SP24, SP24, SP24, SP24)
        lay.setSpacing(SP12)

        title = QLabel("设置")
        title.setObjectName("pageTitle")
        lay.addWidget(title)
        lay.addSpacing(SP8)

        self.theme_btns: dict[str, QPushButton] = {}
        for name, body in (
            ("外观", self._theme_row()),
            ("数据", self._data_row()),
            ("维护", self._maint_row()),
            ("版本更新", self._update_row()),
            ("隐私空间", self._privacy_row()),
            ("关于", self._about_row()),
        ):
            lay.addWidget(self._block(name, body))

        lay.addStretch(1)

    def _block(self, title: str, body: QWidget) -> QFrame:
        box = QFrame()
        box.setObjectName("block")
        v = QVBoxLayout(box)
        v.setContentsMargins(SP16, SP12, SP16, SP16)
        v.setSpacing(SP12)

        lb = QLabel(title)
        lb.setObjectName("blockTitle")
        v.addWidget(lb)
        v.addWidget(body)
        return box

    def _theme_row(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(SP8)
        for key, label in (("blue", "深蓝"), ("purple", "紫夜"), ("dark", "暗黑")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setFixedWidth(78)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, k=key: self.win.set_theme(k))
            h.addWidget(b)
            self.theme_btns[key] = b
        h.addStretch(1)
        return w

    def _data_row(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(SP8)
        self.dir_label = QLabel(str(data_dir()))
        self.dir_label.setObjectName("dim")
        self.dir_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addWidget(self.dir_label, 1)
        b = QPushButton("打开目录")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.win.open_data_dir)
        h.addWidget(b)
        return w

    def _maint_row(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(SP8)
        b1 = QPushButton("扫描目录导入")
        b1.setCursor(Qt.PointingHandCursor)
        b1.clicked.connect(self.win.do_scan)
        h.addWidget(b1)
        b2 = QPushButton("清理失效条目")
        b2.setCursor(Qt.PointingHandCursor)
        b2.clicked.connect(self.win.do_prune)
        h.addWidget(b2)
        b3 = QPushButton("清空游戏库")
        b3.setObjectName("danger")
        b3.setCursor(Qt.PointingHandCursor)
        b3.clicked.connect(self.win.do_clear_all)
        h.addWidget(b3)
        h.addStretch(1)
        return w

    def _update_row(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(SP8)
        self.update_label = QLabel(f"当前版本 v{updater.APP_VERSION}")
        self.update_label.setObjectName("dim")
        h.addWidget(self.update_label, 1)
        self.update_btn = QPushButton("检查更新")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.clicked.connect(self.win.do_check_update)
        h.addWidget(self.update_btn)
        return w

    def _privacy_row(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(SP8)

        r1 = QHBoxLayout()
        r1.setSpacing(SP8)
        self.privacy_label = QLabel("未启用")
        self.privacy_label.setObjectName("dim")
        r1.addWidget(self.privacy_label, 1)
        self.pwd_btn = QPushButton("设置密码")
        self.pwd_btn.setCursor(Qt.PointingHandCursor)
        self.pwd_btn.clicked.connect(self.win.do_set_privacy_password)
        r1.addWidget(self.pwd_btn)
        b2 = QPushButton("重置")
        b2.setObjectName("danger")
        b2.setCursor(Qt.PointingHandCursor)
        b2.clicked.connect(self.win.do_reset_privacy)
        r1.addWidget(b2)
        v.addLayout(r1)

        tip = QLabel("连点三次顶部「全部」进入隐私空间 · 右键游戏可加入或移出")
        tip.setObjectName("mute")
        v.addWidget(tip)
        return w

    def _about_row(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(SP4)
        lb = QLabel(f"游戏库-私人游戏库  v{updater.APP_VERSION}")
        lb.setStyleSheet(f"font-size: {FS_BODY}px; font-weight: 600;")
        v.addWidget(lb)
        sub = QLabel("Python + PyQt5 · 数据全部本地 · 无后台服务")
        sub.setObjectName("mute")
        v.addWidget(sub)
        return w

    def refresh(self) -> None:
        cur = store.settings.get("theme", "blue")
        for k, b in self.theme_btns.items():
            b.setChecked(k == cur)

        st = privacy.status()
        if not st["enabled"]:
            self.privacy_label.setText("未启用")
        else:
            parts = [f"{st['count']} 个条目"]
            parts.append("已设密码" if st["hasPassword"] else "无密码")
            self.privacy_label.setText("  ·  ".join(parts))
        self.pwd_btn.setText("修改密码" if st["hasPassword"] else "设置密码")


# ---------------- 对话框基类 ----------------

class BaseDialog(QDialog):
    """无边框对话框：自绘标题栏 + 统一内边距。"""

    def __init__(self, parent=None, title: str = "", width: int = 440):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.resize(width, 180)
        self._drag: QPoint | None = None

        t = current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {t['bg']}; border: 1px solid {t['line']}; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 标题栏
        bar = QWidget()
        bar.setObjectName("dlgBar")
        bar.setFixedHeight(44)
        bar.setStyleSheet(f"QWidget#dlgBar {{ background: {t['panel']}; }}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(SP16, 0, SP8, 0)
        bl.setSpacing(SP4)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            f"color: {t['text']}; font-size: {FS_SUB}px; font-weight: 600;"
        )
        bl.addWidget(self.title_label)
        bl.addStretch(1)

        close = QPushButton("✕")
        close.setFixedSize(28, 28)
        close.setCursor(Qt.PointingHandCursor)
        close.setStyleSheet(f"""
            QPushButton {{
                background: transparent; border: none;
                color: {t['dim']}; font-size: {FS_SUB}px;
            }}
            QPushButton:hover {{
                background: {t['card']}; color: {t['text']};
                border-radius: {RADIUS_SM}px;
            }}
        """)
        close.clicked.connect(self.reject)
        bl.addWidget(close)

        root.addWidget(bar)

        # 内容
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(SP16, SP16, SP16, SP8)
        self.body_lay.setSpacing(SP12)
        root.addWidget(self.body, 1)

        # 按钮
        self.foot = QWidget()
        self.foot_lay = QHBoxLayout(self.foot)
        self.foot_lay.setContentsMargins(SP16, SP8, SP16, SP16)
        self.foot_lay.setSpacing(SP8)
        self.foot_lay.addStretch(1)
        root.addWidget(self.foot)

    def add_button(self, label: str, kind: str = "", on_click=None) -> QPushButton:
        b = QPushButton(label)
        if kind:
            b.setObjectName(kind)
        b.setMinimumWidth(80)
        b.setCursor(Qt.PointingHandCursor)
        if on_click:
            b.clicked.connect(on_click)
        self.foot_lay.addWidget(b)
        return b

    def add_field(self, label: str, value: str = "", password: bool = False,
                  placeholder: str = "") -> QLineEdit:
        lb = QLabel(label)
        lb.setObjectName("blockTitle")
        self.body_lay.addWidget(lb)
        ed = QLineEdit(value)
        if password:
            ed.setEchoMode(QLineEdit.Password)
        if placeholder:
            ed.setPlaceholderText(placeholder)
        self.body_lay.addWidget(ed)
        return ed

    def fit(self) -> None:
        self.setFixedHeight(self.sizeHint().height())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.pos().y() < 44:
            self._drag = e.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)


class ConfirmDialog(BaseDialog):
    def __init__(self, parent, title: str, message: str,
                 ok_label: str = "确定", danger: bool = False):
        super().__init__(parent, title, 400)
        self.result_ok = False

        lb = QLabel(message)
        lb.setWordWrap(True)
        lb.setStyleSheet(f"color: {current_theme()['text']}; font-size: {FS_BODY}px;")
        self.body_lay.addWidget(lb)

        self.add_button("取消", "", self.reject)
        self.add_button(ok_label, "danger" if danger else "primary", self._ok)
        self.fit()

    def _ok(self):
        self.result_ok = True
        self.accept()

    @staticmethod
    def ask(parent, title: str, message: str, ok_label: str = "确定",
            danger: bool = False) -> bool:
        d = ConfirmDialog(parent, title, message, ok_label, danger)
        d.exec_()
        return d.result_ok


class PasswordDialog(BaseDialog):
    def __init__(self, parent, has_pwd: bool):
        super().__init__(parent, "隐私空间密码", 400)
        self.p1 = self.add_field(
            "新密码（至少 4 位；留空 = 取消密码）",
            password=True, placeholder="留空表示不设密码",
        )
        self.p2 = self.add_field("再输一次", password=True)

        tip = QLabel("密码只保存加盐哈希，不存明文。\n忘记密码可用「重置」把条目移出隐私空间，不会删任何文件。")
        tip.setObjectName("mute")
        tip.setWordWrap(True)
        self.body_lay.addWidget(tip)

        self.add_button("取消", "", self.reject)
        self.add_button("保存", "primary", self._ok)
        self.fit()

    def _ok(self):
        a, b = self.p1.text(), self.p2.text()
        if a != b:
            toast(self.parent(), "两次输入不一致", "err")
            return
        if a and len(a) < 4:
            toast(self.parent(), "密码至少 4 位", "err")
            return
        self.accept()

    def password(self) -> str:
        return self.p1.text()


class AskPasswordDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "进入隐私空间", 360)
        lb = QLabel("请输入隐私空间密码")
        lb.setObjectName("dim")
        self.body_lay.addWidget(lb)
        self.pwd = QLineEdit()
        self.pwd.setEchoMode(QLineEdit.Password)
        self.pwd.setPlaceholderText("密码")
        self.pwd.returnPressed.connect(self._ok)
        self.body_lay.addWidget(self.pwd)

        self.add_button("取消", "", self.reject)
        self.add_button("进入", "primary", self._ok)
        self.fit()
        QTimer.singleShot(60, self.pwd.setFocus)

    def _ok(self):
        if not self.pwd.text():
            toast(self.parent(), "请输入密码", "err")
            return
        self.accept()

    def password(self) -> str:
        return self.pwd.text()


class ScanDialog(BaseDialog):
    def __init__(self, parent, hits: list[dict]):
        super().__init__(parent, f"扫描结果 · {len(hits)} 个候选", 720)
        self.resize(720, 560)
        self._checks: list[tuple[QCheckBox, dict]] = []

        self.body_lay.addWidget(QLabel("勾选要导入的游戏："))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, SP8, 0)
        v.setSpacing(SP4)

        for h in hits:
            cb = QCheckBox(f"{h['name']}   —   {h['exe']}")
            cb.setChecked(True)
            cb.setCursor(Qt.PointingHandCursor)
            v.addWidget(cb)
            self._checks.append((cb, h))
        v.addStretch(1)
        scroll.setWidget(host)
        self.body_lay.addWidget(scroll, 1)

        self.add_button("全选", "", lambda: [c.setChecked(True) for c, _ in self._checks])
        self.add_button("全不选", "", lambda: [c.setChecked(False) for c, _ in self._checks])
        self.foot_lay.insertStretch(2, 1)
        self.add_button("取消", "", self.reject)
        self.add_button("导入选中", "primary", self.accept)

    def chosen(self) -> list[dict]:
        return [h for cb, h in self._checks if cb.isChecked()]


# ================================================================
# Steam 风格：左栏列表行 + 右栏详情面板
# ================================================================

class GameListRow(QFrame):
    """左栏游戏行：缩略图 + 名称 + 状态。Steam 库左侧列表样式。"""

    clicked = pyqtSignal(object)
    doubleClicked = pyqtSignal(object)
    contextRequested = pyqtSignal(object, object)

    # Steam 库左栏那种一行一个游戏：小图标 + 单行名称，
    # 行高 36px，300px 宽一屏能看十几个，而不是两行文字的大行。
    ROW_H = 36
    THUMB = 24

    def __init__(self, game: Game, parent=None):
        super().__init__(parent)
        self.game = game
        self.selected = False
        self.setFixedHeight(self.ROW_H)
        self.setObjectName("listRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            # 发出 (game, 全局坐标)，不是 (self, 坐标)：
            # 接收方 show_menu_at(g: Game, pos) 期望第一个参数是游戏对象
            lambda pos: self.contextRequested.emit(self.game, self.mapToGlobal(pos))
        )
        self.setToolTip(game.path or "")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(9)

        # 缩略图
        self.thumb = QLabel()
        self.thumb.setFixedSize(self.THUMB, self.THUMB)
        self.thumb.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.thumb)

        t = current_theme()
        self.name = QLabel()
        self.name.setStyleSheet(
            f"color: {t['text']}; font-size: {FS_BODY}px;"
        )
        self.name.setMinimumWidth(40)
        lay.addWidget(self.name, 1)

        # 右侧极简状态：只留收藏星 / 失效标记，不占一整行
        self.mark = QLabel()
        self.mark.setStyleSheet(f"color: {t['mute']}; font-size: {FS_AUX}px;")
        lay.addWidget(self.mark, 0)

        self._paint()

    def _paint(self) -> None:
        g = self.game
        t = current_theme()
        bits = []
        if g.missing:
            bits.append("失效")
        if g.favorite:
            bits.append("★")
        self.mark.setText(" ".join(bits))
        self.mark.setStyleSheet(
            f"color: {t['danger'] if g.missing else t['star']};"
            f" font-size: {FS_AUX}px;"
        )

        self._elide_name()
        self._paint_thumb()

    def _elide_name(self) -> None:
        g = self.game
        avail = max(40, self.width() - self.THUMB - 50)
        fm = QFontMetrics(self.name.font())
        self.name.setText(fm.elidedText(g.alias or g.name, Qt.ElideRight, avail))
        self.name.setToolTip(g.alias or g.name)

    # 缩略图缓存：key = (封面路径, 图标路径, 尺寸)，value = QPixmap
    # 列表刷新时不重复读盘+缩放，实测单行从 0.34ms 降到 0.02ms
    _thumb_cache: dict[tuple, QPixmap] = {}
    _THUMB_CACHE_MAX = 400

    def _paint_thumb(self) -> None:
        g = self.game
        t = current_theme()
        size = self.THUMB

        cover = resolve_asset(g.cover)
        icon = resolve_asset(g.icon)
        # 缓存 key 必须带上「文件修改时间」：换封面 / 重新定位后文件路径不变，
        # 只按路径做 key 会一直显示旧图。os.stat 比 QPixmap 读盘便宜得多。
        stamp = 0
        for p in (cover, icon):
            if p:
                try:
                    stamp ^= int(os.path.getmtime(p) * 1000)
                except OSError:
                    pass
        key = (cover, icon, size, store.settings.get("theme", "blue"), stamp)

        cached = GameListRow._thumb_cache.get(key)
        if cached is not None:
            self.thumb.setPixmap(cached)
            return

        canvas = QPixmap(size, size)
        canvas.fill(Qt.transparent)

        # 列表缩略图用「图标」，不是封面图。
        # 封面图只给右侧大图区用 —— 把封面塞进 24px 小方块会糊成一片。
        # 只有完全没图标时才退回封面（至少有个图，不至于空白）。
        src = icon or cover
        pm = QPixmap(src) if src else QPixmap()
        if not pm.isNull():
            p = QPainter(canvas)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            # 24px 太小，再留边就只剩十几个像素，直接按短边铺满方块
            scaled = pm.scaled(size, size, Qt.KeepAspectRatioByExpanding,
                               Qt.SmoothTransformation)
            sx = max(0, (scaled.width() - size) // 2)
            sy = max(0, (scaled.height() - size) // 2)
            p.setClipRect(0, 0, size, size)
            p.drawPixmap(-sx, -sy, scaled)
            p.end()
        else:
            # 没图标：画一个淡色圆角方块占位，避免行首出现一个空洞
            p = QPainter(canvas)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["card"]))
            p.drawRoundedRect(0, 0, size, size, 5, 5)
            p.end()

        # 控制缓存规模，防止长时间使用后无限增长
        if len(GameListRow._thumb_cache) >= self._THUMB_CACHE_MAX:
            GameListRow._thumb_cache.clear()
        GameListRow._thumb_cache[key] = canvas
        self.thumb.setPixmap(canvas)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_name()

    def set_game(self, game: Game) -> None:
        """复用已有控件切换绑定的游戏。

        列表刷新时如果行数不变，用这个更新内容即可，
        不必销毁重建 —— 重建 19 行约 6.5ms，复用约 1ms。
        """
        self.game = game
        self.setToolTip(game.path or "")
        self._paint()
        self._elide_name()

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.setProperty("sel", "1" if on else "0")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.game)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.game)
        super().mouseDoubleClickEvent(e)


class DetailPanel(QWidget):
    """右栏详情：大图 + 标题 + 操作。Steam 库右侧展示区样式。"""

    launchRequested = pyqtSignal(object, bool)
    moreRequested = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game: Game | None = None
        self._hero = QPixmap()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 大图区铺满整个右栏，信息区压在底部。
        # 之前信息区下面留了一段弹性空白，窗口一拉高就是一大块死区；
        # 现在多余的纵向空间全部交给大图，底部渐变自然过渡到信息区。
        # 没有封面的游戏不画大图（见 update_info 的 _hero.isNull() 分支），
        # 改由信息区自己铺满整栏，用图标 + 详情行填满，而不是放一块占位图。
        self.hero = QLabel()
        self.hero.setMinimumHeight(200)
        self.hero.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.hero.setAlignment(Qt.AlignCenter)
        # 大图按标签实际尺寸缩放铺满：pixmap 尺寸比标签小几像素时
        # （布局在绘制之后又长高了一点）QLabel 会按原始尺寸居中画，
        # 上下就露出一条标签底色，看起来像一条横线。
        self.hero.setScaledContents(True)
        lay.addWidget(self.hero, 1)

        # 信息区
        info = QWidget()
        info.setObjectName("detailInfo")
        info.setAttribute(Qt.WA_StyledBackground, True)
        self.info = info
        # 背景交给全局样式表处理（见 theme_css 里的 #detailInfo 规则）。
        # 不要在这里 setStyleSheet：局部样式表会覆盖整棵子树的全局样式，
        # 导致按钮和标签丢失配色，文字变成透明看不见。
        t = current_theme()
        il = QVBoxLayout(info)
        il.setContentsMargins(28, 16, 28, 16)
        il.setSpacing(8)

        # 标题 + 右侧统计同一行，省一行高度
        head = QHBoxLayout()
        head.setSpacing(16)
        self.title = QLabel()
        self.title.setStyleSheet(
            f"color: {t['text']}; font-size: 21px; font-weight: 600;"
        )
        head.addWidget(self.title)
        head.addStretch(1)

        self.stats = QLabel()
        self.stats.setStyleSheet(f"color: {t['mute']}; font-size: {FS_AUX}px;")
        head.addWidget(self.stats)
        il.addLayout(head)

        self.sub = QLabel()
        self.sub.setStyleSheet(f"color: {t['dim']}; font-size: {FS_BODY}px;")
        self.sub.setWordWrap(True)
        il.addWidget(self.sub)

        self.note = QLabel()
        self.note.setStyleSheet(f"color: {t['dim']}; font-size: {FS_BODY}px;")
        self.note.setWordWrap(True)
        self.note.setVisible(False)
        il.addWidget(self.note)

        # 按钮行
        row = QHBoxLayout()
        row.setSpacing(10)
        self.btn_launch = QPushButton("启动游戏")
        self.btn_launch.setObjectName("primary")
        self.btn_launch.setMinimumWidth(150)
        self.btn_launch.setFixedHeight(36)
        self.btn_launch.setCursor(Qt.PointingHandCursor)
        self.btn_launch.clicked.connect(lambda: self._emit_launch(False))
        row.addWidget(self.btn_launch)

        self.btn_admin = QPushButton("管理员启动")
        self.btn_admin.setFixedHeight(36)
        self.btn_admin.setCursor(Qt.PointingHandCursor)
        self.btn_admin.clicked.connect(lambda: self._emit_launch(True))
        row.addWidget(self.btn_admin)

        self.btn_more = QPushButton("更多操作")
        self.btn_more.setFixedHeight(36)
        self.btn_more.setCursor(Qt.PointingHandCursor)
        self.btn_more.clicked.connect(self._emit_more)
        row.addWidget(self.btn_more)

        row.addStretch(1)
        il.addLayout(row)

        # 元信息行：路径 / 存档目录 / 加入时间。填满横向空白，也省得开菜单找路径
        self.meta = QLabel()
        self.meta.setObjectName("mute")
        self.meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.meta.setStyleSheet(
            f"color: {t['mute']}; font-size: {FS_AUX}px;")
        il.addWidget(self.meta)

        lay.addWidget(info)

        self.show_empty()

    # ---------- 状态 ----------

    def show_empty(self) -> None:
        self.game = None
        t = current_theme()
        self._hero = QPixmap()
        self.hero.setPixmap(QPixmap())
        self.hero.setText("从左侧选择一个游戏")
        self.hero.setStyleSheet(
            f"background: {t['bg']}; color: {t['mute']}; font-size: {FS_SUB}px;"
        )
        self.hero.setVisible(True)
        self.title.setText("")
        self.title.setVisible(True)
        self.sub.setText("")
        self.stats.setText("")
        self.note.setVisible(False)
        self.meta.setText("")
        self.btn_launch.setVisible(False)
        self.btn_admin.setVisible(False)
        self.btn_more.setVisible(False)
        # 整块信息区一起隐藏，否则底部会留下一条空的深色横条
        self.info.setVisible(False)

    def set_game(self, g: Game) -> None:
        self.game = g
        t = current_theme()

        self.hero.setText("")
        self.hero.setStyleSheet(f"background: {t['bg']};")
        self.hero.setVisible(True)
        self.info.setVisible(True)
        self._build_hero(g)
        self._render_hero()
        self.update_info(g)

    def update_info(self, g: Game) -> None:
        """只刷新文字与按钮，不重绘大图（改名、收藏、启动次数等）。"""
        # 无封面时海报中央已经写了游戏名，信息区不再重复一遍，
        # 把标题行整行让出来，避免同一屏出现两次同名大字。
        has_cover = not self._hero.isNull()
        self.title.setText((g.alias or g.name) if has_cover else "")
        self.title.setVisible(has_cover)

        bits = []
        if g.alias and g.alias != g.name:
            bits.append(g.name)
        if g.missing:
            bits.append("路径失效")
        if g.tags:
            bits.append(" · ".join(g.tags))
        self.sub.setText("　·　".join(bits))

        stat_bits = []
        if g.launchCount:
            stat_bits.append(f"启动 {g.launchCount} 次")
        if g.lastLaunch:
            stat_bits.append(f"最后 {ago_text(g.lastLaunch)}")
        if g.favorite:
            stat_bits.append("★ 收藏")
        self.stats.setText("　·　".join(stat_bits))

        note = (g.note or "").strip()
        self.note.setText(note)
        self.note.setVisible(bool(note))

        meta_bits = []
        if g.path:
            meta_bits.append(f"路径　{g.path}")
        if g.saveDir:
            meta_bits.append(f"存档　{g.saveDir}")
        if g.addedAt:
            meta_bits.append("加入　" + time.strftime(
                "%Y-%m-%d", time.localtime(g.addedAt / 1000)))
        self.meta.setText("\n".join(meta_bits))

        self.btn_launch.setVisible(True)
        self.btn_launch.setText("重新定位启动文件" if g.missing else "启动游戏")
        self.btn_admin.setVisible(not g.missing and g.kind == "exe")
        self.btn_more.setVisible(True)

        # 信息区高度变了（标题/备注行显示或隐藏），大图区跟着变高变矮；
        # 等布局算完再按新尺寸重绘一次，避免大图与标签尺寸不一致。
        QTimer.singleShot(0, self._render_hero)

    def _build_hero(self, g: Game) -> None:
        """准备大图：只认真正的封面。

        判定规则：
          · 没有 cover → 无封面分支
          · cover 图很小（≤128px）→ 它其实是图标，走无封面分支，
            否则放大会糊成一片
        """
        cover = resolve_asset(g.cover)
        pm = QPixmap(cover) if cover else QPixmap()
        if not pm.isNull() and min(pm.width(), pm.height()) <= 128:
            # 小图 = 图标冒充封面，不当封面用
            pm = QPixmap()
        self._hero = pm
        self._hero_icon = QPixmap(resolve_asset(g.icon) or "")
        self._hero_name = g.alias or g.name

    def _render_hero(self) -> None:
        """大图：有封面时模糊背景 + 完整封面居中；无封面时渐变 + 图标。"""
        t = current_theme()
        w = max(self.hero.width(), 400)
        h = max(self.hero.height(), 280)
        # 用 hero 自身尺寸绘制，确保背景完全铺满（不留空隙）

        canvas = QPixmap(w, h)

        if self._hero.isNull():
            # 无封面：画一张「文字海报」，而不是放一块占位图。
            # 真实数据里有一半游戏没封面，右栏不能因此空成一块。
            # 做法：主题色渐变 + 超大游戏名当底纹 + 图标徽章，
            # 既填满整块区域，也一眼能看出是哪个游戏。
            icon = getattr(self, "_hero_icon", QPixmap())
            name = getattr(self, "_hero_name", "") or ""
            canvas.fill(QColor(t["bg"]))
            p = QPainter(canvas)
            p.setRenderHint(QPainter.SmoothPixmapTransform)

            # 1) 主题色渐变底：左上偏亮、右下压深
            grad = QLinearGradient(0, 0, w, h)
            c0 = QColor(t["accent"]); c0.setAlpha(62)
            c1 = QColor(t["panel"]); c1.setAlpha(0)
            c2 = QColor(t["bg"]); c2.setAlpha(235)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(0.42, c1)
            grad.setColorAt(1.0, c2)
            p.fillRect(0, 0, w, h, grad)

            self._draw_vignette(p, w, h, t)

            # 2) 居中标题卡：徽章 + 游戏名 + 提示，垂直方向整体居中。
            #    之前把大字压在底部、徽章悬在中线，两块内容各自为政，
            #    中间反而露出一段空；合成一张卡后整块区域是一个整体。
            box = min(int(h * 0.30), 150)
            name_h = max(34, int(box * 0.30))
            hint_h = 40
            gap1, gap2 = 18, 10
            group_h = box + gap1 + name_h + gap2 + hint_h
            by = (h - group_h) // 2
            bx = (w - box) // 2

            halo = QRadialGradient(w // 2, by + box // 2, box * 1.9)
            hc = QColor(t["accent"]); hc.setAlpha(46)
            hc2 = QColor(t["accent"]); hc2.setAlpha(0)
            halo.setColorAt(0.0, hc)
            halo.setColorAt(1.0, hc2)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawRect(bx - box, by - box, box * 3, box * 3)

            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRoundedRect(bx, by, box, box, 18, 18)
            p.setBrush(Qt.NoBrush)
            edge = QColor(t["line"]); edge.setAlpha(210)
            p.setPen(edge)
            p.drawRoundedRect(bx, by, box, box, 18, 18)
            p.setPen(Qt.NoPen)

            if icon and not icon.isNull():
                inner = int(box * 0.76)
                scaled = icon.scaled(inner, inner, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation)
                p.drawPixmap(bx + (box - scaled.width()) // 2,
                             by + (box - scaled.height()) // 2, scaled)
            else:
                p.setPen(QColor(t["mute"]))
                f3 = QFont("Microsoft YaHei UI", 10)
                p.setFont(f3)
                p.drawText(bx, by, box, box, Qt.AlignCenter, "无图标")
                p.setPen(Qt.NoPen)

            # 3) 游戏名：在徽章正下方，半透明大字，作为这块区域的标题
            ny = by + box + gap1
            if name:
                f = QFont("Microsoft YaHei UI")
                f.setBold(True)
                f.setPixelSize(name_h - 4)
                p.setFont(f)
                tc = QColor(t["text"])
                tc.setAlpha(215)
                p.setPen(tc)
                p.drawText(QRect(int(w * 0.06), ny, int(w * 0.88), name_h),
                           Qt.AlignHCenter | Qt.AlignVCenter,
                           QFontMetrics(f).elidedText(
                               name, Qt.ElideRight, int(w * 0.88)))

            # 4) 提示：浅色小字，说明这里为什么没有图
            p.setPen(QColor(t["mute"]))
            f2 = QFont("Microsoft YaHei UI", 10)
            p.setFont(f2)
            p.drawText(QRect(0, ny + name_h + gap2, w, hint_h),
                       Qt.AlignHCenter | Qt.AlignTop,
                       "暂无封面 · 右键游戏 → 从剪贴板粘贴封面")

            # 5) 最后铺底部渐变：压住下沿，和信息区自然衔接
            self._draw_bottom_fade(p, w, h, t, start=0.80)

            p.end()
            self.hero.setPixmap(canvas)
            return

        canvas.fill(QColor(t["bg"]))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        if not self._hero.isNull():
            ratio = self._hero.width() / max(1, self._hero.height())
            # 1) 打底：同一张图放大模糊铺满，保证任何比例下都不露底色
            bg = self._hero.scaled(w, h, Qt.KeepAspectRatioByExpanding,
                                   Qt.SmoothTransformation)
            bx = max(0, (bg.width() - w) // 2)
            by = max(0, (bg.height() - h) // 2)
            bg = self._blur(bg.copy(bx, by, w, h))
            p.setOpacity(0.55)
            p.drawPixmap(0, 0, bg)
            p.setOpacity(1.0)

            if ratio >= 1.2:
                # 2a) 横版（截图 / 宣传图）：直接裁切铺满整个大图区。
                #     留边框、居中、贴底都会让上方空出一条，怎么调都像"图上漂着"；
                #     铺满后底部渐变压进信息区，整块区域是连续的一张画。
                fg = self._hero.scaled(w, h, Qt.KeepAspectRatioByExpanding,
                                       Qt.SmoothTransformation)
                fx = max(0, (fg.width() - w) // 2)
                fy = max(0, (fg.height() - h) // 2)
                p.drawPixmap(0, 0, fg.copy(fx, fy, w, h))
                # 图片太亮时压暗一点，右侧统计和标题不至于被画面吃掉
                p.fillRect(0, 0, w, h, QColor(0, 0, 0, 40))
            else:
                # 2b) 竖版（海报封面）：完整保留，按高度摆满，
                #     两侧交给模糊底，像 Steam 的竖版海报位
                fg = self._hero.scaled(int(w * 0.92), int(h * 0.94),
                                       Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation)
                fx = (w - fg.width()) // 2
                fy = h - fg.height() - int(h * 0.03)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 110))
                p.drawRoundedRect(fx - 3, fy + 3, fg.width() + 6,
                                  fg.height() + 6, 5, 5)
                p.drawPixmap(fx, fy, fg)

            # 顶部压暗，让画面从顶栏自然淡入
            self._draw_vignette(p, w, h, t)
        else:
            p.setPen(QColor(t["mute"]))
            p.drawText(canvas.rect(), Qt.AlignCenter, "无封面")

        # 3) 底部渐变，与信息区衔接
        self._draw_bottom_fade(p, w, h, t)
        p.end()
        self.hero.setPixmap(canvas)

    @staticmethod
    def _draw_vignette(p: QPainter, w: int, h: int, t: dict) -> None:
        """顶部压暗：模糊背景从页面底色自然淡出，而不是硬边。"""
        stop = max(1, int(h * 0.42))
        top = QLinearGradient(0, 0, 0, stop)
        c0 = QColor(t["bg"])
        c0.setAlpha(225)
        c1 = QColor(t["bg"])
        c1.setAlpha(0)
        top.setColorAt(0.0, c0)
        top.setColorAt(1.0, c1)
        p.fillRect(0, 0, w, stop, top)

    @staticmethod
    def _draw_bottom_fade(p: QPainter, w: int, h: int, t: dict,
                          start: float = 0.5) -> None:
        """底部渐变：大图融进信息区底色，避免一条生硬的水平切线。"""
        grad = QLinearGradient(0, h * start, 0, h)
        c1 = QColor(t["panel"])
        c1.setAlpha(0)
        c2 = QColor(t["panel"])
        c2.setAlpha(255)
        grad.setColorAt(0.0, c1)
        grad.setColorAt(1.0, c2)
        p.fillRect(0, 0, w, h, grad)

    @staticmethod
    def _blur(pm: QPixmap, factor: int = 24) -> QPixmap:
        """轻量模糊：缩小再放大，比高斯模糊快得多。factor 越大越糊。"""
        w, h = pm.width(), pm.height()
        small = pm.scaled(max(1, w // factor), max(1, h // factor),
                          Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # resizeEvent 触发时子控件布局还没算完，hero.height() 还是旧值，
        # 直接重绘会画出尺寸不符的图（背景铺不满）。
        # 延到事件循环下一轮，此时布局已完成。
        if self.game:
            QTimer.singleShot(0, self._render_hero)

    def _emit_launch(self, admin: bool) -> None:
        if self.game:
            self.launchRequested.emit(self.game, admin)

    def _emit_more(self) -> None:
        if self.game:
            self.moreRequested.emit(self.game, self.btn_more.mapToGlobal(
                QPoint(0, self.btn_more.height())))
