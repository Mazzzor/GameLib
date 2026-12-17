"""主窗口：Steam 库风格的两栏布局。

布局：
    ┌──────────────────────────────────────────────┐
    │ 顶栏：游戏库 | 全部 最近 收藏 设置           │
    ├──────────────┬───────────────────────────────┤
    │ 左栏         │ 右栏                          │
    │ 搜索框       │  大图（封面铺满 + 底部渐变）   │
    │ 筛选下拉     │  标题 / 副标题 / 统计          │
    │ ─────────    │  [启动游戏][管理员][更多]      │
    │ 游戏列表     │                               │
    │  · 行        │                               │
    │  · 行        │                               │
    └──────────────┴───────────────────────────────┘
"""

from __future__ import annotations

import os
import time
import traceback

from PyQt5.QtCore import QPoint, Qt, QTimer
from PyQt5.QtGui import QKeySequence, QPixmap
from PyQt5.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMenu, QPushButton, QScrollArea, QShortcut,
    QSplitter, QVBoxLayout, QWidget,
)

from . import importer, launcher, privacy, updater
from .store import Game, copy_into, data_dir, log_line, store
from .ui import (
    AskPasswordDialog, BaseDialog, ConfirmDialog, DetailPanel, GameListRow,
    PasswordDialog, ScanDialog, SettingsPage,
    current_theme, set_theme_override, theme_css, toast,
)

TABS = [("all", "全部"), ("recent", "最近"), ("fav", "收藏"), ("settings", "设置")]

COVER_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")

SIDE_W = 248


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("游戏库-私人游戏库")
        self.resize(1180, 800)
        self.setMinimumSize(860, 560)
        self.setAcceptDrops(True)

        self.tab = "all"
        self.query = ""
        self.filter_kind = "all"
        self.in_privacy = False
        self.selected_id = ""
        self._lib_taps = 0
        self._tap_timer = QTimer(self)
        self._tap_timer.setSingleShot(True)
        self._tap_timer.timeout.connect(self._reset_taps)

        # 搜索防抖
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self.refresh_list)

        self._rows: list = []

        self._build_ui()
        self.apply_theme()
        self.refresh_list(check_paths=True)

        # 旧版本因 ctypes 句柄溢出没提取到图标的条目，启动后补一次。
        # 放到事件循环里做，不拖慢首屏显示。
        QTimer.singleShot(600, self._backfill_icons)

    def _backfill_icons(self) -> None:
        try:
            n = importer.backfill_icons()
        except Exception:
            log_line("backfill icons crash:", traceback.format_exc())
            return
        if n:
            self.refresh_list()

    # ================= 构建界面 =================

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_topbar())
        outer.addWidget(self._build_split(), 1)
        outer.addWidget(self._build_status())

        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)
        QShortcut(QKeySequence("Escape"), self, self._clear_search)

    def _build_topbar(self) -> QWidget:
        top = QWidget()
        top.setObjectName("barTop")
        top.setFixedHeight(52)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(20, 0, 16, 0)
        tl.setSpacing(0)

        self.brand = QLabel("游戏库")
        self.brand.setObjectName("brand")
        tl.addWidget(self.brand)
        tl.addSpacing(28)

        self.tab_btns: dict[str, QPushButton] = {}
        for key, label in TABS:
            b = QPushButton(label)
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, k=key: self.on_tab(k))
            tl.addWidget(b)
            self.tab_btns[key] = b

        tl.addStretch(1)

        self.privacy_badge = QPushButton("退出隐私空间")
        self.privacy_badge.setObjectName("primary")
        self.privacy_badge.setCursor(Qt.PointingHandCursor)
        self.privacy_badge.setVisible(False)
        self.privacy_badge.clicked.connect(self.exit_privacy)
        tl.addWidget(self.privacy_badge)

        return top

    def _build_split(self) -> QWidget:
        """左右两栏。"""
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setHandleWidth(0)
        self.splitter.setChildrenCollapsible(False)

        # ---- 左栏 ----
        side = QWidget()
        side.setObjectName("sidePanel")
        side.setMinimumWidth(240)
        side.setMaximumWidth(460)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)

        # 左栏顶部：搜索 + 筛选
        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(12, 12, 12, 10)
        hl.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索游戏")
        # 清除按钮会触发 Qt 图标资源首次加载（实测 18ms），
        # 延到窗口显示后再开，让首屏更快出来
        QTimer.singleShot(0, lambda: self.search.setClearButtonEnabled(True))
        self.search.textChanged.connect(self._on_search)
        hl.addWidget(self.search)

        row = QHBoxLayout()
        row.setSpacing(6)

        self.filter_box = QComboBox()
        for k, label in (("all", "全部"), ("exe", "可执行"), ("recent", "最近7天"),
                         ("fav", "仅收藏"), ("missing", "路径失效")):
            self.filter_box.addItem(label, k)
        self.filter_box.currentIndexChanged.connect(self._on_filter)
        row.addWidget(self.filter_box, 1)

        self.sort_box = QComboBox()
        for k, label in (("recent", "最近启动"), ("added", "最近添加"),
                         ("name", "名称"), ("count", "启动次数")):
            self.sort_box.addItem(label, k)
        self.sort_box.currentIndexChanged.connect(self._on_sort)
        row.addWidget(self.sort_box, 1)

        hl.addLayout(row)

        # 添加 / 扫描
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        add_btn = QPushButton("添加游戏")
        add_btn.setObjectName("primary")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self.do_add_files)
        row2.addWidget(add_btn, 1)

        scan_btn = QPushButton("扫描")
        scan_btn.setCursor(Qt.PointingHandCursor)
        scan_btn.setToolTip("扫描目录批量导入")
        scan_btn.clicked.connect(self.do_scan)
        row2.addWidget(scan_btn)

        refresh_btn = QPushButton("↻")
        refresh_btn.setFixedWidth(34)
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setToolTip("刷新列表并重新检测路径")
        refresh_btn.clicked.connect(self.do_refresh)
        row2.addWidget(refresh_btn)

        hl.addLayout(row2)
        sl.addWidget(head)

        # 列表
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.NoFrame)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # 左栏只有一种呈现：Steam 库那种一行一个游戏的紧凑列表
        self.list_host = QWidget()
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(6, 2, 6, 20)
        self.list_lay.setSpacing(1)
        self.list_lay.setAlignment(Qt.AlignTop)

        self.list_scroll.setWidget(self.list_host)
        sl.addWidget(self.list_scroll, 1)

        # 空状态
        # 空状态（不占布局空间，只在需要时覆盖在列表上）
        self.side_empty = QLabel("没有游戏", side)
        self.side_empty.setObjectName("mute")
        self.side_empty.setAlignment(Qt.AlignCenter)
        self.side_empty.setGeometry(0, 0, 0, 0)
        self.side_empty.setVisible(False)

        self.splitter.addWidget(side)

        # ---- 右栏 ----
        self.right = QWidget()
        rl = QVBoxLayout(self.right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        self.detail = DetailPanel()
        self.detail.launchRequested.connect(self._on_detail_launch)
        self.detail.moreRequested.connect(self.show_menu_at)
        rl.addWidget(self.detail)

        # 设置页延迟创建：启动时看不到它，先不构建，省下构建开销
        self._settings_page = None
        self._settings_host = QWidget()
        self._settings_host.setVisible(False)
        self._settings_layout = QVBoxLayout(self._settings_host)
        self._settings_layout.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self._settings_host)

        self.splitter.addWidget(self.right)
        self.splitter.setSizes([SIDE_W, 880])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        return self.splitter

    @property
    def settings_page(self):
        """懒加载设置页：首次访问才构建。

        启动时用户看不到设置页，先构建它纯属浪费。
        实测能省约 15ms 启动时间。
        """
        if self._settings_page is None:
            self._settings_page = SettingsPage(self)
            self._settings_layout.addWidget(self._settings_page)
            self._settings_page.setVisible(False)
        return self._settings_page

    def _build_status(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(26)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(20, 0, 20, 0)
        self.status = QLabel("")
        self.status.setObjectName("mute")
        bl.addWidget(self.status)
        bl.addStretch(1)
        self.status_right = QLabel(f"v{updater.APP_VERSION}")
        self.status_right.setObjectName("mute")
        bl.addWidget(self.status_right)
        return bar

    # ================= 主题 =================

    def apply_theme(self) -> None:
        name = "privacy" if self.in_privacy else store.settings.get("theme", "blue")
        # 自绘控件（详情面板、卡片、缩略图缓存）用 current_theme() 取色，
        # 这里把当前生效的主题同步过去，隐私空间才不会一半紫一半蓝。
        set_theme_override("privacy" if self.in_privacy else None)
        self.setStyleSheet(theme_css(name))
        # 详情面板的背景色是内联的，换主题要重建
        if self.detail.game:
            self.detail.set_game(self.detail.game)

    def set_theme(self, key: str) -> None:
        store.settings["theme"] = key
        store.save()
        self.apply_theme()
        self.settings_page.refresh()
        self.refresh_list()
        toast(self, "已切换主题")

    # ================= 交互 =================

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _clear_search(self) -> None:
        if self.search.text():
            self.search.clear()
        self.query = ""

    def on_tab(self, key: str) -> None:
        # 隐私空间内：点「全部」只是刷新列表，不参与三击计数。
        # 否则连点三次会误退出隐私空间，再点三次又弹密码框。
        if self.in_privacy:
            if key == "all":
                self.refresh_list()
            return

        if key == "all":
            self._count_tap()

        self.tab = key
        self.refresh_list()

    def _count_tap(self) -> None:
        # 已在隐私空间时不该计数（双保险）
        if self.in_privacy:
            return
        self._lib_taps += 1
        self._tap_timer.start(650)
        if self._lib_taps >= 3:
            self._reset_taps()
            self.enter_privacy()

    def _reset_taps(self) -> None:
        """清零计数并停掉定时器。

        必须 stop()：三击成功时若只清计数不停表，
        上一轮遗留的 singleShot 会在下一轮中途触发，
        把刚累积的点击次数清零，导致"退出后无法再次三击进入"。
        """
        self._tap_timer.stop()
        self._lib_taps = 0

    def _on_search(self, text: str) -> None:
        # 防抖：连续输入时只在停顿后刷新一次。
        # 每敲一个字都重建列表会让输入明显发卡（实测 12ms/次）。
        self.query = text.strip()
        self._search_timer.start(120)

    def _on_filter(self, idx: int) -> None:
        self.filter_kind = self.filter_box.itemData(idx) or "all"
        self.refresh_list()

    def _on_sort(self, idx: int) -> None:
        store.settings["sort"] = self.sort_box.itemData(idx) or "recent"
        store.save()
        self.refresh_list()

    # ================= 列表 =================

    def _current_games(self) -> list[Game]:
        games = store.private_games() if self.in_privacy else store.visible_games()

        if not self.in_privacy:
            if self.tab == "recent":
                games = [g for g in games if g.lastLaunch]
            elif self.tab == "fav":
                games = [g for g in games if g.favorite]

            if self.filter_kind == "exe":
                games = [g for g in games if g.kind == "exe"]
            elif self.filter_kind == "recent":
                cut = time.time() * 1000 - 7 * 86400 * 1000
                games = [g for g in games if g.lastLaunch and g.lastLaunch >= cut]
            elif self.filter_kind == "fav":
                games = [g for g in games if g.favorite]
            elif self.filter_kind == "missing":
                games = [g for g in games if g.missing]

        q = self.query.lower()
        if q:
            games = [
                g for g in games
                if q in (
                    f"{g.name} {g.alias} {g.note} {g.path} {' '.join(g.tags or [])}"
                ).lower()
            ]

        key = store.settings.get("sort", "recent")
        if key == "recent":
            games.sort(key=lambda g: -(g.lastLaunch or g.addedAt or 0))
        elif key == "added":
            games.sort(key=lambda g: -(g.addedAt or 0))
        elif key == "name":
            games.sort(key=lambda g: (g.name or "").lower())
        elif key == "count":
            games.sort(key=lambda g: -(g.launchCount or 0))

        return games

    def _clear_rows(self) -> None:
        lay = self.list_lay
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget() if item else None
            if w:
                w.setParent(None)
                w.deleteLater()
        self._rows.clear()

    def refresh_list(self, check_paths: bool = False) -> None:
        # 路径检测有文件系统开销，只在必要时做（启动、手动刷新、启动失败后）
        if check_paths:
            store.refresh_missing()

        # 标签选中
        for k, b in self.tab_btns.items():
            b.setChecked(k == self.tab and not self.in_privacy)

        self.sort_box.blockSignals(True)
        idx = self.sort_box.findData(store.settings.get("sort", "recent"))
        self.sort_box.setCurrentIndex(idx if idx >= 0 else 0)
        self.sort_box.blockSignals(False)

        self.brand.setText("游戏库 · 隐私空间" if self.in_privacy else "游戏库")
        self.privacy_badge.setVisible(self.in_privacy)

        # 隐私空间里标签页无效（on_tab 会直接返回），隐藏掉避免误点
        for b in self.tab_btns.values():
            b.setVisible(not self.in_privacy)

        is_settings = self.tab == "settings" and not self.in_privacy

        # 设置页占满右栏，左栏隐藏
        self.splitter.widget(0).setVisible(not is_settings)
        self.detail.setVisible(not is_settings)
        # 只有真的要显示设置页时才实例化它
        if is_settings:
            self._settings_host.setVisible(True)
            self.settings_page.setVisible(True)
            self.settings_page.refresh()
            self.status.setText(f"{len(store.visible_games())} 个游戏")
            return
        else:
            self._settings_host.setVisible(False)
            if self._settings_page is not None:
                self._settings_page.setVisible(False)

        games = self._current_games()
        total = len(store.private_games()) if self.in_privacy else len(store.visible_games())

        if self.in_privacy:
            self.status.setText(f"隐私空间 · {len(games)} 个游戏")
        elif self.tab == "fav" or self.filter_kind != "all" or self.query:
            self.status.setText(f"{len(games)} / {total} 个游戏")
        else:
            self.status.setText(f"{total} 个游戏")

        if not games:
            self._clear_rows()
            self.side_empty.setVisible(True)
            self._place_side_empty()
            if self.in_privacy:
                self.side_empty.setText("隐私空间是空的\n右键游戏可加入")
            elif total:
                self.side_empty.setText("没有匹配的游戏")
            else:
                self.side_empty.setText("还没有游戏\n拖文件进来或点「添加游戏」")
            self.detail.show_empty()
            return

        self.side_empty.setVisible(False)

        # 选中项：保持原选中，否则选第一个
        ids = [g.id for g in games]
        if self.selected_id not in ids:
            self.selected_id = games[0].id

        # 行复用：数量够就只更新内容，不销毁重建（省掉大量控件创建开销）
        reuse = min(len(self._rows), len(games))
        for i in range(reuse):
            self._rows[i].set_game(games[i])
        # 多余的行删掉
        while len(self._rows) > len(games):
            row = self._rows.pop()
            row.setParent(None)
            row.deleteLater()
        # 不够的行补上
        for i in range(reuse, len(games)):
            row = GameListRow(games[i])
            row.clicked.connect(self._on_row_click)
            # 列表行双击直接启动（单击只切换详情）
            row.doubleClicked.connect(lambda g: self.launch_game(g))
            row.contextRequested.connect(self.show_menu_at)
            self.list_lay.addWidget(row)
            self._rows.append(row)

        # 右栏：始终与选中项同步；选中项失效时回落到第一个
        sel = next((g for g in games if g.id == self.selected_id), None)
        if sel is None:
            sel = games[0]
            self.selected_id = sel.id

        # 行的高亮每次刷新都要重设：行会被复用来显示别的游戏，
        # 排序/筛选一变，原来的高亮就落到了错误的行上
        for row in self._rows:
            row.set_selected(row.game.id == sel.id)

        # 右栏只在选中项变化时重建，避免每次刷新都重绘大图（占总耗时 80%+）。
        # 同一对象但内容变了（改名/收藏/启动统计）时只刷新文字，不重绘大图。
        if self.detail.game is not sel:
            self.detail.set_game(sel)
        else:
            self.detail.update_info(sel)

    def _place_side_empty(self) -> None:
        """空状态提示覆盖在列表区中央。"""
        if not hasattr(self, "side_empty"):
            return
        host = self.list_scroll
        self.side_empty.setGeometry(
            0, host.y() + host.height() // 2 - 30,
            host.width(), 60,
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not getattr(self, "_geo_done", False):
            return          # 恢复位置前的初始化阶段不记尺寸
        self._save_geometry()
        if self.side_empty.isVisible():
            self._place_side_empty()

    def _on_row_click(self, g: Game) -> None:
        self.selected_id = g.id
        for row in self._rows:
            row.set_selected(row.game.id == g.id)
        self.detail.set_game(g)

    # ================= 右键菜单 =================

    def show_menu_at(self, g: Game, global_pos: QPoint) -> None:
        m = QMenu(self)

        if g.missing:
            m.addAction("重新定位启动文件…", lambda: self.do_relink(g))
        else:
            m.addAction("启动游戏", lambda: self.launch_game(g))
            a = m.addAction("以管理员身份启动", lambda: self.launch_game(g, True))
            a.setEnabled(g.kind == "exe")

        m.addSeparator()
        m.addAction("编辑信息…", lambda: self.do_edit(g))
        a = m.addAction("打开游戏位置", lambda: launcher.reveal(g.path))
        a.setEnabled(not g.missing)
        m.addAction("打开存档目录", lambda: self.do_open_save(g))
        m.addAction("复制启动路径", lambda: self._copy_path(g))

        m.addSeparator()
        a = m.addAction("从剪贴板粘贴封面", lambda: self.do_clip_cover(g))
        a.setEnabled(self._clipboard_cover() is not None)
        m.addAction("选择封面图片", lambda: self.do_pick_cover(g))
        a = m.addAction("删除封面", lambda: self.do_clear_cover(g))
        a.setEnabled(bool(g.cover))

        m.addSeparator()
        m.addAction("取消收藏" if g.favorite else "加入收藏", lambda: self.do_toggle_fav(g))
        m.addAction("移出隐私空间" if g.private else "加入隐私空间",
                    lambda: self.do_toggle_private(g))
        m.addSeparator()
        m.addAction("从库中移除", lambda: self.do_remove(g))

        m.exec_(global_pos)

    def _copy_path(self, g: Game) -> None:
        QApplication.clipboard().setText(g.path or "")
        toast(self, "路径已复制", "ok")

    # ================= 操作 =================

    def open_data_dir(self) -> None:
        if not launcher.open_path(str(data_dir())):
            toast(self, "打不开数据目录", "err")

    def _on_detail_launch(self, g: Game, admin: bool) -> None:
        if g.missing:
            self.do_relink(g)
        else:
            self.launch_game(g, admin)

    def launch_game(self, g: Game, force_admin: bool = False) -> None:
        try:
            ok, msg = launcher.launch(g, force_admin)
        except Exception as e:
            log_line("launch crash:", traceback.format_exc())
            toast(self, f"启动异常：{e}", "err", 3500)
            self.refresh_list(check_paths=True)
            return
        if ok:
            toast(self, f"已启动 {g.alias or g.name}", "ok", 1600)
            self.refresh_list()
        else:
            toast(self, msg, "err", 4000)
            # 启动失败常常是路径失效，重新检测一遍让卡片标红
            self.refresh_list(check_paths=True)

    def do_toggle_fav(self, g: Game) -> None:
        on = not g.favorite
        store.update(g.id, favorite=on)
        toast(self, "已加入收藏" if on else "已取消收藏", "ok", 1500)
        self.refresh_list()

    def do_toggle_private(self, g: Game) -> None:
        on = not g.private
        ok, msg = privacy.set_private(g.id, on)
        if not ok:
            toast(self, msg, "err")
            return
        toast(self, "已加入隐私空间" if on else "已移出隐私空间", "ok", 1800)
        self.refresh_list()

    def do_remove(self, g: Game) -> None:
        if not ConfirmDialog.ask(
            self, "移除条目",
            f"从库中移除「{g.alias or g.name}」？\n\n游戏文件不会被删除，只是从列表里去掉。",
            "移除", danger=True,
        ):
            return
        store.remove(g.id, drop_cover=True)
        if self.selected_id == g.id:
            self.selected_id = ""
        toast(self, "已移除", "ok", 1500)
        self.refresh_list()

    def do_edit(self, g: Game) -> None:
        old_path = g.path
        dlg = EditDialog(g, self)
        if dlg.exec_():
            # 路径改了就重新判定失效状态，否则改错的路径仍显示为正常
            new_path = g.path or ""
            if new_path != old_path:
                missing = bool(new_path) and not os.path.exists(new_path)
                store.update(g.id, missing=missing)
            store.save()
            toast(self, "已保存", "ok", 1500)
            self.refresh_list()

    def do_relink(self, g: Game) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择启动文件", g.dir or "",
            "程序 (*.exe *.bat *.cmd);;所有文件 (*.*)",
        )
        if not path:
            return
        kind = "exe" if path.lower().endswith(".exe") else "bat"
        store.update(g.id, path=path, dir=os.path.dirname(path),
                     kind=kind, missing=False)
        toast(self, "已重新定位", "ok")
        self.refresh_list()

    def do_open_save(self, g: Game) -> None:
        if g.saveDir and os.path.isdir(g.saveDir):
            launcher.open_path(g.saveDir)
            return
        guess = importer.guess_save_dir(g.name)
        if guess:
            store.update(g.id, saveDir=guess)
            launcher.open_path(guess)
            toast(self, "已打开存档目录", "ok")
            return
        d = QFileDialog.getExistingDirectory(self, "选择存档目录")
        if d:
            store.update(g.id, saveDir=d)
            launcher.open_path(d)
            toast(self, "已设置存档目录", "ok")

    def _clipboard_cover(self) -> "QPixmap | None":
        """剪贴板里的图片；没有图片时返回 None。

        支持两种情况：
          · 从网页/看图工具复制的位图（剪贴板里是 image/*）
          · 在资源管理器里复制的图片文件（剪贴板里是文件 URL）
        """
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is not None:
            if md.hasUrls():
                for u in md.urls():
                    if not u.isLocalFile():
                        continue
                    p = u.toLocalFile()
                    if os.path.isfile(p) and p.lower().endswith(COVER_EXTS):
                        pm = QPixmap(p)
                        if not pm.isNull():
                            return pm
            if md.hasImage():
                pm = cb.pixmap()
                if not pm.isNull():
                    return pm
        return None

    def do_clip_cover(self, g: Game) -> None:
        pm = self._clipboard_cover()
        if pm is None:
            toast(self, "剪贴板里没有图片", "err")
            return
        # 封面最多存 1600px 宽，避免超大截图把数据目录撑大
        if pm.width() > 1600:
            pm = pm.scaledToWidth(1600, Qt.SmoothTransformation)
        rel = f"covers/{g.id}.png"
        dst = data_dir() / rel
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not pm.save(str(dst), "PNG"):
                raise OSError("保存失败")
        except Exception as e:
            log_line("clip cover failed:", e)
            toast(self, f"封面保存失败：{e}", "err")
            return
        old = g.cover
        store.update(g.id, cover=rel)
        # 旧封面扩展名不同（jpg/webp）时删掉，避免残留
        if old and old != rel:
            p = data_dir() / old
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        toast(self, "封面已更新", "ok")
        self._after_cover_change()

    def _after_cover_change(self) -> None:
        """封面变了：列表刷新后强制重绘右栏大图。

        refresh_list 对同一对象只调 update_info（不重绘大图），
        所以换封面必须显式重建一次，否则右栏还是旧图。
        """
        self.refresh_list()
        if self.detail.game is not None:
            self.detail.set_game(self.detail.game)

    def do_pick_cover(self, g: Game) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择封面图片", g.dir or "",
            "图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)",
        )
        if not path:
            return
        rel = copy_into(path, "covers", g.id)
        if rel:
            store.update(g.id, cover=rel)
            toast(self, "封面已更新", "ok")
            self._after_cover_change()

    def do_clear_cover(self, g: Game) -> None:
        old = g.cover
        store.update(g.id, cover="")
        if old:
            p = data_dir() / old
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        toast(self, "封面已删除", "ok", 1500)
        self._after_cover_change()

    # ================= 添加 / 扫描 =================

    def do_refresh(self) -> None:
        changed = store.refresh_missing()
        self.refresh_list()
        if changed:
            miss = sum(1 for g in store.visible_games() if g.missing)
            toast(self, f"已刷新，{miss} 个条目路径失效", "info")
        else:
            toast(self, "已刷新", "ok", 1400)

    def do_add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择游戏文件", "",
            "程序 (*.exe *.bat *.cmd *.lnk);;所有文件 (*.*)",
        )
        if paths:
            self._import_and_refresh(paths)

    def do_scan(self) -> None:
        root = QFileDialog.getExistingDirectory(self, "选择要扫描的根目录")
        if not root:
            return
        self.status.setText("正在扫描…")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            hits = importer.scan_dirs(root, max_depth=4)
        except Exception:
            log_line("scan crash:", traceback.format_exc())
            hits = []
        finally:
            QApplication.restoreOverrideCursor()

        if not hits:
            toast(self, "这个目录下没找到游戏", "err")
            self.refresh_list()
            return

        dlg = ScanDialog(self, hits)
        if dlg.exec_():
            added = importer.import_scan_hits(dlg.chosen())
            toast(self, f"新增 {len(added)} 个游戏", "ok", 2000)
        self.refresh_list()

    def _import_and_refresh(self, paths: list[str]) -> None:
        try:
            added = importer.import_paths(paths)
        except Exception:
            log_line("import crash:", traceback.format_exc())
            toast(self, "导入出错，详情见日志", "err", 3500)
            return
        if added:
            self.selected_id = added[0].id
            toast(self, f"新增 {len(added)} 个游戏", "ok", 2000)
        else:
            toast(self, "这些已经在库里了", "info", 1800)
        self.refresh_list()

    def do_prune(self) -> None:
        miss = [g for g in store.visible_games() if g.missing]
        if not miss:
            toast(self, "没有失效条目", "ok")
            return
        if not ConfirmDialog.ask(
            self, "清理失效条目",
            f"发现 {len(miss)} 个失效条目，全部从列表移除？\n\n游戏文件不会被删除。",
            f"移除 {len(miss)} 个", danger=True,
        ):
            return
        for g in miss:
            store.remove(g.id)
        toast(self, f"已清理 {len(miss)} 个", "ok")
        self.refresh_list()

    def do_clear_all(self) -> None:
        n = len(store.visible_games())
        if n == 0:
            toast(self, "库里没有条目", "info")
            return
        if not ConfirmDialog.ask(
            self, "清空游戏库",
            f"移除全部 {n} 个条目？\n\n游戏文件不会被删除，但封面和图标会被清理。",
            "清空", danger=True,
        ):
            return
        for g in store.visible_games():
            store.remove(g.id)
        self.selected_id = ""
        toast(self, f"已清空 {n} 个条目", "ok")
        self.refresh_list()

    # ================= 隐私空间 =================

    def enter_privacy(self) -> None:
        if privacy.has_password():
            dlg = AskPasswordDialog(self)
            if not dlg.exec_():
                return
            if not privacy.verify(dlg.password()):
                toast(self, "密码不正确", "err")
                return

        self.in_privacy = True
        self.tab = "all"
        self.query = ""
        self.selected_id = ""
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.apply_theme()
        self.refresh_list()
        toast(self, "已进入隐私空间", "ok", 1800)

    def exit_privacy(self) -> None:
        self.in_privacy = False
        self.tab = "all"
        self.selected_id = ""
        self.apply_theme()
        self.refresh_list()
        toast(self, "已退出隐私空间", "info", 1500)

    def do_set_privacy_password(self) -> None:
        dlg = PasswordDialog(self, privacy.has_password())
        if not dlg.exec_():
            return
        pwd = dlg.password()
        ok, msg = privacy.set_password(pwd)
        if not ok:
            toast(self, msg, "err")
            return
        toast(self, "密码已设置" if pwd else "密码已取消", "ok")
        self.settings_page.refresh()

    def do_reset_privacy(self) -> None:
        if not privacy.enabled():
            toast(self, "隐私空间还没启用", "info")
            return
        if not ConfirmDialog.ask(
            self, "重置隐私空间",
            "把所有条目移出隐私空间并清除密码？\n\n游戏文件不会被删除。",
            "重置", danger=True,
        ):
            return
        n = privacy.reset()
        if self.in_privacy:
            self.in_privacy = False
            self.apply_theme()
        toast(self, f"已移出 {n} 个条目", "ok")
        self.settings_page.refresh()
        self.refresh_list()

    # ================= 在线升级 =================

    def do_check_update(self) -> None:
        self.settings_page.update_label.setText("正在检查…")
        self.settings_page.update_btn.setEnabled(False)
        QApplication.processEvents()

        try:
            r = updater.check()
        except Exception:
            log_line("update check crash:", traceback.format_exc())
            r = {"ok": False, "msg": "检查过程出错"}
        finally:
            self.settings_page.update_btn.setEnabled(True)

        if not r["ok"]:
            self.settings_page.update_label.setText("检查失败：" + r.get("msg", ""))
            toast(self, "检查失败：" + r.get("msg", ""), "err", 3500)
            return

        if not r["newer"]:
            self.settings_page.update_label.setText(f"已是最新版 v{r['current']}")
            toast(self, f"已是最新版 v{r['current']}", "ok")
            return

        self.settings_page.update_label.setText(
            f"发现新版本 v{r['latest']}（当前 v{r['current']}）"
        )
        mb = f"{r['size'] / 1048576:.1f} MB" if r["size"] else "未知大小"
        msg = (
            f"当前版本：v{r['current']}\n"
            f"新版本：v{r['latest']}\n"
            f"文件大小：{mb}\n\n"
            f"{(r['notes'] or '（该版本没有更新说明）')[:700]}\n\n"
            "下载并替换？程序会自动重启。"
        )
        if not ConfirmDialog.ask(self, "发现新版本", msg, "立即升级"):
            return

        self.status.setText("正在下载新版本…")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok, m = updater.apply(r["url"], self._before_quit)
        except Exception:
            log_line("update apply crash:", traceback.format_exc())
            ok, m = False, "下载过程出错，详情见日志"
        finally:
            QApplication.restoreOverrideCursor()

        if ok:
            toast(self, "正在替换并重启…", "ok", 3000)
            QTimer.singleShot(400, QApplication.quit)
        else:
            toast(self, m, "err", 4000)
            self.status.setText("")

    def _before_quit(self) -> None:
        store.save()

    def closeEvent(self, e):
        """关闭主窗口 = 退出程序。存盘后显式退出，不依赖 lastWindowClosed。"""
        try:
            store.save()
        except Exception:
            log_line("save on close failed:", traceback.format_exc())
        log_line("window closed by user")
        e.accept()
        QApplication.quit()

    # ---------- 窗口位置记忆 ----------

    def _save_geometry(self) -> None:
        if self.isMaximized() or self.isFullScreen():
            # 只记最大化前的还原尺寸，下次启动仍是最大化
            store.settings["maximized"] = True
            return
        store.settings.pop("maximized", None)
        r = self.geometry()
        store.settings["bounds"] = {
            "x": r.x(), "y": r.y(), "width": r.width(), "height": r.height(),
        }

    def _restore_geometry(self) -> None:
        """恢复上次的窗口位置，并保证窗口落在某块屏幕可见范围内。"""
        b = store.settings.get("bounds") or {}
        try:
            x, y = int(b["x"]), int(b["y"])
            w, h = int(b["width"]), int(b["height"])
        except Exception:
            return
        if w < 400 or h < 300:
            return
        screen = QApplication.desktop().availableGeometry(
            QPoint(x + w // 2, y + h // 2))
        if not screen.intersects(self.frameGeometry()):
            # 上次所在的显示器已经拔掉了，回到主屏默认位置
            return
        self.setGeometry(x, y, w, h)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_geo_done", False):
            self._geo_done = True
            self._restore_geometry()
            if store.settings.get("maximized"):
                self.showMaximized()

    def moveEvent(self, e):
        super().moveEvent(e)
        if getattr(self, "_geo_done", False):
            self._save_geometry()

    # ================= 拖放 =================

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        if paths:
            self._import_and_refresh(paths)
        e.acceptProposedAction()


# ================= 编辑对话框 =================

class EditDialog(BaseDialog):
    def __init__(self, game: Game, parent=None):
        super().__init__(parent, "编辑信息", 480)
        self.game = game

        self.f_name = self.add_field("名称", game.name)
        self.f_alias = self.add_field("译名 / 别名", game.alias)
        self.f_path = self.add_field("启动路径", game.path)
        self.f_args = self.add_field("启动参数", game.args, placeholder="留空表示无参数")
        self.f_tags = self.add_field("标签（逗号分隔）", ", ".join(game.tags or []))
        self.f_note = self.add_field("备注", game.note)

        from PyQt5.QtWidgets import QCheckBox
        row = QHBoxLayout()
        row.setSpacing(16)
        self.f_fav = QCheckBox("收藏")
        self.f_fav.setChecked(game.favorite)
        row.addWidget(self.f_fav)
        self.f_admin = QCheckBox("默认以管理员身份启动")
        self.f_admin.setChecked(game.admin)
        row.addWidget(self.f_admin)
        row.addStretch(1)
        self.body_lay.addLayout(row)

        self.add_button("取消", "", self.reject)
        self.add_button("保存", "primary", self._save)
        self.resize(480, self.sizeHint().height())

    def _save(self) -> None:
        tags = [t.strip() for t in self.f_tags.text().split(",") if t.strip()]
        store.update(
            self.game.id,
            name=self.f_name.text().strip(),
            alias=self.f_alias.text().strip(),
            path=self.f_path.text().strip(),
            args=self.f_args.text().strip(),
            tags=tags,
            note=self.f_note.text().strip(),
            favorite=self.f_fav.isChecked(),
            admin=self.f_admin.isChecked(),
        )
        self.accept()
