"""启动游戏 + 提取 exe 图标（Windows）。"""

from __future__ import annotations

import ctypes
import os
import shlex
import struct
import subprocess
import sys
import time
import zlib
from ctypes import wintypes

from .store import Game, icons_dir, log_line, store

IS_WINDOWS = sys.platform == "win32"

CREATE_NEW_CONSOLE = 0x00000010
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


# ---------------- 图标提取 ----------------

if IS_WINDOWS:
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    SHGFI_ICON = 0x000000100
    SHGFI_LARGEICON = 0x000000000

    class SHFILEINFO(ctypes.Structure):
        _fields_ = [
            ("hIcon", wintypes.HICON),
            ("iIcon", ctypes.c_int),
            ("dwAttributes", wintypes.DWORD),
            ("szDisplayName", ctypes.c_wchar * 260),
            ("szTypeName", ctypes.c_wchar * 80),
        ]

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    class BITMAP(ctypes.Structure):
        _fields_ = [
            ("bmType", wintypes.LONG),
            ("bmWidth", wintypes.LONG),
            ("bmHeight", wintypes.LONG),
            ("bmWidthBytes", wintypes.LONG),
            ("bmPlanes", wintypes.WORD),
            ("bmBitsPixel", wintypes.WORD),
            ("bmBits", ctypes.c_void_p),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    # 必须显式声明参数类型与返回类型：
    # ctypes 默认把整数按 32 位 int 传，而 64 位进程里的 HICON / HBITMAP / HDC
    # 是 64 位句柄，高位为 1 时会抛
    #   ArgumentError: argument 1: OverflowError: int too long to convert
    # 图标提取就整个失败（表现为新加入的游戏没有图标）。
    _shell32.SHGetFileInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(SHFILEINFO),
        wintypes.UINT, wintypes.UINT,
    ]
    _shell32.SHGetFileInfoW.restype = ctypes.c_void_p

    _user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
    _user32.GetIconInfo.restype = wintypes.BOOL
    _user32.DestroyIcon.argtypes = [wintypes.HICON]
    _user32.DestroyIcon.restype = wintypes.BOOL
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.ReleaseDC.restype = ctypes.c_int

    _gdi32.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p]
    _gdi32.GetObjectW.restype = ctypes.c_int
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _gdi32.DeleteDC.restype = wintypes.BOOL
    _gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    _gdi32.DeleteObject.restype = wintypes.BOOL
    _gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HANDLE, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
    ]
    _gdi32.GetDIBits.restype = ctypes.c_int

    def _hicon_to_png(hicon: int, dst: str) -> bool:
        """把 HICON 转成 PNG 存盘。"""
        info = ICONINFO()
        if not _user32.GetIconInfo(hicon, ctypes.byref(info)):
            return False
        try:
            src = info.hbmColor or info.hbmMask
            if not src:
                return False
            bm = BITMAP()
            if not _gdi32.GetObjectW(src, ctypes.sizeof(bm), ctypes.byref(bm)):
                return False
            w, h = bm.bmWidth, bm.bmHeight
            if w <= 0 or h <= 0:
                return False

            hdc = _user32.GetDC(0)
            mem = _gdi32.CreateCompatibleDC(hdc)
            try:
                bmi = BITMAPINFO()
                bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.bmiHeader.biWidth = w
                bmi.bmiHeader.biHeight = -h
                bmi.bmiHeader.biPlanes = 1
                bmi.bmiHeader.biBitCount = 32
                bmi.bmiHeader.biCompression = 0

                buf = ctypes.create_string_buffer(w * h * 4)
                got = _gdi32.GetDIBits(mem, src, 0, h, buf,
                                       ctypes.byref(bmi), 0)
                if not got:
                    return False

                data = buf.raw
                # 纯标准库编码 PNG，不依赖 Pillow
                return _bgra_to_png(data, w, h, dst)
            finally:
                _gdi32.DeleteDC(mem)
                _user32.ReleaseDC(0, hdc)
        finally:
            if info.hbmColor:
                _gdi32.DeleteObject(info.hbmColor)
            if info.hbmMask:
                _gdi32.DeleteObject(info.hbmMask)

    def extract_icon(target: str, gid: str) -> str:
        """提取 exe 的系统图标，返回相对路径。"""
        if not target or not os.path.exists(target):
            return ""
        sfi = SHFILEINFO()
        flags = SHGFI_ICON | SHGFI_LARGEICON
        r = _shell32.SHGetFileInfoW(
            ctypes.c_wchar_p(target), 0,
            ctypes.byref(sfi), ctypes.sizeof(sfi), flags,
        )
        if not r or not sfi.hIcon:
            return ""
        try:
            dst = icons_dir() / f"{gid}.png"
            if _hicon_to_png(sfi.hIcon, str(dst)):
                return f"icons/{gid}.png"
            return ""
        finally:
            _user32.DestroyIcon(sfi.hIcon)

else:
    def extract_icon(target: str, gid: str) -> str:
        return ""


# ---------------- 启动 ----------------

def quote_arg(arg: str) -> str:
    """把单个参数转成 Windows 命令行里可安全拼回去的形式。

    规则与 MSVC/CommandLineToArgvW 对齐：
      · 反斜杠只有在引号前才需要翻倍；结尾的反斜杠紧贴结束引号，也必须翻倍
      · 参数里字面的引号写成 \\"（翻倍的反斜杠 + 引号）
    """
    if not arg or any(c in arg for c in ' \t"'):
        out: list[str] = []
        i, n = 0, len(arg)
        while i < n:
            c = arg[i]
            if c == "\\":
                j = i
                while j < n and arg[j] == "\\":
                    j += 1
                run = j - i
                if j < n and arg[j] == '"':
                    # 字面引号：2n+1 个反斜杠 + 引号
                    out.append("\\" * (run * 2 + 1) + '"')
                    i = j + 1
                elif j == n:
                    # 结尾反斜杠紧贴结束引号，要翻倍
                    out.append("\\" * (run * 2))
                    i = j
                else:
                    out.append("\\" * run)
                    i = j
            elif c == '"':
                out.append('\\"')
                i += 1
            else:
                out.append(c)
                i += 1
        return '"' + "".join(out) + '"'
    return arg


def split_args(text: str) -> list[str]:
    """按 Windows 命令行规则拆参数（与 CommandLineToArgvW 一致）。

    posix=False 的 shlex 会把引号原样留在参数里（"a b" → '"a b"'），
    而且用反斜杠转义，和 Windows 的规则相反，所以自己按 MS 规则解析：
      · 双引号只用来分组，不进入参数值
      · 反斜杠只有紧跟在双引号前时才有转义意义（2n → n 个反斜杠，
        2n+1 → n 个反斜杠 + 一个普通引号）
    """
    if not text or not text.strip():
        return []
    args: list[str] = []
    cur: list[str] = []
    in_quote = False
    has = False          # 当前是否正在累积一个参数（区分空参数 ""）
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            j = i
            while j < n and text[j] == "\\":
                j += 1
            count = j - i
            if j < n and text[j] == '"':
                cur.append("\\" * (count // 2))
                if count % 2:
                    cur.append('"')
                    i = j + 1
                else:
                    i = j
            else:
                cur.append("\\" * count)
                i = j
            has = True
        elif c == '"':
            if in_quote and i + 1 < n and text[i + 1] == '"':
                cur.append('"')      # "" 在引号内表示一个字面引号
                i += 2
            else:
                in_quote = not in_quote
                has = True
                i += 1
        elif c in " \t" and not in_quote:
            if has:
                args.append("".join(cur))
                cur = []
                has = False
            i += 1
        else:
            cur.append(c)
            has = True
            i += 1
    if has:
        args.append("".join(cur))
    return args


def _shell_execute(verb: str, target: str, params: str, cwd: str) -> tuple[bool, str]:
    """ShellExecuteW：支持 runas 提权。"""
    if not IS_WINDOWS:
        return False, "非 Windows"
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteW.restype = wintypes.HINSTANCE
    r = shell32.ShellExecuteW(
        None,
        ctypes.c_wchar_p(verb) if verb else None,
        ctypes.c_wchar_p(target),
        ctypes.c_wchar_p(params) if params else None,
        ctypes.c_wchar_p(cwd) if cwd else None,
        1,
    )
    code = int(r) if r else 0
    if code <= 32:
        if code in (5, 1223):
            return False, "已取消管理员授权（UAC）"
        if code == 2:
            return False, "找不到文件"
        if code == 3:
            return False, "找不到路径"
        return False, f"ShellExecute 失败（错误码 {code}）"
    return True, ""


def _bgra_to_png(data: bytes, w: int, h: int, dst: str) -> bool:
    """BGRA(自上而下) -> RGBA PNG，只用标准库（struct + zlib）。

    替代 Pillow：打包时能省掉 11.7 MB。
    PNG 结构 = 签名 + IHDR + IDAT(zlib压缩的扫描行) + IEND，
    每行前加 1 字节 filter type(0=None)。
    """
    try:
        if w <= 0 or h <= 0 or len(data) < w * h * 4:
            return False

        mv = memoryview(data)
        rgba = bytearray(w * h * 4)
        # BGRA -> RGBA。源布局 [B,G,R,A]，目标 [R,G,B,A]
        rgba[0::4] = mv[2::4]   # R <- 源的 R（第 3 字节）
        rgba[1::4] = mv[1::4]   # G
        rgba[2::4] = mv[0::4]   # B <- 源的 B（第 1 字节）
        rgba[3::4] = mv[3::4]   # A

        stride = w * 4
        raw = bytearray()
        for y in range(h):
            raw.append(0)                      # filter: None
            raw += rgba[y * stride:(y + 1) * stride]

        def chunk(typ: bytes, payload: bytes) -> bytes:
            return (struct.pack(">I", len(payload)) + typ + payload +
                    struct.pack(">I", zlib.crc32(typ + payload) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8bit RGBA
        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", ihdr) +
               chunk(b"IDAT", zlib.compress(bytes(raw), 6)) +
               chunk(b"IEND", b""))
        with open(dst, "wb") as f:
            f.write(png)
        return True
    except Exception as e:
        log_line("bgra_to_png failed:", e)
        return False


def clean_env() -> dict:
    """构造一份干净的环境变量，给游戏进程用。

    为什么必须做这件事：
      游戏库可能从某些宿主程序（IDE、Agent、Node 工具链）里被拉起，
      这些宿主会往环境里塞 ELECTRON_RUN_AS_NODE / NODE_OPTIONS 之类的变量。
      子进程继承后，Electron 游戏（百田管家、各类 Unity/Electron 客户端）
      会以纯 Node 模式启动 —— 不显示窗口、执行完脚本直接退出（退出码 1），
      或者被 NODE_OPTIONS 里的 --require 钩子直接搞崩。

      实测：百田游戏安全管家在带污染的环境下启动 4 秒内必退，退出码 1；
      清掉这些变量后能正常起来。
    """
    env = os.environ.copy()
    for key in (
        "ELECTRON_RUN_AS_NODE",
        "ELECTRON_NO_ATTACH_CONSOLE",
        "ELECTRON_ENABLE_LOGGING",
        "NODE_OPTIONS",
        "NODE_EXTRA_CA_CERTS",
        "NODE_PATH",
        "NODE_ENV",
        "npm_config_node_gyp",
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONSTARTUP",
    ):
        env.pop(key, None)

    # 把宿主塞进 PATH 的 node/python 内部目录摘掉，避免子进程误用
    path = env.get("PATH") or env.get("Path") or ""
    parts = [p for p in path.split(os.pathsep)
             if p and ".workbuddy" not in p.lower()]
    if parts:
        env["PATH"] = os.pathsep.join(parts)

    return env


def launch(game: Game, force_admin: bool = False) -> tuple[bool, str]:
    target = game.path or game.dir

    # 路径失效但目录还在：自动重找主程序
    if (not target or not os.path.exists(target)) and game.dir and os.path.isdir(game.dir):
        exes = _find_exes(game.dir)
        if exes:
            from .importer import pick_main_exe
            target = pick_main_exe(exes)
            game.path = target
            game.dir = game.dir or os.path.dirname(target)
            game.kind = "exe"
            game.missing = False
            log_line("relinked:", game.id, target)
            store.save()

    if not target or not os.path.exists(target):
        game.missing = True
        store.save()
        return False, f"文件不存在：{target or '(未设置路径)'}"

    args = split_args(game.args)
    cwd = game.cwd if game.cwd and os.path.isdir(game.cwd) else ""
    if not cwd:
        cwd = game.dir if game.dir and os.path.isdir(game.dir) else os.path.dirname(target)

    use_admin = game.admin or force_admin
    env = clean_env()
    low = target.lower()

    # ShellExecute 的参数是一个整串，带空格的参数必须补回引号
    params = " ".join(quote_arg(a) for a in args)

    try:
        if use_admin:
            ok, msg = _shell_execute("runas", target, params, cwd)
            if not ok:
                return False, msg

        elif low.endswith(".lnk"):
            # .lnk 不是可执行文件，Popen 直接跑会失败。
            # 走 ShellExecute，让系统解析快捷方式里的目标、参数、工作目录。
            ok, msg = _shell_execute("open", target, params, cwd)
            if not ok:
                # ShellExecute 失败时退回 os.startfile
                try:
                    os.startfile(target)
                except Exception as e:
                    return False, f"无法启动快捷方式：{e}"

        elif game.kind == "bat" or low.endswith((".bat", ".cmd")):
            subprocess.Popen(
                ["cmd.exe", "/c", target, *args],
                cwd=cwd,
                env=env,
                creationflags=CREATE_NEW_CONSOLE,
            )
        else:
            try:
                proc = subprocess.Popen(
                    [target, *args],
                    cwd=cwd,
                    env=env,
                    # 不要加 DETACHED_PROCESS：Electron 应用需要正常的控制台环境，
                    # 完全脱离后启动会失败。
                    creationflags=CREATE_NEW_PROCESS_GROUP,
                    close_fds=True,
                )
            except OSError as e:
                # 程序清单里写了 requireAdministrator 时，CreateProcess 会直接
                # 返回 740（请求的操作需要提升）。改走 ShellExecute 的 runas，
                # 由系统弹出 UAC，不需要用户手动去勾「默认以管理员身份启动」。
                if (getattr(e, "winerror", None) or e.errno) != 740:
                    raise
                log_line("needs elevation, retry with runas:", target)
                ok, msg = _shell_execute("runas", target, params, cwd)
                if not ok:
                    return False, msg
                proc = None
            if proc is not None:
                # Popen 只代表"进程创建成功"：找不到 DLL / 版本不对时进程会立刻退出。
                # 等 700ms 看一眼退出码，把这种静默失败如实报给用户。
                try:
                    code = proc.wait(timeout=0.7)
                except subprocess.TimeoutExpired:
                    code = None
                if code is not None and code != 0:
                    log_line("launch exited early:", target, code)
                    return False, f"程序启动后立即退出（退出码 {code}）"
    except Exception as e:
        log_line("launch failed:", target, e)
        return False, str(e)

    now = int(time.time() * 1000)
    if not game.firstLaunch:
        game.firstLaunch = now
    game.lastLaunch = now
    game.launchCount += 1
    store.save()
    return True, ""


def _find_exes(directory: str) -> list[str]:
    from .importer import find_executables
    return find_executables(directory)


def reveal(path: str) -> bool:
    """在资源管理器里定位文件。"""
    if not path or not os.path.exists(path):
        return False
    try:
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["explorer", os.path.normpath(path)])
        return True
    except Exception:
        return False


def open_path(path: str) -> bool:
    """用默认程序打开路径（文件夹 / 文件）。"""
    if not path or not os.path.exists(path):
        return False
    try:
        os.startfile(path)  # type: ignore[attr-defined]
        return True
    except Exception:
        return False
