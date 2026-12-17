# 游戏库-私人游戏库（Python 版）

Windows 本地单机游戏库管理器。Python + PyQt5 原生控件，单文件打包。

## 下载

[最新版本](https://github.com/Mazzzor/GameLib/releases/latest) — 下载 `GameLib-*-win64.exe`，免安装，双击即用。
程序内置在线升级，检测的就是本仓库的 Release。

## 运行

```bash
python main.py
```

依赖：`PyQt5`（`pip install PyQt5`）。图标提取用标准库实现，不需要 Pillow。

## 打包成 exe

```bash
pip install pyinstaller
pyinstaller --noconfirm --distpath dist --workpath build build.spec
```

`build.spec` 会剔除用不到的 Qt 模块，产物在 `dist/游戏库-私人游戏库.exe`，约 25 MB。

## 数据位置

```
%APPDATA%\游戏库-私人游戏库\
├─ launcher-data.json    条目与设置
├─ covers\               封面图
├─ icons\                图标
└─ launcher.log          运行日志
```

**与原 Go 版数据格式完全兼容**，可以直接复用 `launcher-data.json`。

## 功能

| 分类 | 功能 |
|---|---|
| 导入 | 拖入文件 / 文件夹、多选添加、目录扫描批量导入、`.lnk` 解析、自动提取 exe 图标 |
| 展示 | 左侧紧凑游戏列表（小图标 + 名称，Steam 风格）、封面自动搜索、窗口位置与大小记忆、右栏详情（有封面时大图铺满整栏，无封面时显示图标 + 名称标题卡） |
| 组织 | 标签、译名、备注、收藏、搜索（名/译名/备注/标签/路径）、排序筛选 |
| 启动 | 双击启动、管理员身份启动、启动参数（Windows 引号规则）、启动次数与时间统计、路径失效检测与自动重新定位、启动后立即退出时如实报错 |
| 存档 | 按游戏名猜常见存档位置，一键打开 |
| **隐私空间** | 连点三次「全部」标签进入、可选密码、右键加入/移出、忘记密码可重置 |
| **在线升级** | 检查 GitHub Release、下载新版、自动替换重启 |

## 快捷键

| 键 | 功能 |
|---|---|
| `Ctrl+F` | 聚焦搜索框 |
| `Esc` | 清空搜索 |
| 单击列表行 | 在右栏查看详情 |
| 双击列表行 | 启动游戏 |
| 右键列表行 | 全部操作菜单 |
| 连点三次「全部」 | 进入 / 退出隐私空间 |

## 代码结构

```
main.py                 入口
gamelib/
├─ store.py             数据模型与 JSON 持久化
├─ importer.py          导入、扫描、主程序挑选、封面查找、存档猜测
├─ launcher.py          启动游戏、参数解析、图标提取
├─ privacy.py           隐私空间与密码
├─ updater.py           在线升级
├─ ui.py                主题、列表行、详情面板、设置页
└─ window.py            主窗口与全部交互
```

### 已知数据兼容性

- `settings.bounds` 记录窗口位置。`settings.view` 是早期卡片/列表视图开关的遗留键，
  当前代码不再读取，但原样保留以免破坏旧数据。
- 早期版本写入的 `ai_base_url` / `ai_api_key` / `ai_model` 等键当前代码不读取，
  原样保留在 JSON 里不会被清掉。

### 启动参数写法

启动参数按 Windows 命令行规则解析（与 `CommandLineToArgvW` 一致）：

```
-windowed "D:\我的存档\save.dat"      → ["-windowed", "D:\我的存档\save.dat"]
```

带空格的路径必须用双引号包起来，引号本身不会传给游戏。

## 隐私空间说明

- 密码只保存 `salt + sha256(salt+password+":gamelib")`，不存明文
- 没设密码时连点三次直接进入
- 忘记密码：设置页 → 隐私空间 → 重置（把所有条目移出，**不删任何文件**）

## 在线升级说明

- 仓库：`github.com/Mazzzor/GameLib`（Mazzzor 是 mazzz135 改名后的账号）
- 版本号在 `gamelib/updater.py` 的 `APP_VERSION`，**必须与 Release tag 对齐**（去掉 v 前缀）
- 替换流程：下载到临时目录 → 写 bat 脚本 → 退出自身 → bat 重试覆盖并重启
