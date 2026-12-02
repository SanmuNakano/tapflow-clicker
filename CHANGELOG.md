# Changelog

All notable changes to **TapFlow 轻点鼠标连点器** are documented in this file.

## [1.1.0] - 2026-12-02

### Added
- **键盘按键连点模式**：在「点击目标」卡片中支持一键切换 `鼠标点击` / `键盘按键`，支持录制 `Space`、`Enter`、`Tab`、`Esc`、`Backspace`、方向键、`A–Z`、`0–9`、`F1–F12` 及单次 / 连按 / 按住不放（停止或退出时保证抬键不卡键），原生调用 Windows `SendInput` 与 macOS `CoreGraphics`。
- **多点循环屏幕编号预览**：新增鼠标穿透浮层 `PointMarkersOverlay`，可在屏幕上直观显示各目标点序号 `① ② ③`，开始连点或切换模式时自动隐藏；屏幕拾取器同步高亮已有编号点位。
- **单实例防多开**：基于 `QLocalServer` / `QLocalSocket` 实现，重复启动自动唤醒已有窗口并置前，避免多实例抢占全局热键。
- **专属应用图标与 Windows 版本元数据**：新增 `assets/icons/` 高清 `.ico` / `.icns` / `.png` 图标与 `packaging/windows/version_info.txt`。
- **Windows 绿色免解压包与 Microsoft Store MSIX 打包支持**：新增 `TapFlow-Windows-x64-Portable.zip`（启动更快、显著降低杀毒误报）、`packaging/msix/` MSIX 打包脚本与素材、[PRIVACY.md](PRIVACY.md) 隐私政策及 [Microsoft Store 上架指南](docs/MICROSOFT_STORE.md)。

### Changed
- 将内置预设文案优化为「自然节奏 (180ms ±40ms)」，更契合效率辅助工具定位与商店审核规范（同时兼容旧版配置文件）。
- 自动化测试套件扩展至 **154 项**（覆盖键盘后端、引擎、单实例、多点编号浮层与全量 UI 冒烟测试）。

## [1.0.0] - 2026-12-02

### Added
- 跨平台桌面界面（Windows & macOS），采用现代卡片式三区布局（点击节奏 / 点击目标 / 停止与快捷键）。
- 浅色 / 深色双主题切换、窗口置顶、迷你悬浮胶囊条与系统托盘快捷控制。
- 1 秒节奏脉冲预览条、实时 CPS 换算、常用快捷档位、随机抖动（±ms）与启动倒计时（0–10 秒）。
- 三种目标模式：跟随鼠标、固定坐标、多点循环序列，支持全屏准星屏幕坐标拾取器（含多屏负坐标）。
- 左键 / 右键 / 中键支持，以及单击 / 双击 / 按住不放（停止或退出时确保释放按键）。
- 全局快捷键录制与系统级监听（默认 `F6`）、左上角紧急停止保护与自定义方案预设持久化。
- 原生零编译依赖后端：Windows `SendInput` / `RegisterHotKey`（Per-Monitor V2 DPI 与多屏虚拟桌面支持）与 macOS `CoreGraphics` / Carbon `HIToolbox`（含辅助功能权限引导）。
- 完整自动化测试套件与 GitHub Actions CI / 自动打包发布工作流。
