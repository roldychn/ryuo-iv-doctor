"""Fixtures only. These tests never start adb or talk to a USB device."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import ryuo_doctor as dr

USB = "UNIT device usb:1-7 product:cm16 model:cm16 device:cm16 transport_id:27\n"
PHONE = "PHONE device usb:1-8 product:other model:other device:other transport_id:33\n"
WINDOWS = USB.replace(" usb:1-7", "").replace("\n", "\r\n")
BUFFER = "lines=8\nmedia=2\nstorage=1\ndone\n"


def metadata(config="null", live="true", matched=1, explicit=0):
    return (
        f"firmware=V1.0.10\nandroid=33\nconfig={config}\nlive={live}\n"
        f"explicit={explicit}\nmatched={matched}\ndone\n"
    )


DEFAULT = metadata()
APPLIED = metadata("false", "false")


def frame(pos=120, video=90, overlay=70, light=12, clip=90, pid="24"):
    return (
        f"pid={pid}\nlight={light}\nlevel=255\nplayers=1\nstandby=15\nsaver=9\n"
        f"size={clip}\nposition={pos}\nvideo={video}\noverlay={overlay}\ndone\n"
    )


A = frame()
B = frame(2340, 91, 71)
DARK = frame(1400, 1, 1, 0, 15)
SAVER = frame(300, 1, 1, 12, 9)
GAP = frame("", "", "", 12, "").replace("players=1", "players=0")


def fixture(*items):
    d = Mock()
    d.shell.side_effect = items
    return d


def commands(d):
    return [x.args[0] for x in d.shell.call_args_list]


class Discovery(unittest.TestCase):
    def test_usb_cooler_with_phone(self):
        self.assertEqual(dr.choose_transport(PHONE + USB), "27")

    def test_windows_requires_separate_usb_match(self):
        self.assertEqual(dr.choose_transport(WINDOWS, "UNIT\r\n"), "27")
        for serial in (None, "", "PHONE", "unknown"):
            with self.assertRaises(dr.DoctorError):
                dr.choose_transport(WINDOWS, serial)

    def test_inventory_rejects_ambiguous_or_missing_devices(self):
        for source in (
            "",
            PHONE,
            USB * 2,
            USB.replace(" device ", " offline "),
            USB.replace(" device ", " unauthorized "),
            USB.replace("model:cm16", "model:phone"),
        ):
            with self.subTest(source=source), self.assertRaises(dr.DoctorError):
                dr.choose_transport(source)

    def test_no_emulators_or_network(self):
        for substitute in (
            "emulator-5554",
            "localhost:9000",
            "device._adb-tls-connect._tcp",
        ):
            with self.assertRaises(dr.DoctorError):
                dr.choose_transport(USB.replace("UNIT", substitute))

    def test_numeric_transport_only(self):
        for bad in ("0", "-1", "12x", "1 transport_id:2", "9876543210", "abc", ""):
            with self.assertRaises(dr.DoctorError):
                dr.choose_transport(USB.replace("27", bad))

    def test_authorized_host_never_uses_default_transport(self):
        with (
            patch.object(dr, "find_adb", return_value="adb"),
            patch.object(dr.Adb, "run", side_effect=[WINDOWS, "UNIT\n", "ok"]) as run,
        ):
            a = dr.Adb(None)
            a.shell(dr.SAMPLE)
        self.assertEqual(run.call_args_list[1].args, ("-d", "get-serialno"))
        args = run.call_args.args
        self.assertEqual(args[:3], ("-t", "27", "shell"))
        self.assertTrue(args[3].startswith(dr.IDENTITY))
        self.assertIn("0x0b05", args[3])
        self.assertIn("0x1c76", args[3])

    def test_missing_executable_and_relative_paths(self):
        with self.assertRaises(dr.DoctorError):
            dr.find_adb("./adb")
        with patch("os.get_exec_path", return_value=["", "."]):
            with self.assertRaises(dr.DoctorError):
                dr.find_adb(None)

    def test_explicit_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="Path with spaces ") as d:
            p = Path(d) / "adb.exe"
            p.touch()
            self.assertEqual(dr.find_adb(str(p)), str(p.resolve()))

    def test_child_process_is_not_a_shell(self):
        a = dr.Adb.__new__(dr.Adb)
        a.path = "adb"
        with (
            patch.dict(
                os.environ,
                {"ANDROID_SERIAL": "unrelated", "ADB_SERVER_SOCKET": "other"},
            ),
            patch.object(
                subprocess, "run", return_value=Mock(returncode=0, stdout=b"done\r\n")
            ) as run,
        ):
            self.assertEqual(a.run("devices", "-l"), "done\n")
        kw = run.call_args.kwargs
        self.assertNotIn("ANDROID_SERIAL", kw["env"])
        self.assertNotIn("ADB_SERVER_SOCKET", kw["env"])
        self.assertFalse(kw.get("shell", False))
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertLessEqual(kw["timeout"], 10)

    def test_no_raw_failure_output(self):
        a = dr.Adb.__new__(dr.Adb)
        a.path = "adb"
        for problem in [
            Mock(returncode=41, stdout=b"private marker"),
            Mock(returncode=1, stdout=b"private marker"),
            subprocess.TimeoutExpired("private marker", 2),
            OSError("private marker"),
        ]:
            with (
                patch.object(subprocess, "run", side_effect=[problem]),
                self.assertRaises(dr.DoctorError) as err,
            ):
                a.run("devices", "-l")
            self.assertNotIn("private marker", str(err.exception))


@patch("ryuo_doctor.time.sleep", return_value=None)
class Display(unittest.TestCase):
    def test_moving(self, _sleep):
        p = dr.observe(fixture(A, B))
        self.assertEqual(p["state"], "video-moving")
        self.assertIs(p["overlay_frames_changed"], True)
        self.assertFalse(p["wake_candidate"])

    def test_does_not_confuse_old_crashes_with_current_state(self, _sleep):
        device = fixture(APPLIED, BUFFER, A, B)
        p = dr.diagnose(device)
        self.assertEqual(p["history"]["media_open_traces"], 2)
        self.assertEqual(p["display"]["state"], "video-moving")
        self.assertEqual(
            commands(device), [dr.INSPECT, dr.HISTORY, dr.SAMPLE, dr.SAMPLE]
        )
        for command in commands(device):
            for effect in (
                "device_config put",
                "device_config delete",
                "am broadcast",
                "am start",
                "reboot",
            ):
                self.assertNotIn(effect, command)

    def test_same_position_with_new_presented_frame(self, _sleep):
        p = dr.observe(fixture(A, frame(video=91)))
        self.assertEqual(p["state"], "video-moving")
        self.assertFalse(p["overlay_frames_changed"])

    def test_position_alone_cannot_prove_display(self, _sleep):
        self.assertEqual(
            dr.observe(fixture(frame(video=""), frame(2800, video="")))["state"],
            "player-moving-only",
        )
        self.assertEqual(
            dr.observe(fixture(*(frame(i * 200) for i in range(4))))["state"],
            "no-new-video-frame",
        )

    def test_backlight_off_requires_both_samples_for_wake(self, _sleep):
        self.assertTrue(dr.observe(fixture(DARK, DARK))["wake_candidate"])
        self.assertFalse(dr.observe(fixture(A, DARK, A, B))["wake_candidate"])
        self.assertFalse(
            dr.observe(fixture(frame(light=0), frame(light=0)))["wake_candidate"]
        )

    def test_missing_homeui(self, _sleep):
        self.assertEqual(
            dr.observe(fixture(frame(pid=""), frame(pid="")))["state"], "homeui-absent"
        )

    def test_pid_change_and_loop_transition(self, _sleep):
        for samples in [
            (GAP, A, B),
            (A, GAP, A, B),
            (frame(pid=12), A, B),
            (frame(9900), B),
        ]:
            self.assertEqual(dr.observe(fixture(*samples))["state"], "video-moving")

    def test_complete_screensaver_then_two_frames(self, _sleep):
        device = fixture(*([SAVER] * 6 + [A, B]))
        self.assertEqual(dr.observe(device)["state"], "video-moving")
        self.assertEqual(device.shell.call_count, 8)

    def test_persistent_saver_is_bounded(self, _sleep):
        self.assertEqual(dr.observe(fixture(*[SAVER] * 10))["state"], "screensaver")

    def test_partial_and_multiple_players(self, _sleep):
        for invalid in (
            A[:-6],
            A.replace("light=12", "light="),
            A.replace("players=1", "players=2"),
            "size=3\n" + A,
            A.replace("pid=24", "pid=1 2"),
        ):
            with self.assertRaises(dr.DoctorError):
                dr.Frame.read(fixture(invalid))

    def test_diagnostics_can_be_unavailable(self, _sleep):
        p = dr.diagnose(fixture(DEFAULT, dr.DoctorError("unavailable"), "bad"))
        self.assertIsNone(p["history"])
        self.assertEqual(p["display"]["state"], "unavailable")
        self.assertFalse(p["display"]["wake_candidate"])

    def test_wake_only_for_dark_standby(self, _sleep):
        for case in ((A, B), (A, A, A, A), (frame(clip=15), frame(clip=15))):
            device = fixture(DEFAULT, *case)
            with self.assertRaises(dr.DoctorError):
                dr.wake(device)
            self.assertNotIn(dr.WAKE, commands(device))

    def test_wake_broadcast_is_verified_separately(self, _sleep):
        device = fixture(APPLIED, DARK, DARK, "Broadcast completed", A, B)
        self.assertEqual(dr.wake(device)["display"]["state"], "video-moving")
        self.assertEqual(commands(device).count(dr.WAKE), 1)
        self.assertIn("actual_brightness", dr.WAKE)
        self.assertIn(dr.BUILD_CHECK, dr.WAKE)
        self.assertNotIn("am start", dr.WAKE)

    def test_wake_never_claims_success_from_an_ack(self, _sleep):
        device = fixture(APPLIED, DARK, DARK, "Broadcast completed", DARK, DARK)
        self.assertEqual(dr.wake(device)["display"]["state"], "backlight-off")

    def test_unknown_build_blocks_wake(self, _sleep):
        device = fixture(metadata(matched=0))
        with self.assertRaises(dr.DoctorError):
            dr.wake(device)
        self.assertEqual(commands(device), [dr.INSPECT])


@patch("ryuo_doctor.time.sleep", return_value=None)
class Workaround(unittest.TestCase):
    def test_apply_reads_back_both_values(self, _sleep):
        device = fixture(DEFAULT, "", metadata("false", "true"), APPLIED)
        p = dr.change(device, False)
        self.assertEqual(p["result"], "verified")
        self.assertFalse(p["device"]["live_transcode"])
        calls = commands(device)
        self.assertEqual(sum("device_config put" in c for c in calls), 1)
        self.assertIn(
            "device_config put storage_native_boot transcode_enabled false", calls[1]
        )
        self.assertIn(dr.BUILD_CHECK, calls[1])
        self.assertIn("override || exit 46", calls[1])

    def test_restore_deletes_only_the_override(self, _sleep):
        device = fixture(APPLIED, "", DEFAULT)
        self.assertEqual(dr.change(device, True)["result"], "verified")
        self.assertIn(
            "device_config delete storage_native_boot transcode_enabled",
            commands(device)[1],
        )
        self.assertNotIn("device_config put", commands(device)[1])

    def test_apply_is_idempotent(self, _sleep):
        device = fixture(APPLIED)
        self.assertEqual(dr.change(device, False)["result"], "already-disabled")
        self.assertEqual(commands(device), [dr.INSPECT])

    def test_restore_refuses_other_values(self, _sleep):
        for original in [
            DEFAULT,
            metadata("true"),
            metadata("false", "true"),
            metadata("false", ""),
            metadata("false", "false", explicit=1),
        ]:
            device = fixture(original)
            with self.assertRaises(dr.DoctorError):
                dr.change(device, True)
            self.assertEqual(commands(device), [dr.INSPECT])

    def test_apply_refuses_explicit_unknown_or_other_firmware(self, _sleep):
        for original in [
            metadata("true"),
            metadata("false", "true"),
            metadata("null", "false"),
            metadata("null", ""),
            metadata("bad"),
            metadata(explicit=1),
            metadata(matched=0),
            DEFAULT.replace("33", "34"),
            DEFAULT.replace("1.0.10", "1.0.11"),
            "done",
        ]:
            device = fixture(original)
            with self.assertRaises(dr.DoctorError):
                dr.change(device, False)
            self.assertEqual(commands(device), [dr.INSPECT])

    def test_command_failure_never_retries_a_write(self, _sleep):
        for replies in [
            [dr.DoctorError("lost")],
            ["", dr.DoctorError("lost")],
            ["", *([DEFAULT] * 4)],
        ]:
            device = fixture(DEFAULT, *replies)
            with self.assertRaises(dr.DoctorError):
                dr.change(device, False)
            self.assertEqual(sum("device_config put" in c for c in commands(device)), 1)

    def test_unsupported_identity_not_echoed(self, _sleep):
        device = fixture(DEFAULT.replace("V1.0.10", "nonpublic-text"), BUFFER, A, B)
        result = dr.diagnose(device)
        for text in [dr.human(result), json.dumps(result)]:
            self.assertNotIn("nonpublic-text", text)
            self.assertNotIn("transport_id", text)
            self.assertNotIn("pid=", text)
            self.assertNotIn(".mp4", text)
        self.assertFalse(result["device"]["tested_build"])


class Cli(unittest.TestCase):
    def run_report(self, args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = dr.main(args + ["--json"])
        return result, json.loads(buf.getvalue())

    def test_choices_require_precise_confirmation_before_adb(self):
        with patch.object(dr, "Adb") as adb:
            for args in [
                ["apply"],
                ["wake"],
                ["restore"],
                ["restore", "--confirm"],
                ["apply", "--originally-unset"],
                ["--confirm"],
                ["diagnose", "--originally-unset"],
            ]:
                rc, p = self.run_report(args)
                self.assertEqual(rc, 2)
                self.assertIn("error", p)
        adb.assert_not_called()

    @patch("ryuo_doctor.time.sleep", return_value=None)
    def test_no_action_means_read_only(self, _sleep):
        device = fixture(DEFAULT, BUFFER, A, B)
        with patch.object(dr, "Adb", return_value=device):
            rc, p = self.run_report([])
        self.assertEqual(rc, 0)
        self.assertEqual(p["action"], "diagnose")
        self.assertTrue(p["device"]["eligible_to_apply"])
        self.assertEqual(
            commands(device), [dr.INSPECT, dr.HISTORY, dr.SAMPLE, dr.SAMPLE]
        )

    @patch("ryuo_doctor.time.sleep", return_value=None)
    def test_dark_standby_is_attention_needed(self, _sleep):
        with patch.object(dr, "Adb", return_value=fixture(APPLIED, BUFFER, DARK, DARK)):
            rc, p = self.run_report(["diagnose"])
        self.assertEqual(rc, 1)
        self.assertTrue(p["display"]["wake_candidate"])


if __name__ == "__main__":
    unittest.main()
