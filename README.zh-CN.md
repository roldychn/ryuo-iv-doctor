# RYUO IV Doctor 水冷屏诊断工具

[English](README.md) · [下载最新版](https://github.com/roldychn/ryuo-iv-doctor/releases/latest) · [实机排查记录](docs/field-notes.md) · [MIT 许可](LICENSE)

**电脑还能识别水冷头，屏幕却黑了？** 这款工具会直接查看华硕 ROG RYUO IV 冷头内部的 Android 系统，检查背光、视频出帧、温度图层和两类崩溃记录。

默认只读。Windows 双击入口也只做检查。工具不上传任何数据，不调水泵和风扇，不刷固件，不改 BIOS。原有 InfoHub 或 Linux 显示程序仍负责播放视频和上报温度。

| 环境 | 验证情况 |
| --- | --- |
| Ubuntu 与 RYUO IV 标准版，Android 13，固件 V1.0.10 | 已在一台真机上验证诊断，并确认修改后的设置与媒体服务实际状态一致 |
| Windows | 已用 Wine 运行 Windows 版 Python 和双击入口，ADB 使用模拟设备。原生 Windows 的 USB 连接和 InfoHub 联动尚待实机验证 |
| 其他固件、SLC 和联名版本 | 尚未验证。通过设备识别时可尝试只读诊断。修改操作要求精确匹配下文列出的软件版本 |

## 先检查

准备新版 [Python 3](https://www.python.org/downloads/) 和 Google 官方 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)，无需安装第三方 Python 包。解压项目，确认冷头的主板 USB 线已连接，且本机有权通过 ADB 访问冷头。若设备没有开放 ADB，请到此为止。工具不会解锁设备或安装驱动。

### Windows

如果 Python 和 `adb.exe` 已在 PATH 中，直接双击 **Diagnose-Windows.cmd**。也可以在解压目录打开 PowerShell，按实际安装位置替换下面的路径。

```powershell
py -3 .\ryuo_doctor.py diagnose --adb "C:\platform-tools\adb.exe"
```

若没有 `py` 启动器，可用 `python`。所有命令都支持 `--adb` 参数。如果 ADB 已在 PATH 中，可以省略这个参数。

### Linux

```bash
python3 ryuo_doctor.py
python3 ryuo_doctor.py diagnose --json
```

使用拥有 USB 访问权限的普通账户。需要时加上 `--adb /实际路径/adb`。ADB 可能启动自身的本地服务，工具不会关闭其他程序正在使用的 ADB 服务。

## 如何看结果

下面是实机恢复后一次正常播放的部分输出。

```text
Firmware            V1.0.10  (Android SDK 33)
Tested build        yes
Stored flag         false
Transcode gate      no
Playback            video-moving
Backlight           12 actual, 255 configured (different scales)
Video refreshed     yes
Overlay refreshed   yes
Media open traces   4
HomeUI storage      3
```

- `video-moving` 表示视频图层有新画面，背光读数也大于零。若肉眼看起来仍然是黑屏，需要继续检查面板。`player-moving-only` 仅能确认播放进度在走。
- `backlight-off` 表示两次背光读数都为零。先确认电脑是否有意让冷头待机。亮度设定值和实际背光计数量程不同，示例中的 255 和 12 可以同时正常。
- `standby`、`screensaver`、`transition` 分别提示待机、屏保和画面切换。工具根据文件大小推测原厂视频类型。可等切换结束再查一次。
- `no-new-video-frame` 或 `homeui-absent` 表示未观察到视频出帧或显示应用未运行。可先用原来的控制软件重新应用已保存的屏幕方案。
- `unknown` 或 `unavailable` 表示证据不足。请检查 USB 权限、固件版本和当前画面是否确实是视频。静态壁纸、没有温度栏或数值不变都可能影响判断。

最后两项是冷头当前仍保留的**历史崩溃记录**。恢复以后数字仍可能非零。日志轮转后数字变小也不能说明从未发生故障。报告不包含原始日志、序列号、文件名、截图或实际温度。

## 需要时再操作

**只看到黑屏并不能确定是媒体服务崩溃。** 请先阅读[排查记录与局限](docs/field-notes.md)。若设备正常且没有反复故障，无需改动。以下三条命令按需选择，不能按顺序全跑一遍。在 Windows 可将 `python` 换成 `py -3`，Linux 可换成 `python3`。

| 目的 | 命令 | 操作 |
| --- | --- | --- |
| 反复遇到符合特征的崩溃，尝试绕开出错查询 | `python ryuo_doctor.py apply --confirm` | 仅在 `Apply eligible` 为 `yes` 时，把冷头未指定的兼容性转码开关改为 `false`，并核对媒体服务实际状态 |
| 撤销自己刚才应用的设置 | `python ryuo_doctor.py restore --originally-unset` | 仅当你确定这台冷头最初的值为 `unset` 时使用。删除这一项覆盖值，确认默认状态已恢复 |
| 屏幕卡在黑色待机片 | `python ryuo_doctor.py wake --confirm` | 连续两次确认待机且背光为零，发出命令前再复核。只发送一次电脑开机通知，随后验证画面。必要时仍需在 InfoHub 或 Linux 控制程序里重新应用原方案 |

兼容性转码开关作用于**整个冷头**。依赖转换的其他媒体可能无法正常播放。`apply` 遇到已经关闭的设置不会重复写入。工具不保存设备身份，无法判断已有设置是谁做的。请保留原始状态，不要随意撤销已有设置。

执行修改前必须同时匹配 USB `0b05:1c76`、Android 型号 `cm16`、SDK 33、固件 `V1.0.10`、构建号 `eng.server.20251229.092713`、HomeUI 1.7.6 和已核对的 MediaProvider 安装包摘要。存在明确的其他设置、读取不到状态或版本变化时，不会覆盖转码设置。V1.0.11 不开放修改。

## 如果还不正常

- 找不到冷头时，检查现有的 [ADB 连接](https://developer.android.com/tools/adb)。若 Windows 获取不到 USB 路径，请先断开其他 ADB 设备。别把完整的设备列表贴到网上。
- 写入后没有收到确认时，先重新运行 `diagnose`。工具不会盲目重试写入。
- 如果冷头反复整机重启或 USB 长时间消失，建议联系华硕售后。此工具无法修复内核崩溃、断电或硬件故障。
- 欢迎[提交反馈](https://github.com/roldychn/ryuo-iv-doctor/issues/new/choose)。请附冷头版本、电脑系统、控制软件版本及检查过的 `diagnose --json` 输出。不要附序列号、原始日志或屏幕截图。

退出码 `0` 表示观察到视频出帧，或已核对设置操作的结果。`1` 表示其他画面状态或无法确认。`2` 表示出错或拒绝执行。收到唤醒通知的回执后，仍需观察到视频实际出帧才会返回 `0`。

运行 `python -m unittest discover -s tests -v` 可离线自测。Linux 上的 Shell 模拟测试需要 Bash。其余测试可在两个平台运行，均无需连接冷头。

本项目由社区独立开发，未经华硕官方背书。仓库不附带厂商二进制文件、固件或视频素材。
