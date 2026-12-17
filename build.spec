# -*- mode: python ; coding: utf-8 -*-
"""精简打包配置。

体积主要来自 PyQt5 里用不到的部分：
  · opengl32sw.dll  20MB  软件 OpenGL，有显卡时用不到
  · Qt5Quick/Qml    约 12MB  QML 引擎，本项目全用 QWidget
  · Qt5Designer     4.3MB  Designer 插件
  · Qt5Sql/Location/Network  数据库/定位/网络，本项目不需要
  · 各类 plugins（sqldrivers、imageformats 里少用的格式等）

保留必需：
  · Qt5Core / Qt5Gui / Qt5Widgets
  · platforms/qwindows.dll（窗口平台插件，必需）
  · styles/qwindowsvistastyle.dll（原生控件样式）
  · imageformats 里的 png/jpeg/gif/bmp/webp（封面要用）
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# ---- 排除的 Qt 模块（Python 侧）----
EXCLUDED_QT = [
    "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtQuickWidgets",
    "PyQt5.QtMultimedia", "PyQt5.QtMultimediaWidgets",
    "PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngineCore", "PyQt5.QtWebEngine",
    "PyQt5.QtBluetooth", "PyQt5.QtNfc", "PyQt5.QtPositioning",
    "PyQt5.QtLocation", "PyQt5.QtSensors", "PyQt5.QtSerialPort",
    "PyQt5.QtSql", "PyQt5.QtTest", "PyQt5.QtDesigner", "PyQt5.QtHelp",
    "PyQt5.QtOpenGL", "PyQt5.QtPrintSupport", "PyQt5.QtSvg",
    "PyQt5.QtXml", "PyQt5.QtXmlPatterns", "PyQt5.QtDBus",
    "PyQt5.QtNetwork", "PyQt5.QtWebSockets", "PyQt5.QtWebChannel",
]

# ---- 排除的第三方库（本项目没用到）----
EXCLUDED_LIBS = [
    "tkinter", "unittest", "pydoc", "doctest", "test", "distutils",
    "setuptools", "pip", "wheel", "pkg_resources",
    "numpy", "scipy", "pandas", "matplotlib", "IPython", "notebook",
    "sqlite3", "curses", "readline", "asyncio",
    "concurrent", "xmlrpc", "ftplib", "smtplib", "telnetlib",
    # 注意：email / http / ssl / socket 是 urllib.request 的依赖，
    # 检查更新功能要用，不能排除
    # Pillow 已完全移除（图标 PNG 编码改用标准库 struct+zlib）
    "PIL", "PIL.Image", "PIL.ImageQt", "PIL.ImageTk", "PIL.ImageShow",
]


def _filter_qt_binaries(binaries):
    """剔除 Qt5/bin 下用不到的 DLL。"""
    DROP = (
        "opengl32sw", "d3dcompiler_47",           # 软件渲染
        "qt5quick", "qt5qml", "qt5quick3d",       # QML
        "qt5designer", "qt5help",                 # Designer
        "qt5sql", "qt5location", "qt5positioning",
        "qt5sensors", "qt5serialport", "qt5bluetooth", "qt5nfc",
        "qt5multimedia", "qt5webengine", "qt5websockets",
        "qt5webchannel", "qt5xmlpatterns", "qt5xml",
        "qt5svg", "qt5test", "qt5opengl",
        "libeay32", "ssleay32", "libcrypto", "libssl",
        "qt5network",
    )
    kept = []
    for dest, src, kind in binaries:
        low = src.lower().replace("\\", "/")
        name = os.path.basename(low)
        if "qt5/bin" in low or "qt5\\bin" in src.lower():
            if any(d in name for d in DROP):
                continue
        kept.append((dest, src, kind))
    return kept


def _filter_qt_plugins(datas):
    """剔除用不到的 Qt 插件目录。"""
    DROP_DIRS = (
        "sqldrivers", "designer", "qmltooling", "qml",
        "assetimporters", "sceneparsers", "geometryloaders",
        "position", "sensors", "serialport", "canbus",
        "bearer", "audio", "mediaservice", "playlistformats",
        "webview", "renderers", "virtualkeyboard", "texttospeech",
        "printsupport", "imageformats/qtiff", "imageformats/qicns",
        "imageformats/qwbmp", "imageformats/qtga", "imageformats/qsvg",
        "imageformats/qpdf", "imageformats/qdds",
    )
    kept = []
    for dest, src, kind in datas:
        low = src.lower().replace("\\", "/")
        if any(d in low for d in DROP_DIRS):
            continue
        kept.append((dest, src, kind))
    return kept


a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_QT + EXCLUDED_LIBS,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# 精简 Qt 资源
a.binaries = _filter_qt_binaries(a.binaries)
a.datas = _filter_qt_plugins(a.datas)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="游戏库-私人游戏库",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="app.ico",
)
