"""数据层：JSON 持久化，格式与原 Go 版完全兼容。

数据位置：%APPDATA%\\游戏库-私人游戏库\\launcher-data.json
封面：covers\\   图标：icons\\
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


APP_DIR_NAME = "游戏库-私人游戏库"


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP_DIR_NAME


def data_dir() -> Path:
    return app_data_dir()


def data_file() -> Path:
    return data_dir() / "launcher-data.json"


def covers_dir() -> Path:
    d = data_dir() / "covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def icons_dir() -> Path:
    d = data_dir() / "icons"
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_line(*parts: Any) -> None:
    try:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(data_dir() / "launcher.log", "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] " + " ".join(str(p) for p in parts) + "\n")
    except Exception:
        pass


@dataclass
class Game:
    id: str = ""
    name: str = ""
    alias: str = ""
    path: str = ""
    dir: str = ""
    kind: str = "exe"
    icon: str = ""
    cover: str = ""
    tags: list[str] = field(default_factory=list)
    note: str = ""
    args: str = ""
    admin: bool = False
    cwd: str = ""
    saveDir: str = ""
    favorite: bool = False
    firstLaunch: int = 0
    lastLaunch: int = 0
    launchCount: int = 0
    addedAt: int = 0
    missing: bool = False
    private: bool = False

    @classmethod
    def from_dict(cls, d: dict) -> "Game":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})

    def to_dict(self) -> dict:
        return asdict(self)


class Store:
    """线程安全的条目仓库。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.games: list[Game] = []
        self.settings: dict = {}
        self._load()

    # ---------- 读写 ----------

    def _load(self) -> None:
        path = data_file()
        raw: dict = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception as e:
                log_line("读取数据失败:", e)
                raw = {}

        self.games = [Game.from_dict(d) for d in (raw.get("games") or []) if isinstance(d, dict)]
        self.settings = dict(raw.get("settings") or {})

        self.settings.setdefault("theme", "blue")
        self.settings.setdefault("sort", "recent")
        # 旧版本有卡片/列表两种视图，现在左栏固定为 Steam 式列表。
        # 保留这个键是为了不让老数据里残留的 "card" 影响兼容性，代码已不再读取。
        self.settings.setdefault("view", "list")

        for g in self.games:
            if not g.id:
                g.id = new_id()
            # 兼容旧数据 / 手改过的 JSON：tags 必须是干净的字符串列表，
            # 否则界面里 " ".join(tags) 会抛错或把字符串拆成单个字符
            if not isinstance(g.tags, list):
                g.tags = []
            g.tags = [str(t).strip() for t in g.tags if str(t).strip()]
            g.missing = bool(g.path) and not os.path.exists(g.path)

        log_line("loaded", len(self.games), "games")

    def save(self) -> None:
        with self._lock:
            payload = {
                "games": [g.to_dict() for g in self.games],
                "settings": self.settings,
            }
            tmp = data_file().with_suffix(".json.tmp")
            try:
                data_dir().mkdir(parents=True, exist_ok=True)
                tmp.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                os.replace(tmp, data_file())
            except Exception as e:
                log_line("保存失败:", e)

    # ---------- 查询 ----------

    def all_games(self) -> list[Game]:
        with self._lock:
            return list(self.games)

    def visible_games(self) -> list[Game]:
        with self._lock:
            return [g for g in self.games if not g.private]

    def private_games(self) -> list[Game]:
        with self._lock:
            return [g for g in self.games if g.private]

    def find(self, gid: str) -> Game | None:
        with self._lock:
            for g in self.games:
                if g.id == gid:
                    return g
        return None

    def refresh_missing(self) -> bool:
        """重新检测所有条目的路径是否还在。返回是否有变化。

        启动时算一次不够：程序运行期间用户可能移动/删除游戏，
        列表需要及时标红，否则点启动才报错。
        """
        with self._lock:
            changed = False
            for g in self.games:
                target = g.path or ""
                missing = bool(target) and not os.path.exists(target)
                if g.missing != missing:
                    g.missing = missing
                    changed = True
        if changed:
            self.save()
        return changed

    def find_by_path(self, path: str) -> Game | None:
        target = os.path.normcase(os.path.abspath(path))
        with self._lock:
            for g in self.games:
                if g.path and os.path.normcase(os.path.abspath(g.path)) == target:
                    return g
        return None

    # ---------- 增删改 ----------

    def add(self, game: Game) -> Game:
        with self._lock:
            if not game.id:
                game.id = new_id()
            if not game.addedAt:
                game.addedAt = int(time.time() * 1000)
            self.games.append(game)
        self.save()
        return game

    def remove(self, gid: str, drop_cover: bool = True) -> bool:
        with self._lock:
            target = None
            for g in self.games:
                if g.id == gid:
                    target = g
                    break
            if target is None:
                return False
            self.games.remove(target)
        if drop_cover:
            drop_assets(target)
        self.save()
        return True

    def update(self, gid: str, **patch: Any) -> Game | None:
        with self._lock:
            for g in self.games:
                if g.id == gid:
                    for k, v in patch.items():
                        if hasattr(g, k):
                            setattr(g, k, v)
                    self.save()
                    return g
        return None

    def set_private(self, gid: str, on: bool) -> bool:
        g = self.update(gid, private=on)
        return g is not None


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def drop_assets(g: Game) -> None:
    """删除该条目对应的封面 / 图标文件。"""
    for rel in (g.cover, g.icon):
        if not rel:
            continue
        p = data_dir() / rel
        try:
            if p.exists() and p.is_file():
                p.unlink()
        except Exception:
            pass


def copy_into(src: str, subdir: str, gid: str) -> str:
    """把图片复制到数据目录，返回相对路径（供前端/界面使用）。"""
    if not src or not os.path.isfile(src):
        return ""
    ext = os.path.splitext(src)[1].lower() or ".png"
    dst = data_dir() / subdir / f"{gid}{ext}"
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        return f"{subdir}/{dst.name}"
    except Exception:
        return ""


def resolve_asset(rel: str) -> str:
    """相对路径 → 绝对路径。"""
    if not rel:
        return ""
    p = data_dir() / rel
    return str(p) if p.exists() else ""


store = Store()
