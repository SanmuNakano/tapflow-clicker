# TapFlow 轻点鼠标连点器 (Auto Clicker)

[![CI](https://github.com/SanmuNakano/tapflow-clicker/actions/workflows/ci.yml/badge.svg)](https://github.com/SanmuNakano/tapflow-clicker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/SanmuNakano/tapflow-clicker?color=2563EB)](https://github.com/SanmuNakano/tapflow-clicker/releases)
[![Platform](https://img.shields.io/badge/platform-Mac%20(macOS)%20%7C%20Windows-2563EB.svg)](#快速开始)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](#方式二从源码运行)
[![License: MIT](https://img.shields.io/badge/license-MIT-10B981.svg)](LICENSE)

一款界面简洁好看清晰、开箱即用的跨平台桌面**鼠标连点器（Auto Clicker）**，原生同时支持 **Mac (macOS)** 与 **Windows (Win)**。  
选好点击目标与节奏，按 **F6** 即可全局开始或停止；支持固定坐标拾取、多点循环点击、随机抖动防检测、按住不放与左上角紧急停止；提供浅色 / 深色双主题、迷你悬浮胶囊条与系统托盘同步控制。

## 界面预览

<table>
  <tr>
    <td align="center"><b>浅色模式</b></td>
    <td align="center"><b>深色模式</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/preview-light.png" alt="TapFlow 浅色模式" width="380" /></td>
    <td><img src="docs/images/preview-dark.png" alt="TapFlow 深色模式" width="380" /></td>
  </tr>
</table>

<p align="center">
  <b>迷你悬浮胶囊条</b><br />
  <img src="docs/images/preview-mini.png" alt="TapFlow 迷你悬浮条" width="220" />
</p>

## 功能亮点

- **简洁现代 UI**：三张核心卡片（点击节奏 / 点击目标 / 停止与快捷键），支持**浅色 / 深色**主题、窗口置顶与可拖拽**迷你悬浮条**。
- **灵活节奏控制**：毫秒 / 秒 / 分钟任意切换、实时 `CPS` 显示、1 秒节奏脉冲预览、5 档快捷速度、随机抖动（`±ms`）与启动倒计时（`0–10 s`）。
- **三种点击目标**：`跟随鼠标`、`固定坐标`、`多点循环`（每点可独立设置按键、单/双击与等待时间），内置全屏准星**屏幕坐标拾取器**（支持多屏与负坐标）。
- **全面动作与安全保护**：左/右/中键，单击 / 双击 / 按住不放（停止或退出时保证抬键不卡键）；支持手动 / 限次 / 限时停止、自定义全局快捷键、左上角紧急停止与自定义方案预设。
- **轻量原生后端**：仅依赖 `PySide6-Essentials`，底层鼠标点击、DPI 适配与全局快捷键直接通过 `ctypes` 调用 Windows `user32` / macOS `CoreGraphics` + Carbon `HIToolbox`，零额外三方编译依赖。

## 快速开始

### 方式一：直接下载预编译程序（推荐，免装 Python）

前往 [GitHub Releases](https://github.com/SanmuNakano/tapflow-clicker/releases) 页面下载对应系统版本：
- **macOS (Apple Silicon)**：下载 `TapFlow-macOS-arm64.zip`，解压后打开 `TapFlow.app`。
- **Windows (64-bit)**：下载 `TapFlow-Windows-x64.exe`，双击直接运行。

> 推送 `v*` 标签（如 `v1.0.0`）时，GitHub Actions 会自动构建并上传 macOS `.app` 与 Windows `.exe` 到 Releases。

### 方式二：从源码运行

需要 Python 3.9 或更高版本。

| 系统 | 双击一键启动 | 命令行启动（已配置 `.venv`） |
| --- | --- | --- |
| macOS | 双击 `run_mac.command` | `.venv/bin/python main.py` |
| Windows | 双击 `run_windows.bat` | `.venv\Scripts\pythonw.exe main.py` |

启动脚本会自动检查或创建 `.venv` 并安装 `requirements.txt` 中的 `PySide6-Essentials`。也可通过模块入口启动：`.venv/bin/python -m tapflow`（Windows 对应 `.venv\Scripts\python.exe -m tapflow`）。

**macOS 手动运行**

```sh
python3 -m venv .venv
export PYTHONIOENCODING=utf-8
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

**Windows 手动运行（命令提示符）**

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

> 若 Windows 仅安装了 `python` 命令，可将第一行的 `py -3` 换为 `python`。

### macOS 首次授权（辅助功能）

macOS 模拟点击需要「辅助功能」权限：

1. 若界面出现权限引导条，点击 **打开系统设置**，或手动进入 **系统设置 → 隐私与安全性 → 辅助功能**。
2. 打开对应启动程序的开关（打包版通常为 `TapFlow`，源码运行可能显示为终端、IDE 或 Python；如列表中没有可点 **＋** 添加）。
3. 返回 TapFlow 点击 **重新检测**（如系统提示需重启程序，退出重开即可）。参考：[Apple 辅助功能授权指南](https://support.apple.com/zh-cn/guide/mac-help/mh43185/mac)

## 使用说明

| 场景 | 操作方式 |
| --- | --- |
| 跟随当前鼠标连点 | 选择「跟随鼠标」，按 `F6` 立即开始，或在「抖动与延迟」里设倒计时后点开始按钮。 |
| 固定单点连点 | 选择「固定坐标 → 拾取屏幕坐标」，在准星处左键单击锁定（支持多屏负坐标与微调）。 |
| 多点按序循环 | 切换「多点循环」，拾取或添加多个坐标；拾取时按住 **Shift** 可连续加点，**Esc** 结束；双击列表项可单独编辑按键、单/双击和点后等待时间。 |
| 调节频率与防检测 | 点常用档位或输入数值；展开「抖动与延迟」可设置 `±ms` 随机抖动（下限 1 ms）。 |
| 持续按住不放 | 在跟随或固定模式选「按住」，可配合「限定时长」或热键随时松开。 |
| 方案与视图切换 | 顶部右侧依次为：置顶、迷你悬浮条、浅色/深色主题、方案预设（内置 3 套方案，支持另存与删除）。 |

- **全局快捷键**：点击当前键名（默认 `F6`）进入录制态，支持 `F1–F12`、字母、数字与 `Ctrl / Shift / Alt(Option) / Cmd(Win)` 组合，`Esc` 取消。
- **紧急停止**：默认开启，运行或倒计时期间鼠标移到屏幕左上角（`x <= 2` 且 `y <= 2`）立即安全停止。
- **配置路径**：设置与自定义方案保存在 `~/.tapflow_clicker/config.json`。

## 开发与测试

```sh
.venv/bin/python -m pip install pytest
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
```

Windows 可直接运行 `.venv\Scripts\python.exe -m pytest -v`。测试覆盖连点引擎、配置原子持久化、Windows 32/64 位 `SendInput` 结构体与虚拟桌面坐标换算、macOS Quartz/Carbon 绑定、屏幕拾取、快捷键录制及离屏 PySide6 UI 全流程（共 99 项测试）。

## 本地打包可执行文件

**macOS `.app`**

```sh
.venv/bin/python -m pip install pyinstaller
.venv/bin/python -m PyInstaller --windowed --onedir --name TapFlow --osx-bundle-identifier app.tapflow.clicker --paths src main.py
```

生成文件位于 `dist/TapFlow.app`。

**Windows `.exe`**

```bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --windowed --onefile --name TapFlow --paths src main.py
```

生成文件位于 `dist\TapFlow.exe`。

## License

本项目采用 [MIT License](LICENSE) 开源。
