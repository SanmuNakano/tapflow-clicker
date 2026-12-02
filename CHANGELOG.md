# Changelog

All notable changes to **TapFlow 轻点连点器** are documented in this file.

## [1.0.0] - 2026-12-02

### Added
- 跨平台桌面界面（Windows & macOS），采用现代卡片式三区布局（点击节奏 / 点击目标 / 停止与快捷键）。
- 浅色 / 深色双主题切换、窗口置顶、迷你悬浮胶囊条与系统托盘快捷控制。
- 1 秒节奏脉冲预览条、实时 CPS 换算、常用快捷档位、随机抖动（±ms）与启动倒计时（0–10 秒）。
- 三种目标模式：跟随鼠标、固定坐标、多点循环序列，支持全屏准星屏幕坐标拾取器（含多屏负坐标）。
- 左键 / 右键 / 中键支持，以及单击 / 双击 / 按住不放（停止或退出时确保释放按键）。
- 全局快捷键录制与系统级监听（默认 `F6`）、左上角紧急停止保护与自定义方案预设持久化。
- 原生零编译依赖后端：Windows `SendInput` / `RegisterHotKey`（Per-Monitor V2 DPI 与多屏虚拟桌面支持）与 macOS `CoreGraphics` / Carbon `HIToolbox`（含辅助功能权限引导）。
- 完整自动化测试套件（99 项单测与离屏 UI 冒烟测试）及 GitHub Actions CI / 自动打包发布工作流。
