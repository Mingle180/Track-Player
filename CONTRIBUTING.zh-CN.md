# 参与贡献

[English](CONTRIBUTING.md) · [搭建开发环境](FAQ.zh-CN.md#installation)

提交问题时请说明程序版本、Windows 与 iOS 版本、连接方式、使用入口、复现步骤及预期结果。优先使用公开示例或合成坐标。请移除设备名称、标识、IP、密钥、含位置的日志和私人轨迹。[敏感问题请私下报告](SECURITY.md)。

## 本地检查

在已安装项目虚拟环境的源码根目录执行

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
git diff --check
```

浏览器回归为可选项目，需要 Chrome、Node.js 和 Node 能加载的 `playwright` 包。运行 `.\.venv\Scripts\python.exe -m tests.browser_server`。脚本使用无头浏览器、随机本地端口、模拟设备通道与临时轨迹库，无需密钥或手机。自动发现用例会等待真实计时器。

请保持改动范围清晰，为修复补充回归测试。Web 资源在 `trackplayer_assets`，文案请同步维护 `locales.json` 和 `python.json` 的两种语言。保持 API 错误与旧预设名称兼容。界面改动请检查键盘操作、明暗主题及中英文，附脱敏截图，并区分模拟检查与真机验证。

贡献沿用 GPL-3.0-or-later 许可证，请保留第三方声明。
