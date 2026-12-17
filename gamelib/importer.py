"""导入与扫描：从文件/文件夹识别游戏，找主程序与封面。"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

from .launcher import extract_icon
from .store import Game, copy_into, log_line, store

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

# 明显不是游戏主程序的 exe
SKIP_EXE_RE = re.compile(
    r"(?i)^(unins|uninst|unitycrashhandler|crashhandler|vcredist|vc_redist|"
    r"dxwebsetup|dxsetup|setup|install|dotnet|oalinst|crashreport|crashpad|"
    r"updater|update|patcher|7z|7za|winrar|ffmpeg|ffplay)"
)

SKIP_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "appdata", "node_modules",
    ".git", ".svn", "__pycache__", "windowsapps", "recovery", "perflogs",
    "intel", "amd", "nvidia", "common files", "microsoft", "packages",
    "temp", "tmp", "cache", "logs", "crashdumps", "installer",
}


def extract_icon_safe(target: str, gid: str) -> str:
    """提取图标，失败不影响导入。"""
    try:
        return extract_icon(target, gid) or ""
    except Exception as e:
        log_line("extract_icon failed:", target, e)
        return ""


def find_executables(directory: str) -> list[str]:
    """目录里的候选主程序，按体积降序。"""
    try:
        entries = os.listdir(directory)
    except OSError:
        return []

    cands: list[tuple[int, str]] = []
    for name in entries:
        low = name.lower()
        if not (low.endswith(".exe") or low.endswith(".bat") or low.endswith(".cmd")):
            continue
        if SKIP_EXE_RE.match(name):
            continue
        full = os.path.join(directory, name)
        try:
            size = os.path.getsize(full)
        except OSError:
            size = 0
        cands.append((size, full))

    cands.sort(key=lambda x: -x[0])
    return [p for _, p in cands]


def pick_main_exe(exes: list[str]) -> str:
    """从候选里挑最像「主程序」的那个。

    单靠体积会把 unitycrashhandler 之类的工具排前面；
    名字与所在目录名接近（如 <dir>/<dir>.exe）通常就是主程序。
    """
    if not exes:
        return ""
    if len(exes) == 1:
        return exes[0]
    dir_name = os.path.basename(os.path.dirname(exes[0])).lower()
    if dir_name:
        for p in exes:
            if os.path.splitext(os.path.basename(p))[0].lower() == dir_name:
                return p
        for p in exes:
            if dir_name in os.path.splitext(os.path.basename(p))[0].lower():
                return p
    return exes[0]


def find_cover(directory: str, base_name: str = "") -> str:
    """在目录里找最像封面的图。

    宁可返回空，也不要拿游戏内截图冒充封面 —— 截图铺到详情区非常难看。
    判定规则：文件名必须带封面语义，或者图片是竖版/方版（封面常见比例）。
    """
    try:
        entries = os.listdir(directory)
    except OSError:
        return ""

    STRONG = ("cover", "poster", "folder", "front", "boxart", "capsule",
              "封面", "海报")
    WEAK = ("art", "banner", "title", "keyvisual", "标题")
    BAD = ("screenshot", "screen", "shot", "capture", "snap", "截图",
           "logo", "icon", "avatar", "thumb")

    def score(name: str) -> int:
        low = name.lower()
        stem = os.path.splitext(low)[0]

        # 明确是截图/图标/攻略图 → 直接排除
        if any(b in stem for b in BAD):
            return -999

        s = 0
        if any(p in stem for p in STRONG):
            s += 100
        elif any(w in stem for w in WEAK):
            s += 40
        if base_name and base_name.lower() in stem:
            s += 30
        return s

    cands: list[tuple[int, str]] = []
    for name in entries:
        full = os.path.join(directory, name)
        if not os.path.isfile(full):
            continue
        if os.path.splitext(name)[1].lower() not in IMG_EXT:
            continue

        sc = score(name)
        # 只认文件名带封面语义的图。
        # 靠宽高比猜不可靠：实测会把"制作人员名单""攻略一览"当封面，
        # 与其放一张错图，不如不放图（详情区用模糊底色 + 图标）。
        if sc <= 0:
            continue

        cands.append((sc, full))

    if not cands:
        return ""
    cands.sort(key=lambda x: -x[0])
    return cands[0][1]


def _image_ratio(path: str) -> float | None:
    """返回 宽/高。读不出尺寸时返回 None。

    纯标准库实现，不依赖 Pillow（打包省 11.7 MB）。
    支持 PNG / JPEG / GIF / BMP / WEBP。
    """
    import struct
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if len(head) < 12:
                return None

            # PNG: IHDR 里的宽高
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return w / h if h else None

            # JPEG: 扫 SOF 段
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                for _ in range(200):          # 防止畸形文件死循环
                    marker = f.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        break
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3,
                                     0xC5, 0xC6, 0xC7, 0xC9, 0xCA):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        return w / h if h else None
                    if marker[1] in (0xD8, 0xD9):   # SOI/EOI 无长度字段
                        continue
                    seg = f.read(2)
                    if len(seg) < 2:
                        break
                    seg_len = struct.unpack(">H", seg)[0]
                    if seg_len < 2:
                        break
                    f.seek(seg_len - 2, 1)
                return None

            # GIF: 逻辑屏幕描述符，小端 16 位
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return w / h if h else None

            # BMP
            if head[:2] == b"BM":
                w, h = struct.unpack("<ii", head[18:26])
                h = abs(h)
                return w / h if h else None

            # WEBP
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                sub = head[12:16]
                if sub == b"VP8 ":
                    w, h = struct.unpack("<HH", head[26:30])
                    return (w & 0x3FFF) / (h & 0x3FFF) if h else None
                if sub == b"VP8L":
                    b0, b1, b2, b3 = head[21], head[22], head[23], head[24]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return w / h if h else None
                if sub == b"VP8X":
                    w = 1 + int.from_bytes(head[24:27], "little")
                    h = 1 + int.from_bytes(head[27:30], "little")
                    return w / h if h else None
                return None
    except Exception:
        pass
    return None


def guess_save_dir(name: str) -> str:
    """按游戏名猜常见存档位置。"""
    home = Path.home()
    candidates = [
        home / "Documents" / "My Games" / name,
        home / "Documents" / name,
        home / "Saved Games" / name,
        Path(os.environ.get("APPDATA", "")) / name,
        Path(os.environ.get("LOCALAPPDATA", "")) / name,
    ]
    for c in candidates:
        try:
            if c.is_dir():
                return str(c)
        except OSError:
            continue
    return ""


def import_path(path: str) -> Game | None:
    """把单个路径变成条目。已存在则返回 None。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return None

    if os.path.isdir(path):
        return _import_dir(path)
    return _import_file(path)


def _import_dir(directory: str) -> Game | None:
    exes = find_executables(directory)
    if not exes:
        return None

    target = pick_main_exe(exes)
    # 已经在库里的目录 / 主程序都不重复导入。
    # 目录也算：换了主程序后再次拖入同一目录，不应该多出一条。
    if store.find_by_path(target) or store.find_by_path(directory):
        return None

    name = os.path.basename(directory.rstrip("\\/")) or "未命名"
    g = Game(
        name=name,
        path=target,
        dir=directory,
        kind="exe",
    )
    store.add(g)

    cover_src = find_cover(directory, name)
    if cover_src:
        rel = copy_into(cover_src, "covers", g.id)
        if rel:
            g.cover = rel
            store.save()

    icon = extract_icon_safe(target, g.id)
    if icon:
        g.icon = icon

    g.saveDir = guess_save_dir(name)
    store.save()
    return g


def _import_file(file_path: str) -> Game | None:
    low = file_path.lower()

    if low.endswith(".lnk"):
        return _import_lnk(file_path)
    if low.endswith((".bat", ".cmd")):
        kind = "bat"
    elif low.endswith(".exe"):
        kind = "exe"
    else:
        kind = "other"

    if store.find_by_path(file_path):
        return None

    name = os.path.splitext(os.path.basename(file_path))[0]
    directory = os.path.dirname(file_path)
    g = Game(name=name, path=file_path, dir=directory, kind=kind)
    store.add(g)

    cover_src = find_cover(directory, name)
    if cover_src:
        rel = copy_into(cover_src, "covers", g.id)
        if rel:
            g.cover = rel
            store.save()

    icon = extract_icon_safe(file_path, g.id)
    if icon:
        g.icon = icon

    g.saveDir = guess_save_dir(name)
    store.save()
    return g


def _import_lnk(lnk_path: str) -> Game | None:
    """解析 .lnk 的目标（走 PowerShell，Windows 专用）。"""
    target = _resolve_lnk(lnk_path)
    if not target or not os.path.exists(target):
        name = os.path.splitext(os.path.basename(lnk_path))[0]
        if store.find_by_path(lnk_path):
            return None
        g = Game(name=name, path=lnk_path, dir=os.path.dirname(lnk_path), kind="lnk")
        store.add(g)
        return g

    if store.find_by_path(target):
        return None
    name = os.path.splitext(os.path.basename(lnk_path))[0]
    g = Game(name=name, path=target, dir=os.path.dirname(target), kind="exe")
    store.add(g)
    icon = extract_icon_safe(target, g.id)
    if icon:
        g.icon = icon
    g.saveDir = guess_save_dir(name)
    store.save()
    return g


def _resolve_lnk(lnk_path: str) -> str:
    ps = (
        "$s=New-Object -ComObject WScript.Shell;"
        f"$l=$s.CreateShortcut('{lnk_path}');"
        "$l.TargetPath"
    )
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return (r.stdout or "").strip()
    except Exception:
        return ""


def import_paths(paths: list[str]) -> list[Game]:
    out: list[Game] = []
    for p in paths:
        try:
            g = import_path(p)
            if g:
                out.append(g)
        except Exception as e:
            log_line("import failed:", p, e)
    return out


# ---------------- 目录扫描 ----------------

def scan_dirs(root: str, max_depth: int = 4, max_hits: int = 400) -> list[dict]:
    """递归找游戏目录：含 exe 且目录名不像系统目录。"""
    results: list[dict] = []
    visited = 0
    max_visited = 40000

    def walk(directory: str, depth: int) -> None:
        nonlocal visited
        if len(results) >= max_hits or visited >= max_visited:
            return
        visited += 1
        try:
            entries = os.scandir(directory)
        except OSError:
            return

        exes: list[tuple[int, str]] = []
        subdirs: list[str] = []
        with entries:
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if e.name.lower() not in SKIP_DIRS and not e.name.startswith("."):
                            subdirs.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        low = e.name.lower()
                        if low.endswith(".exe") and not SKIP_EXE_RE.match(e.name):
                            try:
                                size = e.stat().st_size
                            except OSError:
                                size = 0
                            exes.append((size, e.path))
                except OSError:
                    continue

        if exes:
            exes.sort(key=lambda x: -x[0])
            ordered = [p for _, p in exes]
            results.append({
                "dir": directory,
                "name": os.path.basename(directory.rstrip("\\/")) or directory,
                "exe": pick_main_exe(ordered),
                "exeCount": len(exes),
            })

        if depth < max_depth:
            for sd in subdirs:
                walk(sd, depth + 1)

    walk(root, 0)
    return results


def backfill_icons() -> int:
    """给还没有图标的条目补提取一次，返回补上的数量。

    旧版本在 64 位句柄高位为 1 时会抛 OverflowError（见 launcher.py 的
    argtypes 注释），导致那段时间加入的游戏没图标。启动时补一次即可。
    """
    n = 0
    for g in store.visible_games() + store.private_games():
        if g.icon or not g.path or not os.path.isfile(g.path):
            continue
        icon = extract_icon_safe(g.path, g.id)
        if icon:
            g.icon = icon
            n += 1
    if n:
        store.save()
        log_line("backfilled icons:", n)
    return n


def import_scan_hits(hits: list[dict]) -> list[Game]:
    added: list[Game] = []
    for h in hits:
        exe = h.get("exe") or ""
        if not exe or store.find_by_path(exe):
            continue
        name = h.get("name") or os.path.splitext(os.path.basename(exe))[0]
        g = Game(name=name, path=exe, dir=h.get("dir") or os.path.dirname(exe), kind="exe")
        store.add(g)
        cover_src = find_cover(g.dir, name)
        if cover_src:
            rel = copy_into(cover_src, "covers", g.id)
            if rel:
                g.cover = rel
        icon = extract_icon_safe(exe, g.id)
        if icon:
            g.icon = icon
        g.saveDir = guess_save_dir(name)
        store.save()
        added.append(g)
    return added
