# <img src="trackplayer_assets/logo.svg" width="36" alt=""> Track Player

**在 Windows 上让 iPhone 沿 GPX、KML 或 GeoJSON 轨迹模拟定位。** 测试你的应用如何绘制路线、记录行程、处理途中停留。无需 Mac、越狱或修改应用代码。

[English](README.md) · **简体中文**　|　Windows 10/11 · Python 3.10+ · [GPL-3.0-or-later](LICENSE)

[![Windows 测试](https://github.com/Mingle180/Track-Player/actions/workflows/windows.yml/badge.svg?branch=master)](https://github.com/Mingle180/Track-Player/actions/workflows/windows.yml)　**[下载 0.12.0 预览版源码 (ZIP)](https://github.com/Mingle180/Track-Player/archive/refs/heads/master.zip)**

![Track Player 在地图上预览旧金山滨水区的 GeoJSON 轨迹](docs/web-012-map-zh.png)

*截图使用模拟设备与[旧金山滨水区合成示例](examples/Embarcadero.geojson)。地图 © [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)。*

## 先试试地图

不接手机也可以导入、绘制、裁剪和保存轨迹。地图工作区在本机浏览器中运行。下列步骤适用于 0.12.0 源码。

1. 安装 [Windows 版 Python](https://www.python.org/downloads/windows/)，选择 3.10 或更高版本，保留 Python 启动器和 pip。
2. 在 [GitHub 仓库](https://github.com/Mingle180/Track-Player) 点击 **Code → Download ZIP**。将整个压缩包解压到可写入的文件夹，确认里面有 `Setup Track Player.cmd`。
3. 双击 **Setup Track Player.cmd**。首次安装需要联网，脚本会在项目内创建 `.venv`，通过 pip 安装程序及依赖。已有环境只做检查。
4. 双击 **Start Track Player.cmd**，保留打开的终端窗口。浏览器会打开[本地工作区](http://127.0.0.1:8799/)。下次直接双击这个启动文件即可。
5. 点「选择轨迹」，打开 `examples/Embarcadero.geojson`。试着点「裁剪区间」，拖动端点，再点「另存为新轨迹」。原文件会保留。

找不到启动文件、使用旧版或想用命令行安装，请看[安装与升级](FAQ.zh-CN.md#installation)。

## 连接 iPhone

安装带有 Apple Mobile Device Support 的 [Windows 版 iTunes](https://www.apple.com/itunes/)。本版主要面向已启用开发者模式的 iOS 17.4 及以上设备。解锁手机，通过 USB 连接并信任电脑。如发现多台设备，请先选中目标手机。[Wi-Fi 设置与连接排查](FAQ.zh-CN.md#connection)

**模拟定位会影响整台设备上使用位置的应用。** 请使用你有权控制的测试机。选择速度，点「播放」。暂停期间位置保持不变。到达终点后会保持末点，直到手动停止或达到时长上限。点「停止模拟」后，请在手机「地图」中核对实际位置。如果提示待清除，重新连接原手机并点「清除模拟」。发送命令后，应用无法确认真实定位是否恢复。

## 复现一次测试行程

| 想做的事 | 操作 |
| --- | --- |
| 回放记录 | 打开 GPX、KML 或 GeoJSON。选择预设或定速，有完整时间戳时还可以按倍速播放。 |
| 模拟途中停留 | 开启「分段与停留」，依次添加移动、停留和移动到终点。点击段名可以在地图上定位。 |
| 重复测试局部路段 | 选择「裁剪区间 → 播放区间」。在「高级参数」设置循环、坐标系和时长。 |
| 离线编辑 | 开启「离线预览」，在线瓦片会换成本地网格。程序内置 Leaflet。 |
| 接着编辑 | 恢复此浏览器的最近一份草稿，或把命名条目保存到「轨迹库」。多选时可按住 Shift 连选。 |

![分段与停留编辑器，地图颜色与段号对应](docs/web-012-legs-zh.png)

*使用模拟设备。[深色播放界面](docs/web-012-play-en.png) · [区间裁剪](docs/web-012-trim-en.png) · [轨迹库多选](docs/web-012-library-zh.png)*

## 适用范围与隐私

- 仅模拟 GPS 坐标，不产生步数、运动传感器或其他硬件信号。本版未完成较早 iOS 版本和 iPad 的兼容验证。
- 服务只监听本机回环地址。轨迹库、上次坐标和连接信息可能保存在 `%USERPROFILE%\.trackplayer` 下。草稿、偏好与可选的 MapTiler 密钥存放在浏览器中。建议使用个人 Windows 账户和可信的浏览器配置文件。
- 在线地图会向 OpenStreetMap、高德或 MapTiler 请求当前视野的瓦片。卫星混合图需要自备密钥。[地图与数据管理](FAQ.zh-CN.md#privacy)

## 项目文档

[常见问题与命令行示例](FAQ.zh-CN.md) · [更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.zh-CN.md) · [报告安全问题](SECURITY.md)

项目使用 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 与 [Leaflet](trackplayer_assets/leaflet/LICENSE)，按 [GPL-3.0-or-later](LICENSE) 分发。仅用于经授权的测试和轨迹回放。
