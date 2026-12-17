"""隐私空间：条目打标记 + 可选密码保护。

密码只存 salt + sha256，不存明文。
没设密码时连点三次直接进入。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading

from .store import log_line, store

_LOCK = threading.RLock()


def _new_salt() -> str:
    return secrets.token_hex(16)


def _hash(salt: str, pwd: str) -> str:
    return hashlib.sha256((salt + pwd + ":gamelib").encode("utf-8")).hexdigest()


# ---------------- 密码 ----------------

def has_password() -> bool:
    with _LOCK:
        return bool(store.settings.get("pwdSalt"))


def set_password(pwd: str) -> tuple[bool, str]:
    pwd = (pwd or "").strip()
    n = len(pwd)
    if pwd and n < 4:
        return False, "密码至少 4 位"
    if n > 64:
        return False, "密码最多 64 位"

    with _LOCK:
        if not pwd:
            store.settings.pop("pwdSalt", None)
            store.settings.pop("pwdHash", None)
        else:
            salt = _new_salt()
            store.settings["pwdSalt"] = salt
            store.settings["pwdHash"] = _hash(salt, pwd)
        store.save()
    return True, ""


def verify(pwd: str) -> bool:
    with _LOCK:
        salt = store.settings.get("pwdSalt") or ""
        want = store.settings.get("pwdHash") or ""
    if not salt or not want:
        return True  # 没设密码
    return hmac.compare_digest(_hash(salt, pwd), want)


# ---------------- 状态 ----------------

def enabled() -> bool:
    with _LOCK:
        if store.settings.get("pwdSalt"):
            return True
    return bool(store.private_games())


def count() -> int:
    return len(store.private_games())


def status() -> dict:
    return {
        "enabled": enabled(),
        "hasPassword": has_password(),
        "count": count(),
    }


# ---------------- 条目操作 ----------------

def set_private(gid: str, on: bool) -> tuple[bool, str]:
    g = store.find(gid)
    if g is None:
        return False, "条目不存在"
    store.set_private(gid, on)
    log_line("private", "on" if on else "off", gid)
    return True, ""


def reset() -> int:
    """移出所有私密条目 + 清密码。不删任何文件。"""
    n = 0
    for g in store.private_games():
        g.private = False
        n += 1
    with _LOCK:
        store.settings.pop("pwdSalt", None)
        store.settings.pop("pwdHash", None)
    store.save()
    log_line("privacy reset, released", n)
    return n
