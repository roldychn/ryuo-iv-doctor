# When USB still answers and the screen is black

[English quick start](../README.md) · [中文使用说明](../README.zh-CN.md) · [中文摘要](#中文摘要)

This is a case study from one **ROG RYUO IV Standard** running Android 13, V1.0.10, HomeUI 1.7.6. The host ran Ubuntu. All counts are observations from this unit. A dark panel can have several causes.

## The missing signal

The host was sending temperature updates and receiving USB HID acknowledgements. The cooler had already restarted HomeUI, its display application. The media player was at the black end of the built-in standby clip, with the actual backlight reading at zero. Reapplying the display configuration brought the video back.

A USB acknowledgement says little about which frames reached the screen. Doctor checks the player's position, the last presented frame on the HomeUI video surface, the overlay surface and the actual backlight. Each field has limits. Frame timestamps can advance even when the content looks black. Backlight counters are driver-specific. A static overlay can legitimately remain unchanged.

## What the crash records showed

| Observation | Interpretation |
| --- | --- |
| Five native MediaProvider crashes passed through `TranscodeHelperImpl.onFileOpen` and `queryFileForTranscode`. Four shared the same failure location. | This file-open query was a repeated common path. The stack does not establish that a video was being converted. |
| At least three were followed by a HomeUI exception in `MsgReceiverManager.getAvailableStorage`. The shared-storage query failed with `statvfs` and `ENOTCONN`. | A display application can fail while the separate HID endpoint stays responsive. |
| A separate kernel panic included `selinux_inode_getattr` and `vfs_statx`. The cooler subsequently rebooted. | Its relationship to the media crashes remains unknown. This tool cannot fix a kernel panic. |

The five native crashes were established using additional device-side records. The read-only CLI found **four** matching media traces and **three** matching storage traces in the retained Android crash buffer. It processes up to 5,000 crash-buffer lines on the device and sends only aggregate counters to the host. Logs rotate and stack formats vary. Neither a zero count nor a nonzero count proves the cause of today's issue. The tool does not extract tombstones.

## Why the workaround is narrow

In the inspected MediaProvider package, `onFileOpen` returns before the metadata query when the compatibility-transcoding gate is disabled. The [corresponding Android 13 source](https://android.googlesource.com/platform/packages/providers/MediaProvider/+/refs/tags/android-13.0.0_r75/src/com/android/providers/media/TranscodeHelperImpl.java#1076) shows the check. See also [Android's overview of compatible media transcoding](https://source.android.com/docs/core/media/media-transcoding).

| On the inspected unit | Before | After |
| --- | --- | --- |
| `storage_native_boot/transcode_enabled` | unset | false |
| MediaProvider live `isTranscodeEnabled` | true | false |
| Native H.264 playback | available | verified moving |

The flag affects compatibility conversion on the cooler, including apps other than HomeUI. The PC's video settings are unaffected. Use it only if the trade-off is acceptable. The tool checks for explicit overrides and rechecks the version, setting and live gate in the same ADB shell invocation as the change. These checks reduce the chance of a conflict. Avoid changing the same setting concurrently in another tool.

The inspected MediaProvider APK has SHA-256 `73f03423685ac33aada708fedde45d31eb2fa5bd1d3ab892be07265f131029f2`. The APK in the [official V1.0.11 package](https://rog.asus.com/cooling/cpu-liquid-coolers/rog-ryuo/rog-ryuo-iv-360-argb/helpdesk_bios/) had the same digest. HomeUI and the kernel build did change. The storage method and exception handling inspected in HomeUI still had the same behavior. Overall behavior on V1.0.11 remains unverified. Changes remain disabled on that version.

## What was tested

- On the physical cooler, the stored setting and live gate were checked independently. A native H.264 video looped four times in a measurement window of just over 12 minutes. Two short factory screensaver inserts returned to the main video. The panel stayed lit. This short test cannot establish long-term reliability.
- A separate host display controller recovered the saved profile after a deliberate HomeUI restart. That controller is **not bundled**. Doctor does not run in the background, continuously send temperatures, upload media, restart applications or take over InfoHub. Its optional `wake` action is a single PC-on broadcast. Full restoration can require reapplying the profile from the controlling app.
- The standalone CLI was verified read-only against the physical cooler. Apply, rollback, wake and unexpected state changes were tested using isolated fixtures. The device was not deliberately crashed, power-cycled or flashed.
- Linux tests used CPython 3.11, 3.12 and 3.14. Windows CPython 3.12 ran under Wine with a simulated ADB executable. Tests included a path containing spaces, Windows line endings, USB selection without a reported port and the double-click launcher. A native Windows PC and InfoHub remain unverified.

## Can this happen on Windows?

The media service and HomeUI run inside the cooler. A host change alone does not exclude the same device-side failure. Windows users have reported [a display visible in Device Manager while InfoHub reports a disconnection](https://rog-forum.asus.com/t5/all-in-one-cooling/rog-ryuo-iv-slc-360-argb-quot-lcd-not-connected-quot/m-p/1136802) and [connected displays missing telemetry](https://rog-forum.asus.com/t5/all-in-one-cooling/rog-ryuo-iv-360-show-no-infomation-after-updating-latest/m-p/1141159). Those reports describe symptoms. They do not confirm this crash path.

If you can reproduce a problem, run `diagnose --json` before reapplying your profile and again after. Include the host OS, controller version, cooler edition and the visible symptom. Please review both summaries before sharing. Keep device identifiers and raw logs private.

## 中文摘要

在一台 RYUO IV 标准版上，电脑仍能收到 USB 回执，但冷头内的显示应用已经退出并重新启动，播放器停在原厂待机片的黑色尾帧，背光为零。5 次媒体服务崩溃都经过同一条文件打开查询，至少 3 次随后出现显示应用读取共享存储失败。工具只读取当前保留的崩溃缓冲区，因此示例里显示 4 次和 3 次。

关闭兼容性转码开关后，已核对冷头媒体服务确实会跳过这条查询。实机播放测试跨过 4 次循环、2 次原厂屏保。该观察窗口只有十多分钟，无法证明今后不再发生故障。另一次内核崩溃的原因仍未确认。

同一类显示异常也可能出现在 Windows。原生 Windows 下的 USB 和 InfoHub 联动尚待实机验证，不能凭相似症状判定根因。这个工具按需运行，不常驻，不接管温度和视频。原来的控制软件仍负责恢复完整屏幕方案。
