"""在线升级：查 GitHub Release，下载新版并替换。

替换用批处理脚本：进程退出后覆盖 exe，再重启。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

APP_VERSION = "0.1.0"

GH_OWNER = "Mazzzor"   # mazzz135 改名后的账号
GH_REPO = "GameLib"

UA = f"GameLib-Py/{APP_VERSION}"
TIMEOUT = 25


# ---------------- 版本比较 ----------------

def parse_ver(v: str) -> list[int]:
    v = (v or "").strip().lstrip("vV")
    v = re.split(r"[-+]", v)[0]
    out = []
    for part in v.split("."):
        try:
            out.append(int(part.strip()))
        except ValueError:
            out.append(0)
    return out


def cmp_ver(a: list[int], b: list[int]) -> int:
    n = max(len(a), len(b))
    for i in range(n):
        x = a[i] if i < len(a) else 0
        y = b[i] if i < len(b) else 0
        if x > y:
            return 1
        if x < y:
            return -1
    return 0


# ---------------- 查询 ----------------

def _api_get(url: str) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check() -> dict:
    out = {
        "ok": False,
        "current": APP_VERSION,
        "latest": "",
        "newer": False,
        "notes": "",
        "url": "",
        "size": 0,
        "page": "",
        "msg": "",
    }
    api = f"https://api.github.com/repos/{GH_OWNER}/{GH_REPO}/releases/latest"
    try:
        rel = _api_get(api)
    except urllib.error.HTTPError as e:
        out["msg"] = "仓库还没有发布 Release" if e.code == 404 else f"GitHub 返回 HTTP {e.code}"
        return out
    except Exception as e:
        out["msg"] = f"连不上 GitHub：{e}"
        return out

    tag = rel.get("tag_name") or ""
    out["latest"] = tag.lstrip("vV")
    out["notes"] = (rel.get("body") or "").strip()
    out["page"] = rel.get("html_url") or ""

    asset = _pick_asset(rel.get("assets") or [])
    if not asset:
        out["msg"] = "该版本没有 exe 附件"
        return out

    out["url"] = asset.get("browser_download_url") or ""
    out["size"] = int(asset.get("size") or 0)
    out["assetName"] = asset.get("name") or ""
    out["newer"] = cmp_ver(parse_ver(tag), parse_ver(APP_VERSION)) > 0
    out["ok"] = True
    return out


def _pick_asset(assets: list[dict]) -> dict | None:
    fallback = None
    for a in assets:
        name = (a.get("name") or "").lower()
        if not name.endswith(".exe"):
            continue
        if any(k in name for k in ("win64", "amd64", "x64")):
            return a
        if fallback is None:
            fallback = a
    return fallback


# ---------------- 下载替换 ----------------

def _download(url: str, dst: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dst, "wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)


def _self_exe() -> str:
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return os.path.abspath(sys.argv[0])


def _script(new_exe: str, target: str) -> str:
    return f"""@echo off
chcp 65001 >nul
setlocal
set "NEW={new_exe}"
set "DST={target}"
set /a n=0
:retry
move /y "%NEW%" "%DST%" >nul 2>&1
if not exist "%NEW%" goto ok
set /a n+=1
if %n% geq 40 goto fail
timeout /t 1 /nobreak >nul
goto retry
:ok
start "" "%DST%"
goto end
:fail
msg * "游戏库更新失败：文件被占用。请手动把新版本覆盖到 %DST%"
:end
(goto) 2>nul & del "%~f0"
"""


def apply(url: str, on_quit) -> tuple[bool, str]:
    """下载并安排替换。on_quit 在退出前调用（用于保存数据）。"""
    if not url:
        return False, "下载地址为空"

    target = _self_exe()
    if not target or not os.path.exists(target):
        return False, "拿不到当前程序路径"

    tmp = tempfile.gettempdir()
    new_exe = os.path.join(tmp, "GameLib-new.exe")
    try:
        if os.path.exists(new_exe):
            os.remove(new_exe)
    except OSError:
        pass

    try:
        _download(url, new_exe)
    except Exception as e:
        return False, f"下载失败：{e}"

    try:
        size = os.path.getsize(new_exe)
    except OSError:
        size = 0
    if size < 200 * 1024:
        try:
            os.remove(new_exe)
        except OSError:
            pass
        return False, "下载的文件不完整"

    bat = os.path.join(tmp, "GameLib-update.bat")
    try:
        with open(bat, "w", encoding="utf-8") as f:
            f.write(_script(new_exe, target))
    except Exception as e:
        return False, f"写更新脚本失败：{e}"

    try:
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(
            ["cmd.exe", "/c", "start", "/min", "", bat],
            creationflags=flags,
            close_fds=True,
        )
    except Exception as e:
        return False, f"启动更新脚本失败：{e}"

    on_quit()
    return True, "正在替换并重启…"
