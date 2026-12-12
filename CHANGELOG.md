# Changelog · 更新记录

## 0.12.0 · 2026-12-12

Direct Wi-Fi playback now retries a closed location channel once at the failed point, with the same paired phone and IP. A second failure ends playback and triggers cleanup.

Wi-Fi 直连播放时，如果设备通道关闭，程序会在原地址重新核对同一台已配对手机，重试当前点一次。再次失败则结束播放并尝试清除模拟。

Cumulative changes since the public v0.6.0 release. Local milestones below do not imply separate public releases.

相对公开版 v0.6.0 的累计更新。以下本地里程碑不代表单独发布过的版本。

| Milestone | Changes | 主要变化 |
| --- | --- | --- |
| 0.12 | English and Simplified Chinese, redesigned workspace, keyboard menus, device rediscovery, browser drafts, recent tracks, bulk deletion and setup checks | 中英双语、工作区重构、键盘菜单、设备重新发现、浏览器草稿、最近使用、批量删除与安装检查 |
| 0.11 | Live playback progress, reconnection snapshots, safer imports, stale source rejection, search and sorting | 实时进度、重连快照、导入失败保护、过期轨迹校验、搜索排序 |
| 0.10–0.10.2 | Bundled Leaflet, offline grid, worldwide street map, AMap, optional satellite tiles, draggable range handles, zoom and antimeridian fixes | 内置 Leaflet、离线网格、全球与高德底图、可选卫星混合图、拖动裁剪、缩放和跨经线修复 |
| 0.7–0.9 | Range playback and saving, trusted Wi-Fi and IP reconnection, per-device session locks, pending clear status, reusable Windows launcher | 区间播放与另存、Wi-Fi 与 IP 重连、设备会话互斥、待清除状态、Windows 启动复用 |

Existing configuration and library formats are retained. Stop any older local service before upgrading. Verify device location after stopping simulation.

原有配置和轨迹库格式保留。升级前请关闭旧服务。停止模拟后请在手机上核实定位。

## [0.6.0](https://github.com/Mingle180/Track-Player/releases/tag/v0.6.0)

Public baseline for this comparison. / 本次对比的公开基线。
