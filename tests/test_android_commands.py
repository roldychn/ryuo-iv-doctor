"""Exercise the actual shell expressions against local fixtures. No Android required."""

import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

import ryuo_doctor as dr


# Shell builtins shadow Android-specific commands, including writes. The only
# external utilities used by the tested fragments are text filters.
STUB = r"""
getprop() {
    case "$1" in
      ro.product.device|ro.product.model) echo "$MODEL" ;;
      sys.boot_completed) echo "$BOOTED" ;;
      ro.build.version.sdk) echo 33 ;;
      ro.build.display.id) echo "$FIRMWARE" ;;
      ro.build.version.incremental) echo "$BUILD" ;;
      persist.sys.fuse.transcode_user_control) echo "$CONTROL" ;;
      persist.sys.fuse.transcode_enabled) echo "$PROP" ;;
      *) return 1 ;;
    esac
}
cat() {
    case "$1" in
      */idVendor) echo "$VID" ;;
      */idProduct) echo "$PID" ;;
      */actual_brightness) echo "$LIGHT" ;;
      */brightness) echo 255 ;;
      *) return 2 ;;
    esac
}
pm() {
    case "$2" in
        com.baiyi.homeui.hshomeui) echo package:/system/app/HomeUI/HomeUI.apk ;;
        com.android.providers.media.module) echo package:/apex/com.android.mediaprovider/priv-app/sample/MediaProvider.apk ;;
        *) return 1 ;;
    esac
}
sha256sum() { printf '%s  placeholder\n' "$DIGEST"; }
device_config() {
    case "$*" in
        "get storage_native_boot transcode_enabled") echo "$VALUE"; return "$READ_STATUS" ;;
        "put storage_native_boot transcode_enabled false") echo APPLY ;;
        "delete storage_native_boot transcode_enabled") echo RESTORE ;;
        *) return 10 ;;
    esac
}
dumpsys() {
    case "$*" in
        *package*) echo "   versionName=$UI" ;;
        *provider*) echo "   isTranscodeEnabled=$LIVE" ;;
        *media.player*) echo "    media uri: file/fd::8,offset::0,length::$LENGTH"
                         echo '     playback: pos(1416ms), duration(180000ms)'
                         echo 'Decoder infos by media types:' ;;
        *--list*) echo 'SurfaceView[com.baiyi.homeui.hshomeui/MainActivity](BLAST)#2'
                  echo 'com.baiyi.homeui.hshomeui/MainActivity#1' ;;
        *--latency*) echo '16666666'; echo '123 777 321'; echo '456 9223372036854775807 555' ;;
        *) return 11 ;;
    esac
}
stat() { case "$*" in *standby*) echo 15 ;; *Screensaver*) echo 9 ;; *) return 1 ;; esac; }
pidof() { echo 88; }
am() { [ "$*" = 'broadcast --receiver-include-background -a android.intent.action.BY_PC_ON' ] || exit 14; echo WAKE; }
logcat() { [ -n "$HISTORY" ] || return 0; printf '%s\n' "$HISTORY"; }
"""
RAW_LOG = """
F/DEBUG   ( 100): pid: 1, tid: 2, name: example >>> com.android.providers.media.module <<<
F/DEBUG   ( 100):   TranscodeHelperImpl.queryFileForTranscode
F/DEBUG   ( 100):   TranscodeHelperImpl.onFileOpen
F/DEBUG   ( 100):   TranscodeHelperImpl.onFileOpen
F/DEBUG   ( 101): pid: 1, tid: 2, name: example >>> com.android.providers.media.module <<<
F/DEBUG   ( 101):   TranscodeHelperImpl.queryFileForTranscode
F/DEBUG   ( 102):   TranscodeHelperImpl.onFileOpen
E/AndroidRuntime(  123): FATAL EXCEPTION: main
E/AndroidRuntime(  123): Process: com.baiyi.homeui.hshomeui, PID: 123
E/AndroidRuntime(  123):     at MsgReceiverManager.getAvailableStorage(MsgReceiverManager.java:439)
E/AndroidRuntime(  123): Caused by: statvfs failed: ENOTCONN
E/AndroidRuntime(  234): Process: com.other, PID: 234
E/AndroidRuntime(  234):     at MsgReceiverManager.getAvailableStorage
E/AndroidRuntime(  234): Caused by: statvfs failed: ENOTCONN
""".strip()


class Simulated:
    def __init__(self, **state):
        self.env = dict(
            PATH="/usr/bin:/bin",
            LC_ALL="C",
            MODEL="cm16",
            BOOTED="1",
            FIRMWARE=dr.FIRMWARE,
            BUILD=dr.BUILD,
            VID="0x0B05",
            PID="0x1c76",
            CONTROL="",
            PROP="",
            UI="1.7.6",
            DIGEST=dr.PROVIDER_SHA,
            VALUE="null",
            READ_STATUS="0",
            LIVE="true",
            LENGTH="15",
            LIGHT="0",
            HISTORY=RAW_LOG,
        )
        self.env.update(state)
        self.events = []
        self.race = {}

    def shell(self, cmd):
        env = self.env.copy()
        if cmd not in (dr.INSPECT, dr.SAMPLE, dr.HISTORY):
            env.update(self.race)
        proc = subprocess.run(
            ["/bin/bash", "--norc", "--noprofile", "-c", STUB + dr.IDENTITY + cmd],
            text=True,
            capture_output=True,
            timeout=4,
            env=env,
        )
        for line in proc.stdout.splitlines():
            if line in ("APPLY", "RESTORE", "WAKE"):
                self.events.append(line)
        if proc.returncode:
            raise dr.DoctorError("Blocked")
        if proc.stdout.strip() == "APPLY":
            self.env.update(VALUE="false", LIVE="false")
        if proc.stdout.strip() == "RESTORE":
            self.env.update(VALUE="null", LIVE="true")
        if proc.stdout.strip() == "WAKE":
            self.env.update(LIGHT="12", LENGTH="80")
            return "Broadcast completed"
        return proc.stdout


@unittest.skipUnless(
    os.name == "posix" and shutil.which("bash") and os.path.exists("/bin/bash"),
    "Requires Bash",
)
@patch("ryuo_doctor.time.sleep", return_value=None)
class AndroidCommands(unittest.TestCase):
    def test_device_guard(self, _sleep):
        for mismatch in [
            dict(MODEL="other"),
            dict(VID="0x0000"),
            dict(PID="0x0001"),
            dict(BOOTED="0"),
        ]:
            with self.subTest(mismatch=mismatch):
                adb = Simulated(**mismatch)
                with self.assertRaises(dr.DoctorError):
                    dr.change(adb, False)
                self.assertEqual(adb.events, [])

    def test_build_guard(self, _sleep):
        for mismatch in [
            dict(FIRMWARE="V1.0.11"),
            dict(BUILD="other"),
            dict(UI="1.8.0"),
            dict(DIGEST="different"),
        ]:
            with self.subTest(mismatch=mismatch):
                adb = Simulated(**mismatch)
                self.assertFalse(dr.policy(adb)["tested_build"])
                with self.assertRaises(dr.DoctorError):
                    dr.wake(adb)
                self.assertEqual(adb.events, [])

    def test_last_moment_mismatch_refuses_write(self, _sleep):
        for mismatch in [
            dict(MODEL="different"),
            dict(PID="0x0001"),
            dict(BUILD="different"),
            dict(VALUE="true"),
            dict(CONTROL="1"),
            dict(PROP="false"),
            dict(LIVE="false"),
            dict(READ_STATUS="1"),
            dict(DIGEST="other"),
        ]:
            with self.subTest(mismatch=mismatch):
                adb = Simulated()
                adb.race = mismatch
                with self.assertRaises(dr.DoctorError):
                    dr.change(adb, False)
                self.assertEqual(adb.events, [])

    def test_apply_then_restore(self, _sleep):
        adb = Simulated()
        self.assertTrue(dr.policy(adb)["eligible_to_apply"])
        self.assertEqual(dr.change(adb, False)["result"], "verified")
        self.assertEqual(dr.change(adb, False)["result"], "already-disabled")
        self.assertEqual(dr.change(adb, True)["result"], "verified")
        self.assertEqual(adb.events, ["APPLY", "RESTORE"])
        self.assertTrue(dr.policy(adb)["eligible_to_apply"])

    def test_report_includes_no_raw_log(self, _sleep):
        adb = Simulated()
        text = adb.shell(dr.HISTORY)
        self.assertNotIn("Process:", text)
        self.assertNotIn("com.", text)
        h = dr.history(adb)
        self.assertEqual(h, dict(media_open_traces=1, homeui_storage_traces=1))
        self.assertIsNone(dr.history(Simulated(HISTORY="")))
        self.assertEqual(adb.events, [])

    def test_profile_probes(self, _sleep):
        adb = Simulated()
        sample = dr.Frame.read(adb)
        self.assertEqual(
            (sample.pos, sample.video, sample.overlay, sample.kind),
            (1416, 777, 777, "standby"),
        )
        self.assertTrue(dr.observe(adb)["wake_candidate"])
        self.assertEqual(adb.events, [])

    def test_last_moment_change_cancels_wake(self, _sleep):
        for change in (dict(LIGHT="12"), dict(LENGTH="80"), dict(UI="1.9.2")):
            adb = Simulated()
            adb.race = change
            with self.assertRaises(dr.DoctorError):
                dr.wake(adb)
            self.assertEqual(adb.events, [])

    def test_wake_is_the_only_command_sent(self, _sleep):
        adb = Simulated()
        result = dr.wake(adb)
        self.assertEqual(adb.events, ["WAKE"])
        self.assertEqual(result["display"]["backlight_actual"], 12)
        self.assertEqual(result["display"]["state"], "no-new-video-frame")
