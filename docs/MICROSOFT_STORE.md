# 上架 Microsoft Store（微软商店）指南

将 TapFlow 上架到 Microsoft Store 后，**微软官方会为 MSIX 安装包自动签名**，Windows 用户从微软商店下载安装时**不会再弹出 SmartScreen 危险提示**，且支持自动更新。

## 第一步：注册开发者账号并预留应用名称
1. 访问 [Microsoft Partner Center](https://partner.microsoft.com/dashboard) 注册个人开发者账号。
2. 创建新应用，预留名称（例如 `TapFlow 轻点连点器`）。
3. 进入该应用的 **产品管理 → 产品标识（Product Identity）**，记下这三项值：
   - **包标识名（Package/Identity/Name）**
   - **发布者（Package/Identity/Publisher）**（形如 `CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`）
   - **发布者显示名称（PublisherDisplayName）**

## 第二步：用你的正式标识打包 MSIX
在 Windows 上（或改写 GitHub Actions 中的参数），先构建 `--onedir` 应用再生成 MSIX：

```powershell
.venv\Scripts\python.exe -m PyInstaller `
  --windowed --onedir --noconfirm `
  --name TapFlow `
  --icon assets\icons\tapflow.ico `
  --version-file packaging\windows\version_info.txt `
  --paths src main.py

powershell -ExecutionPolicy Bypass -File packaging\msix\build_msix.ps1 `
  -IdentityName "你的PackageIdentityName" `
  -Publisher "你的Publisher(CN=...)" `
  -PublisherDisplayName "你的发布者显示名称" `
  -Version "1.1.0.0"
```

生成的 `dist\TapFlow-Windows-x64.msix` 无需自行购买商业签名证书，直接上传到 Partner Center 即可由微软商店自动签名。

## 第三步：在 Partner Center 填写提审信息
- **类别**：效率（Productivity）或实用工具（Utilities & tools）
- **隐私政策链接**：`https://github.com/SanmuNakano/tapflow-clicker/blob/main/PRIVACY.md`
- **应用介绍建议**：突出“重复操作辅助 / 表单测试 / 无障碍定时点击”，避免涉及任何游戏反作弊或抢购自动化措辞。
- **权限说明（`runFullTrust` 备注）**：在「提交审核备注」中说明：
  > TapFlow is an open-source desktop mouse and keyboard auto-clicker utility. It requires `runFullTrust` to invoke Win32 `SendInput` and `RegisterHotKey` for user-initiated clicks and global start/stop hotkeys. It works completely offline and collects zero user data.
- **商店截图**：可直接上传仓库 `docs/images/` 中的浅色、深色与迷你悬浮条界面截图。
