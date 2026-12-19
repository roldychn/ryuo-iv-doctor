# RYUO IV Doctor

[简体中文](README.zh-CN.md) · [Download](https://github.com/roldychn/ryuo-iv-doctor/releases/latest) · [Field notes](docs/field-notes.md) · [MIT](LICENSE)

**Does the cooler still answer the PC while its screen is black?** This little Python tool checks the Android display inside an ASUS ROG RYUO IV. It compares presented video frames, checks the backlight and looks for two specific crash signatures. It works alongside your existing display controller.

`diagnose` is read-only. Double-clicking the Windows launcher also runs only that check. Nothing gets uploaded. The tool does not control the pump, fans, BIOS or firmware.

| Environment | Evidence |
| --- | --- |
| Ubuntu + RYUO IV Standard, Android 13, V1.0.10 | Tested on one physical cooler. The workaround's stored value and live effect were verified. |
| Windows | Windows CPython and the launcher tested under Wine with simulated ADB. Native Windows USB and InfoHub behavior still need a hardware test. |
| Other builds, SLC and special editions | Unverified. Read-only checks may work if the USB and Android identity checks pass. Changes require the exact software fingerprint below. |

## Run a check

Use a recent [Python 3](https://www.python.org/downloads/) and Google's [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools). No pip dependencies. Extract the project ZIP first. Connect one cooler with its internal USB cable. Use an existing, authorized ADB connection. If the cooler does not expose ADB, stop here. This tool does not unlock devices or install drivers.

### Windows

With Python and `adb.exe` on PATH, double-click **Diagnose-Windows.cmd**. For a manual check, open PowerShell in the extracted folder. Adjust the path to the copy of Platform-Tools you installed.

```powershell
py -3 .\ryuo_doctor.py diagnose --adb "C:\platform-tools\adb.exe"
```

If you installed Python without the `py` launcher, use `python` in its place. The `--adb` option works with every command and can be omitted when ADB is on PATH.

### Linux

```bash
python3 ryuo_doctor.py
python3 ryuo_doctor.py diagnose --json
```

Run as your normal user with USB access. Use `--adb /absolute/path/to/adb` if needed. ADB may start its own local server. This tool never kills that server.

## Read the result

The following is an excerpt from a working display after a prior incident.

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

The last two lines count retained **historical** crash traces. They can stay nonzero after recovery. An empty or rotated buffer cannot rule out prior failures. Screen contents, paths, device serials, raw log lines and temperature values are excluded from the report.

| Result | What to check next |
| --- | --- |
| `video-moving` | The video surface presented new frames and the backlight reported a positive value. Check the physical panel if it still looks dark. |
| `player-moving-only` | The playback position changed, but frame presentation could not be verified. |
| `backlight-off` | Two backlight samples were zero. Check whether the PC intentionally put the cooler in standby. |
| `standby`, `screensaver` or `transition` | Wait for the normal transition to finish, then recheck. File size is only a hint for identifying the built-in clips. |
| `no-new-video-frame` or `homeui-absent` | Reapply the saved profile using your usual controller and check again. |
| `unknown` or `unavailable` | The observation was inconclusive. Check USB access, software version and whether a video is actually selected. |

An unchanged overlay is not proof of a fault. Some profiles have no overlay or only redraw when a value changes. A still-image profile can also be inconclusive.

## Optional actions

**Read [the evidence and limits](docs/field-notes.md) first.** A black panel by itself does not establish a media-service crash. No action is needed if the display works and you have no recurring issue. The commands below are separate choices. Replace `python` with `py -3` on Windows or `python3` on Linux as appropriate.

| Goal | Explicit command | Effect |
| --- | --- | --- |
| Test a narrowly scoped workaround for repeated matching crashes | `python ryuo_doctor.py apply --confirm` | Only when `Apply eligible` is `yes`. Changes an unset compatibility-transcoding flag to `false` on the cooler and verifies the live MediaProvider state. |
| Undo your own earlier successful apply | `python ryuo_doctor.py restore --originally-unset` | Deletes that one override and checks that the default is active again. Use only if you know the original setting was unset on this exact unit. |
| Wake a panel stuck in dark standby | `python ryuo_doctor.py wake --confirm` | Requires two matching dark standby samples and a final recheck. Sends a single PC-on broadcast and observes the result. You may need to reapply your InfoHub or Linux display profile. |

The workaround changes Android compatibility transcoding **for the whole cooler**. Media that needs conversion may stop working. Keep the original state for rollback. If the flag is already false, `apply` leaves it alone. This tool keeps no identifying receipt and cannot tell who set a pre-existing value. Never use `restore` to remove someone else's setting.

All changes require USB `0b05:1c76`, Android device `cm16`, SDK 33, firmware `V1.0.10` build `eng.server.20251229.092713`, HomeUI 1.7.6 and the inspected MediaProvider APK digest. The tool checks both the stored flag and the live gate. An explicit override or unknown policy prevents the flag change. No change is attempted on V1.0.11.

## Troubleshooting and contributions

- **Cooler not found** — Check that the display appears in the authorized [ADB device list](https://developer.android.com/tools/adb). On Windows, disconnect other ADB devices if the USB path is unavailable. Never post that list publicly.
- **The change could not be confirmed** — Run `diagnose` again. The tool never retries a write after a lost response.
- **Repeated USB disappearance or reboot** — A host-side tool cannot repair a kernel panic, power loss or broken hardware. Contact ASUS with a description of the failure.
- **Share a result** — [Open an issue](https://github.com/roldychn/ryuo-iv-doctor/issues/new/choose) with your cooler edition, host OS, controller version and a reviewed `diagnose --json` report. Please omit serial numbers, raw logs and screen captures.

Exit codes are `0` for observed video movement or a verified setting result, `1` for another panel state including inconclusive readings, and `2` for an error or refused request. A successful wake broadcast alone never counts as confirmed playback.

Run offline tests with `python -m unittest discover -s tests -v`. The shell fixture tests use Bash on Linux. The other tests run on both platforms. No cooler is needed.

This is an independent community project. ASUS has not endorsed it. No vendor binaries, firmware, videos or other media are bundled.
