#!/usr/bin/env python3
"""Inspect the Android display inside a ROG RYUO IV. Read-only by default."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from dataclasses import dataclass

VERSION = "0.1.0"
BUILD = "eng.server.20251229.092713"
FIRMWARE = "V1.0.10"
PROVIDER_SHA = "73f03423685ac33aada708fedde45d31eb2fa5bd1d3ab892be07265f131029f2"
SETTING = "storage_native_boot transcode_enabled"

# Every remote invocation rechecks the device. Nothing from the host's command
# line, filenames, or device inventory is interpolated into Android commands.
IDENTITY = r"""
[ "$(getprop ro.product.device)" = cm16 ] || exit 41
[ "$(getprop ro.product.model)" = cm16 ] || exit 41
[ "$(getprop sys.boot_completed)" = 1 ] || exit 42
g=/config/usb_gadget/g1
[ "$(cat "$g/idVendor" | tr A-F a-f)" = 0x0b05 ] || exit 41
[ "$(cat "$g/idProduct" | tr A-F a-f)" = 0x1c76 ] || exit 41
[ "$(pm path com.baiyi.homeui.hshomeui)" = package:/system/app/HomeUI/HomeUI.apk ] || exit 41
"""
# Only this exact combination was inspected on real hardware.
BUILD_CHECK = (
    r"""
[ "$(getprop ro.build.version.sdk)" = 33 ] || exit 43
[ "$(getprop ro.build.display.id)" = '@VERSION@' ] || exit 43
[ "$(getprop ro.build.version.incremental)" = '@BUILD@' ] || exit 43
dumpsys -t 2 package com.baiyi.homeui.hshomeui | grep -qE '^[[:space:]]*versionName=1\.7\.6[[:space:]]*$' || exit 43
apk=$(pm path com.android.providers.media.module | sed -n 's/^package://p')
case "$apk" in /apex/com.android.mediaprovider/priv-app/*/MediaProvider.apk) ;; *) exit 43 ;; esac
[ "$(sha256sum "$apk" | cut -d' ' -f1)" = '@SHA@' ] || exit 43
""".replace("@VERSION@", FIRMWARE)
    .replace("@BUILD@", BUILD)
    .replace("@SHA@", PROVIDER_SHA)
)

READ_POLICY = r"""
gate() {
  dumpsys -t 2 activity provider com.android.providers.media.module/com.android.providers.media.MediaProvider |
    sed -n 's/^[[:space:]]*isTranscodeEnabled=//p'
}
override() {
  a=$(getprop persist.sys.fuse.transcode_user_control) || return 1
  b=$(getprop persist.sys.fuse.transcode_enabled) || return 1
  [ -z "$a" ] && [ -z "$b" ]
}
"""
INSPECT = (
    READ_POLICY
    + r"""
printf 'firmware=%s\n' "$(getprop ro.build.display.id)"
printf 'android=%s\n' "$(getprop ro.build.version.sdk)"
printf 'config=%s\n' "$(device_config get storage_native_boot transcode_enabled)"
printf 'live=%s\n' "$(gate)"
if override; then echo explicit=0; else echo explicit=1; fi
if (
"""
    + BUILD_CHECK
    + r"""
); then echo matched=1; else echo matched=0; fi
echo done
"""
)

# Only counts leave the device. Require both frames within the same native
# crash and the two storage markers within the same HomeUI exception.
HISTORY = r"""
set -o pipefail || exit 45
logcat -b crash -d -v brief -t 5000 2>/dev/null | awk '
/^F\/DEBUG/ {
    who=$0
    sub(/\).*/, "", who)
    if (/pid: [0-9]+, tid:/) {
        provider[who]=($0 ~ />>> com[.]android[.]providers[.]media[.]module <<</)
        q[who]=0; f[who]=0
    }
    if (provider[who]) {
        if (/TranscodeHelperImpl[.]queryFileForTranscode/) q[who]=1
        if (/TranscodeHelperImpl[.]onFileOpen/) f[who]=1
        if (q[who] && f[who]) { m++; provider[who]=0 }
    }
}
/^E\/AndroidRuntime/ {
    who=$0
    sub(/\).*/, "", who)
    if (/FATAL EXCEPTION|Process: /) {
        home[who]=($0 ~ /Process: com[.]baiyi[.]homeui[.]hshomeui,/)
        space[who]=0; disconnected[who]=0
    }
    if (home[who]) {
        if (/MsgReceiverManager[.]getAvailableStorage/) space[who]=1
        if (/statvfs.*ENOTCONN/) disconnected[who]=1
        if (space[who] && disconnected[who]) { h++; home[who]=0 }
    }
}
END { print "lines=" NR+0; print "media=" m+0; print "storage=" h+0; print "done" }
'
"""

# Never return a clip name, path, screenshot, app list, or raw log to the host.
SAMPLE = r"""
ui=$(pidof com.baiyi.homeui.hshomeui)
echo "pid=$ui"
echo "level=$(cat /sys/class/backlight/backlight/brightness)"
echo "light=$(cat /sys/class/backlight/backlight/actual_brightness)"
echo "standby=$(stat -c %s /system/media/video/standby.mp4 2>/dev/null)"
echo "saver=$(stat -c %s /system/media/video/Screensaver.mp4 2>/dev/null)"
dumpsys -t 2 media.player | awk '
/media uri:/ {
    count++
    if (match($0, /length::[0-9]+/)) print "size=" substr($0,RSTART+8,RLENGTH-8)
}
/playback: pos\([0-9]+ms\), duration\([0-9]+ms\)/ {
    if (match($0,/pos\([0-9]+/)) print "position=" substr($0,RSTART+4,RLENGTH-4)
    if (match($0,/duration\([0-9]+/)) print "duration=" substr($0,RSTART+9,RLENGTH-9)
}
/Decoder infos by media types/ { ok=1 }
END { if (ok) print "players=" count+0 }
'
layers=$(dumpsys -t 2 SurfaceFlinger --list) || exit 44
frame() {
    [ -n "$2" ] || return 0
    dumpsys -t 2 SurfaceFlinger --latency "$2" | tail -8 |
    awk -v name="$1" 'NF == 3 && $2 > 0 && $2 < 9e18 {v=$2} END {if (v) print name "=" v}'
}
frame video "$(echo "$layers" | grep -F 'SurfaceView[com.baiyi.homeui.hshomeui/' | grep -F '(BLAST)' | tail -1)"
frame overlay "$(echo "$layers" | grep '^com[.]baiyi[.]homeui[.]hshomeui/.*MainActivity#' | tail -1)"
echo done
"""


class DoctorError(Exception):
    """Only controlled messages from this type may be shown to the user."""


def choose_transport(inventory: str, usb_serial: str | None = None) -> str:
    """Choose one online cm16, never the first available phone or emulator."""
    options = []
    for line in inventory.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "device":
            continue
        details = fields[2:]
        if "device:cm16" not in details or "model:cm16" not in details:
            continue
        if (
            ":" in fields[0]
            or fields[0].startswith("emulator-")
            or "._tcp" in fields[0]
        ):
            continue
        options.append((fields[0], details))
    if len(options) != 1:
        raise DoctorError(
            "Expected one online cm16 cooler. Check the USB connection, ADB access and driver."
        )
    serial, details = options[0]
    # Some Windows adb versions omit the USB path. Require adb's separate
    # single-USB selection to name the same transport. Never print its serial.
    if not any(d.startswith("usb:") and len(d) > 4 for d in details):
        if not usb_serial or usb_serial.strip() != serial or serial == "unknown":
            raise DoctorError(
                "Cannot verify a unique USB cooler. Disconnect other ADB devices."
            )
    ids = [d.split(":", 1)[1] for d in details if d.startswith("transport_id:")]
    if len(ids) != 1 or not re.fullmatch("[1-9][0-9]{0,8}", ids[0]):
        raise DoctorError(
            "No usable ADB transport ID. Use current Android SDK Platform-Tools."
        )
    return ids[0]


class Adb:
    def __init__(self, binary: str | None):
        self.path = find_adb(binary)
        inventory = self.run("devices", "-l")
        usb_serial = None
        if any(
            "device:cm16" in line and "usb:" not in line
            for line in inventory.splitlines()
        ):
            usb_serial = self.run("-d", "get-serialno")
        self.transport = choose_transport(inventory, usb_serial)

    def run(self, *args: str, timeout: int = 10) -> str:
        env = dict(os.environ)
        for key in (
            "ANDROID_SERIAL",
            "ADB_SERVER_SOCKET",
            "ANDROID_ADB_SERVER_ADDRESS",
            "ANDROID_ADB_SERVER_PORT",
            "ADB_TRACE",
            "ADB_SERVER_LOG_PATH",
        ):
            env.pop(key, None)
        env["ADB_LOCAL_TRANSPORT_MAX_PORT"] = "5554"
        try:
            p = subprocess.run(
                [self.path, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise DoctorError(
                "ADB unavailable or timed out. Check the cooler and retry."
            ) from None
        if p.returncode:
            messages = {
                41: "Cooler identity check failed. No further commands sent.",
                42: "The cooler has not finished booting.",
                43: "Unsupported build or changed media package. Writes blocked.",
                44: "Display diagnostics unavailable.",
                46: "Media settings changed or are overridden. Write refused.",
                47: "The display state changed. Wake request cancelled.",
            }
            raise DoctorError(
                messages.get(
                    p.returncode,
                    "ADB command failed. Check USB access and run diagnose again.",
                )
            )
        return p.stdout.decode("utf-8", "replace").replace("\r", "")

    def shell(self, fixed_command: str) -> str:
        return self.run("-t", self.transport, "shell", IDENTITY + fixed_command)


def find_adb(binary: str | None) -> str:
    if binary:
        path = Path(binary).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise DoctorError(
                "--adb requires the absolute path to the SDK adb executable."
            )
    else:
        # Never search the working directory implicitly, particularly on Windows.
        name = "adb.exe" if os.name == "nt" else "adb"
        dirs = [Path(d) for d in os.get_exec_path() if d and Path(d).is_absolute()]
        path = next(
            (
                d / name
                for d in dirs
                if (d / name).is_file() and os.access(d / name, os.X_OK)
            ),
            None,
        )
        if path is None:
            raise DoctorError(
                "ADB not found. Install Android SDK Platform-Tools or use --adb."
            )
    if os.name == "nt" and path.name.lower() != "adb.exe":
        raise DoctorError("Use the official adb.exe from Android SDK Platform-Tools.")
    return str(path.resolve())


def fields(data: str) -> dict[str, str]:
    lines = data.strip().splitlines()
    if not lines or lines[-1] != "done":
        raise DoctorError("Incomplete response from cooler.")
    out = {}
    for line in lines[:-1]:
        k, sep, v = line.partition("=")
        if not sep or k in out:
            raise DoctorError(
                "Ambiguous response from cooler. Retry with one active player."
            )
        out[k] = v.strip()
    return out


def number(d: dict[str, str], k: str) -> int | None:
    val = d.get(k, "")
    return int(val) if re.fullmatch(r"[0-9]{1,19}", val) else None


def policy(adb: Adb) -> dict:
    value = fields(adb.shell(INSPECT))
    fw = value.get("firmware", "")
    config = {"true": "true", "false": "false", "null": "unset"}.get(
        value.get("config"), "unknown"
    )
    live = {"true": True, "false": False}.get(value.get("live"))
    matched = (
        value.get("matched") == "1"
        and fw == FIRMWARE
        and number(value, "android") == 33
    )
    overridden = value.get("explicit") != "0"
    return {
        "firmware": fw
        if re.fullmatch(r"V?\d{1,3}\.\d{1,3}\.\d{1,3}", fw)
        else "unknown",
        "android_sdk": number(value, "android"),
        "tested_build": matched,
        "setting": config,
        "live_transcode": live,
        "override_or_unknown": overridden,
        "eligible_to_apply": matched
        and not overridden
        and config == "unset"
        and live is True,
    }


def history(adb: Adb) -> dict | None:
    try:
        h = fields(adb.shell(HISTORY))
    except DoctorError:
        return None
    if (
        not number(h, "lines")
        or number(h, "media") is None
        or number(h, "storage") is None
    ):
        return None
    return {
        "media_open_traces": number(h, "media"),
        "homeui_storage_traces": number(h, "storage"),
    }


@dataclass(frozen=True)
class Frame:
    pid: int
    light: int
    level: int
    kind: str
    size: int | None
    pos: int | None
    video: int | None
    overlay: int | None

    @classmethod
    def read(cls, adb: Adb) -> Frame:
        d = fields(adb.shell(SAMPLE))
        light, level, count = (number(d, k) for k in ("light", "level", "players"))
        pid = 0 if d.get("pid") == "" else number(d, "pid")
        if None in (light, level, pid, count) or count not in (0, 1):
            raise DoctorError(
                "Missing panel data or multiple players. Cannot assess playback."
            )
        size = number(d, "size")
        kind = "unknown"
        if count == 1 and size and number(d, "standby") and number(d, "saver"):
            if size == number(d, "standby"):
                kind = "standby"
            elif size == number(d, "saver"):
                kind = "screensaver"
            else:
                kind = "video"
        return cls(
            pid,
            light,
            level,
            kind,
            size,
            number(d, "position"),
            number(d, "video"),
            number(d, "overlay"),
        )


def moved(a: int | None, b: int | None) -> bool | None:
    return None if a is None or b is None else a != b


def compare(a: Frame, b: Frame) -> dict:
    consistent = a.pid == b.pid and a.kind == b.kind and a.size == b.size
    video = moved(a.video, b.video) if consistent else None
    overlay = moved(a.overlay, b.overlay) if consistent else None
    if not a.pid and not b.pid:
        state = "homeui-absent"
    elif not a.light and not b.light:
        state = "backlight-off"
    elif not consistent or not a.light or not b.light:
        state = "transition"
    elif b.kind in ("screensaver", "standby"):
        state = b.kind
    elif b.kind == "unknown" or a.pos is None or b.pos is None:
        state = "unknown"
    elif video is True:
        state = "video-moving"
    elif video is False:
        state = "no-new-video-frame"
    elif a.pos != b.pos:
        state = "player-moving-only"
    else:
        state = "unknown"
    return {
        "state": state,
        "source_hint": b.kind,
        "backlight_actual": b.light,
        "brightness_setting": b.level,
        "video_frames_changed": video,
        "overlay_frames_changed": overlay,
        "wake_candidate": bool(
            consistent and a.pid and state == "backlight-off" and b.kind == "standby"
        ),
    }


def observe(adb: Adb) -> dict:
    a = Frame.read(adb)
    for attempt in range(9):
        time.sleep(2)
        b = Frame.read(adb)
        report = compare(a, b)
        if report["wake_candidate"]:
            return report
        if "screensaver" not in (a.kind, b.kind):
            if (
                report["state"] not in ("unknown", "transition", "no-new-video-frame")
                or attempt >= 2
            ):
                return report
        a = b
    return report


def diagnose(adb: Adb) -> dict:
    # Preserve the useful parts of a report if an optional probe is restricted.
    device = policy(adb)
    events = history(adb)
    try:
        display = observe(adb)
    except DoctorError:
        display = {"state": "unavailable", "wake_candidate": False}
    return {
        "version": VERSION,
        "action": "diagnose",
        "host": {"win32": "windows", "linux": "linux"}.get(sys.platform, "other"),
        "device": device,
        "history": events,
        "display": display,
    }


def change(adb: Adb, restore: bool) -> dict:
    before = policy(adb)
    if not before["tested_build"] or before["override_or_unknown"]:
        raise DoctorError(
            "Unsupported build, override or unreadable setting. No changes."
        )
    action = "restore" if restore else "apply"
    if restore:
        if before["setting"] != "false" or before["live_transcode"] is not False:
            raise DoctorError(
                "Restore requires a false setting and a disabled live gate. No changes."
            )
        current, current_live, expected = "false", "false", "unset"
        operation = "device_config delete " + SETTING
    else:
        if before["setting"] == "false" and before["live_transcode"] is False:
            return {
                "version": VERSION,
                "action": action,
                "result": "already-disabled",
                "device": before,
            }
        if not before["eligible_to_apply"]:
            raise DoctorError(
                "Apply requires an unset flag and an enabled live gate. No changes."
            )
        current, current_live, expected = "null", "true", "false"
        operation = "device_config put " + SETTING + " false"

    # Check all prerequisites again on the same transport immediately before
    # the single change. Never retry a write when the reply was interrupted.
    command = (
        BUILD_CHECK
        + READ_POLICY
        + f"""
set -o pipefail || exit 46
override || exit 46
active=$(gate) || exit 46
[ "$active" = {current_live} ] || exit 46
original=$(device_config get {SETTING}) || exit 46
[ "$original" = {current} ] || exit 46
{operation}
"""
    )
    try:
        adb.shell(command)
        for _ in range(4):
            time.sleep(0.6)
            after = policy(adb)
            if (
                after["tested_build"]
                and not after["override_or_unknown"]
                and after["setting"] == expected
                and after["live_transcode"] is restore
            ):
                return {
                    "version": VERSION,
                    "action": action,
                    "result": "verified",
                    "device": after,
                }
    except DoctorError:
        pass
    raise DoctorError(
        "Unable to confirm the change. Run diagnose to inspect both values before doing anything else."
    )


# Never wake a healthy display, stop an app or change the active video.
# Require another independent check for a dark standby clip before broadcasting.
WAKE = (
    BUILD_CHECK
    + r"""
pidof com.baiyi.homeui.hshomeui >/dev/null || exit 47
s=$(stat -c %s /system/media/video/standby.mp4) || exit 47
[ -n "$s" ] && [ "$s" -gt 0 ] || exit 47
playing=$(dumpsys -t 2 media.player | sed -n 's/.*media uri:.*length::\([0-9]*\).*/\1/p')
[ "$s" = "$playing" ] || exit 47
[ "$(cat /sys/class/backlight/backlight/actual_brightness)" = 0 ] || exit 47
am broadcast --receiver-include-background -a android.intent.action.BY_PC_ON
"""
)


def wake(adb: Adb) -> dict:
    if not policy(adb)["tested_build"]:
        raise DoctorError("Wake is restricted to the inspected build.")
    panel = observe(adb)
    if not panel["wake_candidate"]:
        raise DoctorError("Wake requires two dark standby observations. Nothing sent.")
    if "Broadcast completed" not in adb.shell(WAKE):
        raise DoctorError("Wake response unavailable. Run diagnose before retrying.")
    time.sleep(2)
    panel = observe(adb)
    return {
        "version": VERSION,
        "action": "wake",
        "result": "broadcast-sent",
        "display": panel,
    }


def human(report: dict) -> str:
    lines = [f"RYUO IV Doctor  {VERSION}    {report['action']}"]
    if "host" in report:
        lines.append("Host                " + report["host"])
    if "result" in report:
        lines.append("Result              " + report["result"])

    def yes(v):
        return {None: "unknown", True: "yes", False: "no"}.get(v, "unknown")

    if "device" in report:
        d = report["device"]
        lines.extend(
            [
                f"Firmware            {d['firmware']}  (Android SDK {d['android_sdk'] or 'unknown'})",
                "Tested build        " + yes(d["tested_build"]),
                "Stored flag         " + d["setting"],
                "Transcode gate      " + yes(d["live_transcode"]),
                "Apply eligible      " + yes(d["eligible_to_apply"]),
            ]
        )
    if "display" in report:
        p = report["display"]
        lines.append("Playback            " + p["state"])
        if "backlight_actual" in p:
            lines.extend(
                [
                    "Source hint         " + p["source_hint"],
                    f"Backlight           {p['backlight_actual']} actual, {p['brightness_setting']} configured (different scales)",
                    "Video refreshed     " + yes(p["video_frames_changed"]),
                    "Overlay refreshed   " + yes(p["overlay_frames_changed"]),
                    "Wake eligible       " + yes(p["wake_candidate"]),
                ]
            )
    if "history" in report:
        h = report["history"]
        if h is None:
            lines.append("Crash buffer        unavailable or empty")
        else:
            lines.extend(
                [
                    f"Media open traces   {h['media_open_traces']}",
                    f"HomeUI storage      {h['homeui_storage_traces']}",
                    "Counts are historical matches in the retained crash buffer.",
                ]
            )
        lines.append("Read-only check. No settings or display state changed.")
    if report["action"] == "wake":
        lines.append("Reapply your saved profile in the host controller if needed.")
    if report.get("result") == "verified" and report["action"] == "apply":
        lines.append(
            "The flag was originally unset. To undo, use restore --originally-unset."
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "action",
        nargs="?",
        default="diagnose",
        choices=["diagnose", "apply", "restore", "wake"],
    )
    parser.add_argument(
        "--adb",
        metavar="PATH",
        help="Absolute path to Google Platform-Tools adb or adb.exe",
    )
    parser.add_argument(
        "--json", action="store_true", help="Output a minimal JSON report"
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm an explicit apply or wake request",
    )
    parser.add_argument(
        "--originally-unset",
        action="store_true",
        help="Confirm this cooler had an unset flag before apply",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    try:
        if args.confirm != (
            args.action in ("apply", "wake")
        ) or args.originally_unset != (args.action == "restore"):
            raise DoctorError(
                "Use diagnose alone, apply --confirm, wake --confirm, or restore --originally-unset."
            )
        adb = Adb(args.adb)
        if args.action == "diagnose":
            report = diagnose(adb)
        elif args.action == "wake":
            report = wake(adb)
        else:
            report = change(adb, args.action == "restore")
        print(
            json.dumps(report, indent=2, sort_keys=True) if args.json else human(report)
        )
        if (
            args.action in ("wake", "diagnose")
            and report["display"]["state"] != "video-moving"
        ):
            return 1
        return 0
    except DoctorError as error:
        if args.json:
            print(json.dumps({"version": VERSION, "error": str(error)}))
        else:
            print(f"RYUO IV Doctor: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
