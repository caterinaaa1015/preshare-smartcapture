"""Local USB provider tests. Patch enumeration and opening before making any provider."""
import queue
import threading
import unittest
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from backend.app import serial_board as board


AUTO = b"AUTO lux=231.7 filtered_lux=241.4 target=57% led_cmd=56% pwm=143\r\n"
PAUSED = b"PAUSED lux=200.0 filtered_lux=220.2 target=62% led_cmd=0% pwm=0\r\n"
WARMUP = PAUSED.replace(b"PAUSED", b"WARMUP")


def capable(mode="PAUSED", target=14, command=0):
    pwm = (command * 255 + 50) // 100
    return (f"{mode} lux=340.0 filtered_lux=340.0 target={target}% "
            f"led_cmd={command}% pwm={pwm} cap=40\r\n").encode("ascii")


class FakeLink:
    def __init__(self):
        self.inbox = queue.Queue()
        self.sent = []
        self.closed = threading.Event()
        self.short_write = False

    def read(self, size):
        try:
            item = self.inbox.get(timeout=0.01)
        except queue.Empty:
            return b""
        if isinstance(item, threading.Event):
            item.set()  # All earlier input has been processed.
            return b""
        if item is None:
            raise OSError("USB disconnected")
        return item

    def write(self, data):
        if self.short_write:
            return 0
        self.sent.append(data)
        return len(data)

    def close(self):
        self.closed.set()

    def feed(self, *chunks):
        done = threading.Event()
        for chunk in chunks:
            self.inbox.put(chunk)
        self.inbox.put(done)
        if not done.wait(2):
            raise AssertionError("Serial worker did not finish reading test input")


class SerialBoardTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.enterContext(patch.object(board, "monotonic", side_effect=lambda: self.now))
        self.enterContext(patch.object(board, "_RETRY", 0.01))
        self.ports = self.enterContext(patch.object(board, "comports", return_value=[
            SimpleNamespace(device="COM12", vid=0x1234, description="USB 12"),
            SimpleNamespace(device="COM3", vid=0x1A86, description="USB serial CH340"),
            SimpleNamespace(device="COM4", vid=None, hwid="BTHENUM", description="Bluetooth"),
            SimpleNamespace(device="loop://", vid=0x1234, description="URL"),
        ]))
        self.first, self.second = FakeLink(), FakeLink()
        self.open = self.enterContext(patch.object(board.serial, "Serial",
                                                   side_effect=[self.first, self.second]))

    def connect(self):
        provider = board.SerialProvider("COM3")
        self.addCleanup(provider.close)
        self.first.feed()
        return provider

    def assert_offline(self, provider):
        s = provider.latest()
        self.assertFalse(s["online"] or s["ack"])
        for key in ("measured", "filtered_lux", "target", "command", "pwm", "board",
                    "distance", "actual", "ambient", "seq", "pending", "cap"):
            self.assertIsNone(s[key], key)
        self.assertFalse(provider.control(True))
        self.assertFalse(provider.control(False))
        self.assertFalse(provider.face_level(4))

    def test_port_allowlist(self):
        self.assertEqual(board.list_ports(), [dict(port="COM3", description="USB serial CH340"),
                                              dict(port="COM12", description="USB 12")])
        for port in ("COM7", "COM4", "COM3\n", "loop://", "socket://localhost", r"\\.\COM3", None):
            with self.assertRaises(ValueError):
                board.SerialProvider(port)
        self.open.assert_not_called()

    def test_close_does_not_write_to_an_unknown_device(self):
        p = self.connect()
        self.first.feed(b"\xff\x00CH340\r\n", b"BH1750_CHECK ZERO raw=0 lux=0.0\r\n")
        p.close()
        self.assertEqual(self.first.sent, [])
        self.assertTrue(self.first.closed.is_set())

    def test_fragments_boot_noise_and_invalid_rows(self):
        p = self.connect()
        self.first.feed(b"\xff\x00boot\nBH1750_CHECK DATA raw=1\r\n", AUTO[:24])
        self.assert_offline(p)
        self.assertIn("auto_light_fixed", p.latest()["message"])
        self.assertEqual(self.first.sent, [])
        self.first.feed(AUTO[24:])
        self.assertEqual(p.latest()["measured"], 231.7)
        for bad in (b"BH1750 ERROR: read failed\n", b"\xff" + AUTO, AUTO.replace(b"57%", b"101%"),
                    AUTO.replace(b"231.7", b"nan"), AUTO.replace(b"143", b"0"),
                    AUTO.replace(b"AUTO", b"PAUSED"), b"x" * 257 + AUTO):
            self.first.feed(bad)
            self.assert_offline(p)
            self.first.feed(PAUSED)
        self.first.feed(b"BH1750 ERROR: read failed\n")
        self.assertIn("BH1750", p.latest()["message"])

    def test_commands_need_fresh_telemetry_and_confirmation(self):
        p = self.connect()
        self.assert_offline(p)
        self.first.feed(WARMUP)
        self.assertEqual(self.first.sent, [b"0"])
        self.assertEqual(p.latest()["pending"], "PAUSED")
        self.assertFalse(p.latest()["ack"])
        self.assertFalse(p.control(True))
        self.first.feed(PAUSED)
        self.assertTrue(p.latest()["ack"])
        self.assertFalse(p.control("A"))
        self.assertTrue(p.control(True))
        self.first.feed(b"AUTO enabled\r\n")
        self.assertFalse(p.latest()["ack"])
        self.assertEqual(p.latest()["pending"], "AUTO")
        self.first.feed(AUTO)
        s = p.latest()
        self.assertTrue(s["ack"])
        self.assertIsNone(s["pending"])
        self.assertEqual([s[k] for k in ("measured", "filtered_lux", "target", "command", "pwm")],
                         [231.7, 241.4, 57, 56, 143])
        for key in ("actual", "distance", "ambient"):
            self.assertIsNone(s[key])
        self.assertTrue(p.control(False))
        self.first.feed(PAUSED)
        self.assertTrue(p.latest()["ack"])
        p.close()
        self.assertTrue(self.first.closed.is_set())
        self.assertEqual(self.first.sent, [b"0", b"A", b"0", b"0"])
        self.assert_offline(p)

    def test_stale_rows_and_partial_lines_are_discarded(self):
        p = self.connect()
        self.first.feed(AUTO + PAUSED, PAUSED[:9])
        self.now += 1.2
        self.assert_offline(p)
        self.first.feed(PAUSED[9:])
        self.assert_offline(p)
        self.first.feed(AUTO)
        self.assertEqual(self.first.sent, [b"0", b"0"])
        self.assertFalse(p.latest()["ack"])

    def test_failed_confirmation_falls_back_to_pause(self):
        p = self.connect()
        self.first.feed(AUTO + PAUSED)
        self.assertTrue(p.control(True))
        for sample in (PAUSED, AUTO):  # The matching reply is too late to accept.
            self.now += 0.7
            self.first.feed(sample)
        self.assertEqual(self.first.sent, [b"0", b"A", b"0"])
        self.assertEqual(p.latest()["pending"], "PAUSED")

    def test_reconnect_never_resumes_or_switches_ports(self):
        p = self.connect()
        self.first.feed(AUTO + PAUSED)
        self.assertTrue(p.control(True))
        self.first.feed(AUTO)
        self.first.inbox.put(None)
        self.second.feed()
        self.assert_offline(p)
        self.assertEqual(self.second.sent, [])
        self.second.feed(AUTO + PAUSED)
        self.assertEqual(self.second.sent, [b"0"])
        self.assertEqual([call.args for call in self.open.call_args_list], [("COM3", 115200)] * 2)

    def test_short_write_invalidates_link(self):
        p = self.connect()
        self.first.feed(AUTO + PAUSED)
        self.first.short_write = True
        self.assertFalse(p.control(True))
        self.assert_offline(p)
        self.second.feed(WARMUP)
        self.assertEqual(self.second.sent, [b"0"])

    def test_face_requires_capability_and_a_confirmed_pause(self):
        p = self.connect()
        self.first.feed(AUTO, PAUSED)
        self.assertIsNone(p.latest()["cap"])
        self.assertFalse(p.face_level(4))
        self.first.feed(capable())
        self.assertEqual(p.latest()["cap"], 40)
        self.assertFalse(p.face_level(4))
        self.first.feed(capable())
        for invalid in (-1, 41, 3.0, "04", True, None):
            self.assertFalse(p.face_level(invalid))
        self.assertTrue(p.control(True))
        self.first.feed(capable("AUTO", 14, 14))
        self.assertFalse(p.face_level(4))
        self.assertEqual(self.first.sent, [b"0", b"0", b"A"])

    def test_face_rejects_invalid_telemetry(self):
        p = self.connect()
        for bad in (capable("FACE", 4, 4).replace(b" cap=40", b""),
                    capable().replace(b"cap=40", b"cap=41"),
                    capable("FACE", 40, 41), capable("FACE", 41, 40),
                    capable("PAUSED", 41), capable("WARMUP", 41),
                    capable("AUTO", 41, 40), capable("AUTO", 40, 41)):
            self.first.feed(bad)
            self.assert_offline(p)
        self.assertEqual(self.first.sent, [])

    def test_face_ack_requires_target_and_command_then_survives_keepalive(self):
        p = self.connect()
        self.first.feed(capable(), capable())
        self.assertTrue(p.face_level(4))
        self.assertFalse(p.face_level(8))
        for row in (capable(), capable("FACE", 5, 4), capable("FACE", 4, 2)):
            self.first.feed(row)
            self.assertEqual(p.latest()["pending"], "FACE")
            self.assertFalse(p.latest()["ack"])
        self.first.feed(capable("FACE", 4, 4))
        self.assertTrue(p.latest()["ack"])
        self.assertTrue(p.face_level(4))
        self.assertTrue(p.latest()["ack"])
        self.assertIsNone(p.latest()["pending"])
        self.assertTrue(p.face_level(0))
        self.assertFalse(p.latest()["ack"])
        self.first.feed(capable("FACE", 0, 0))
        self.assertTrue(p.face_level(40))
        self.assertTrue(p.control(False))
        self.assertFalse(p.face_level(40))
        self.assertEqual(self.first.sent, [b"0", b"P04\n", b"P04\n", b"P00\n", b"P40\n", b"0"])

    def test_face_repeats_do_not_extend_pending_deadline(self):
        p = self.connect()
        self.first.feed(capable(), capable())
        self.assertTrue(p.face_level(8))
        for _ in range(2):
            self.now += .45
            self.first.feed(capable("FACE", 8, 4))
            self.assertTrue(p.face_level(8))
            self.assertFalse(p.latest()["ack"])
        self.now += .35
        self.first.feed(capable("FACE", 8, 8))
        self.assertEqual(p.latest()["pending"], "PAUSED")
        self.assertFalse(p.face_level(8))
        self.assertEqual(self.first.sent, [b"0", b"P08\n", b"P08\n", b"P08\n", b"0"])

    def test_face_late_keepalive_is_replaced_by_pause(self):
        p = self.connect()
        self.first.feed(capable(), capable())
        self.assertTrue(p.face_level(8))
        self.now += .8
        self.first.feed(capable("FACE", 8, 4))
        self.now += .5
        self.assertFalse(p.face_level(8))
        self.assertEqual(p.latest()["pending"], "PAUSED")
        self.assertEqual(self.first.sent, [b"0", b"P08\n", b"0"])

    def test_face_faults_drop_capability_and_require_fresh_data(self):
        p = self.connect()
        self.first.feed(capable(), capable())
        self.assertTrue(p.face_level(4))
        self.first.feed(capable("FACE", 4, 4))
        self.now += 1.2
        self.assert_offline(p)
        self.first.feed(capable(), capable())
        self.assertTrue(p.face_level(4))
        self.assertFalse(p.latest()["ack"])
        self.first.feed(b"BH1750 ERROR: no ACK on power on\n")
        self.assert_offline(p)
        self.first.feed(capable(), capable())
        self.first.short_write = True
        self.assertFalse(p.face_level(4))
        self.assert_offline(p)

    def test_face_reconnect_or_unsolicited_level_requires_pause(self):
        p = self.connect()
        self.first.feed(capable(), capable(), capable("FACE", 4, 4))
        self.assertEqual(self.first.sent, [b"0", b"0"])
        self.first.feed(capable())
        self.assertTrue(p.face_level(4))
        self.first.feed(capable("FACE", 4, 4))
        self.first.inbox.put(None)
        self.second.feed(capable("FACE", 4, 4))
        self.assertFalse(p.face_level(4))
        self.assertEqual(self.second.sent, [b"0"])
        self.second.feed(capable())
        self.assertTrue(p.face_level(4))
        self.assertFalse(p.latest()["ack"])
        self.second.feed(capable("FACE", 4, 4))
        p.close()
        self.assertEqual(self.second.sent, [b"0", b"P04\n", b"0"])

    def test_replay_uses_recorded_timing_and_has_no_serial_access(self):
        p = board.ReplayProvider()
        start = p.latest()
        self.assertEqual(start["duration"], 69.478)
        self.assertEqual(start["board"], "AUTO")
        self.assertEqual((start["port"], start["actual"], start["distance"]), (None, None, None))
        self.assertEqual(start["measured"], 231.7)
        self.now += 0.180
        self.assertEqual(p.latest()["seq"], 1)
        self.now += 0.001
        self.assertEqual(p.latest()["measured"], 211.7)
        self.now = 169.228
        self.assertEqual(p.latest()["seq"], 276)
        self.assertEqual(p.latest()["command"], 29)
        self.now = 169.478
        self.assertEqual(p.latest()["seq"], 277)
        self.assertEqual(p.latest()["replay_seconds"], 0)
        self.now += 30
        p.restart()
        self.assertEqual(p.latest(), start)
        self.assertFalse(p.control(True))
        p.close()
        self.ports.assert_not_called()
        self.open.assert_not_called()

    def test_invalid_replay_does_not_fall_back_to_live_input(self):
        for text in ("", "time,lux\n18:00:00.000,100", "time,lux\n18:00:00.000"):
            with patch.object(board, "_CSV") as path:
                path.open.return_value = StringIO(text)
                with self.assertRaises(ValueError):
                    board.ReplayProvider()
        self.ports.assert_not_called()
        self.open.assert_not_called()
