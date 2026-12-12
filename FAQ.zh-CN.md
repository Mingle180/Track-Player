# Track Player 常见问题

[返回首页](README.zh-CN.md) · [English](FAQ.md)

<a id="installation"></a>
## 安装、升级与卸载

**如何确认版本？** 打开「设置 → 通用」，或运行 `.\.venv\Scripts\python.exe -m pip show track-player`。本说明适用于 0.12.0 源码。GitHub 默认分支与发布压缩包可能不同，请核对 `pyproject.toml` 中的版本。本项目从源码安装。

**如何手动安装？** 在解压后的项目文件夹中打开 PowerShell。首次安装按顺序执行。如果已有本项目的虚拟环境，跳过第一行。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\trackplayer-web.exe --reuse
```

- 找不到 `py` 时试试 `python --version`。若为 3.10 或更新版本，可用 `python` 替代 `py -3`。缺少 Tk 时，用 Python 安装程序补装 Tcl/Tk。Web 端可以独立运行。
- 安装脚本遇到已有环境只检查，不自动重装。若上次安装中断，先核对项目目录和网络，再执行上面的 pip 命令。用 `-m pip check` 检查依赖。无需在 PowerShell 中激活环境。
- 升级前先停止模拟，在手机地图中确认位置，然后在服务窗口按 Ctrl+C。备份 `%USERPROFILE%\.trackplayer`。将新版解压到新目录，运行安装脚本。使用 Git 时请先保存本地修改，更新源码后重新执行 pip 安装命令。保留浏览器配置文件和端口才能继续访问草稿。
- 卸载时先关闭程序，备份自行放入的文件，再移除本项目专用目录。移除项目虚拟环境会保留独立的用户目录及浏览器数据。
- 如果 8799 端口被占用，先关闭旧服务，或执行 `.\.venv\Scripts\trackplayer-web.exe --port 8801`。关掉网页不会停止服务。再次双击启动脚本会复用兼容的实例。

<a id="connection"></a>
## 设备连接

**找不到手机怎么办？** 确认 Apple Mobile Device Service 正在运行。先用可传输数据的 USB 线连接，解锁并信任电脑。在「设置 → 隐私与安全性」开启开发者模式，重启确认后刷新设备。本版主要面向 iOS 17.4 及以上版本，较早系统请先查看 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 的兼容说明。

**如何用 Wi-Fi？** 通过 USB 选中已信任的手机，在「连接设置」点「启用 Wi-Fi 连接」并确认。让两台设备加入同一局域网，拔掉 USB 后刷新。如发现失败，在设备设置中输入手机的局域网 IPv4 地址。程序会将上次成功的 IP 与配对设备身份核对。IP 变动或配对失败时可重新接入 USB。同一台手机优先使用 USB。

**为什么没有一直扫描？** 设备设置可选 15 秒、30 秒或手动。切到后台、菜单或设置打开、播放期间会暂停自动扫描。发现设备不会自动播放、修改 Wi-Fi 设置或清除模拟。同一设备不能由多个会话同时控制。

**真实定位恢复了吗？** 停止操作会向设备发出命令。若提示待清除，请重连同一台设备，点「清除模拟」，然后在「地图」中确认位置。核实前请勿依赖该设备定位。暂停、关网页和到达终点都会保留模拟的可能性。

## 操作、坐标与脚本

- **Alt+P** 播放、暂停或继续，**Alt+S** 停止，**Alt+R** 在播放中停止、空闲时发送清除命令。绘制时按 Ctrl+Z 撤销一点，Esc 退出菜单或地图选点。
- 标准 GPX 使用 WGS-84。只有源轨迹本身使用 GCJ-02 时，才在高级参数中勾选转换。底图选择独立于源坐标系。倍速需要每个点都有时间戳。采样超过一百万点时，减少循环次数或提高速度。
- 在 [JSON 脚本](examples/legs_demo.json) 中，移动段的 `to_m` 是从起点算起的累计米数，必须严格递增，`speed` 单位为米/秒。停留时长 `seconds` 为正整数，可选以米为单位的抖动标准差 `jitter` 及整数随机种子 `seed`。最后一个移动段决定路线终点。裁剪保留边界上的停留，列出区间外的停留。另存区间会生成独立的 WGS-84 GPX。
- 下面是独立的命令行示例，按需在测试设备上单条执行。有多台手机时为操作加上 `--udid <UDID>`。信任后可给 devices、play 或 clear 加上 `--wifi-host <IP>`。交互播放时回车停止，输入 p 再回车可暂停或继续。

```powershell
.\.venv\Scripts\trackplayer.exe --lang zh-CN devices
.\.venv\Scripts\trackplayer.exe play examples/Embarcadero.geojson --preset Run --duration 30
.\.venv\Scripts\trackplayer.exe play examples/pku54_loop.gpx --script examples/legs_demo.json
.\.venv\Scripts\trackplayer.exe clear
.\.venv\Scripts\trackplayer-gui.exe --lang zh-CN
```

**怎样设置默认值？** 将需要的字段合并到 `%USERPROFILE%\.trackplayer\config.json` 中。预设列表会替换默认列表，支持原来的中文名称，自定义名称优先。CLI 和 Tk 语言依次读取命令开头的 `--lang`、`TRACKPLAYER_LANG`、配置文件和系统语言。Web 首次使用浏览器语言，之后单独记住「设置 → 通用 → 语言」。

```json
{
  "language": "zh-CN",
  "speed_presets": [{"label": "步行", "kmh": 5}, {"label": "跑步", "kmh": 10}],
  "default_speed_mps": 3.0,
  "default_scale": 2.0,
  "default_repeat": 1,
  "state_save_interval_s": 5
}
```

<a id="privacy"></a>
## 存储、草稿与地图

- 轨迹库文件、脚本和坐标系存放在 `.trackplayer/tracks`。选择「保存当前轨迹」新建条目。「更新当前条目」经确认后写回当前条目的设置与分段。删除不可撤销。全选作用于当前筛选结果，删除前请核对跨筛选的选中总数。失败项会保留选中，方便重试。
- 上次位置、连接地址及清除状态可能保存在 `.trackplayer` 下，包括 `state.json` 与 `wifi.json`。请保护用户目录与日志。
- 同一浏览器来源的 IndexedDB 只保存最近一份草稿，稍作停顿后写入。新编辑可能替换旧草稿。恢复时会单独导入副本，不会启动播放。重要结果请存到轨迹库。可在草稿栏或通用设置中放弃草稿。编辑过程中放弃还会关掉自动保存。隐私浏览、清除站点数据、更换端口或配置文件都可能导致草稿不可用。
- 离线模式使用本地网格。在线模式会请求当前视野的瓦片。选择卫星混合图可输入自备的 MapTiler 密钥，也可在同一面板移除。密钥存在浏览器本地，请求卫星瓦片时发送给 MapTiler。加载失败时会退回道路底图或网格。

可复现的问题请参阅[贡献指南](CONTRIBUTING.zh-CN.md)。涉及隐私和安全的问题请查看[安全说明](SECURITY.md)。
