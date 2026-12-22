"""USB lux control with a simulated clock, board and camera metrics."""
import unittest
from unittest.mock import Mock, patch

from backend.app.session import Session


class LuxFillTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(online=True, measured=340, filtered_lux=50, command=0, target=14,
                        board="PAUSED", cap=40, ack=True, pending=None, seq=1, distance=None, message="")
        with patch("backend.app.session.SerialProvider") as factory:
            self.app = Session("usb", Mock(), "COM98")
        self.addCleanup(self.app.close)
        self.board = factory.return_value
        self.board.latest.side_effect = self.row.copy
        self.board.face_level.side_effect = self.set_level
        self.board.control.side_effect = self.pause
        self.t = 0
        self.app.action(dict(type="ping"), self.t)

    def set_level(self, level):
        self.row.update(board="FACE", command=level, target=level)
        return True

    def pause(self, auto):
        self.assertFalse(auto)
        self.row.update(board="PAUSED", command=0, target=14)
        return True

    def enable(self, **options):
        self.app.action(dict(type="portrait", source="lux", enable=True, **options), self.t)

    def sample(self, count=1, fresh=True, frame=None):
        for _ in range(count):
            self.t += .25
            if fresh:
                self.row["seq"] += 1
            self.app.action(dict(type="ping"), self.t)
            state = self.app.state(self.t) if frame is None else self.app.analyze(frame, self.t, False)
        return state

    def test_default_curve_uses_filtered_lux_without_camera(self):
        p = self.app.state(self.t)["portrait"]
        self.assertEqual((p["source"], p["limit"], p["cutoff"], p["active"]), ("lux", 25, 250, False))
        self.enable()
        self.board.face_level.assert_called_once_with(0)
        self.assertEqual([self.sample()["level"] for _ in range(7)], [4, 8, 12, 16, 20, 24, 25])
        for lux, expected in ((0, 25), (170, 10), (250, 0), (600, 0)):
            self.row.update(filtered_lux=lux)
            s = self.sample(8)
            self.assertEqual(s["level"], expected)
            self.assertFalse(s["camera"] or s["ready"])
        self.board.control.assert_not_called()

    def test_new_acknowledged_sample_required_to_brighten(self):
        self.enable()
        self.assertEqual(self.sample(3, fresh=False)["level"], 0)
        self.assertEqual(self.sample()["level"], 4)
        self.assertEqual(self.sample(3, fresh=False)["level"], 4)
        self.row.update(ack=False, pending="FACE")
        self.assertEqual(self.sample(2)["level"], 4)
        self.row.update(ack=True, pending=None)
        self.assertEqual(self.sample()["level"], 8)

    def test_settings_and_bounds(self):
        for options in (dict(cutoff=99), dict(cutoff=601), dict(limit=4), dict(limit=41)):
            self.enable(**options)
        self.board.face_level.assert_not_called()
        self.enable(cutoff=600, limit=40)
        self.row.update(filtered_lux=325)
        self.assertEqual(self.sample(6)["level"], 20)
        self.app.action(dict(type="portrait", cutoff=100, limit=5), self.t)
        self.row.update(filtered_lux=50)
        self.assertEqual(self.sample(5)["level"], 5)
        self.row.update(filtered_lux=100)
        self.assertEqual(self.sample(2)["level"], 0)

    def test_camera_metrics_do_not_control_lux_fill(self):
        self.app.action(dict(type="camera", on=True), self.t)
        self.enable()
        for frame in (dict(face_count=1, face_brightness=230),
                      dict(face_count=1, face_brightness=130, highlight_percent=8),
                      dict(face_count=2), dict(face_count=0)):
            before = self.row["command"]
            state = self.sample(frame=frame)
            self.assertEqual(state["level"], before + 4)
            self.assertFalse(state["ready"])
        self.assertEqual(self.sample(8)["level"], 25)  # Last frame is now stale.

    def test_switching_source_requires_explicit_enable(self):
        self.enable()
        self.assertGreater(self.sample()["level"], 0)
        for source in ("face", "lux"):
            self.app.action(dict(type="portrait", source=source), self.t)
            s = self.sample(3)
            self.assertEqual(s["portrait"]["source"], source)
            self.assertFalse(s["portrait"]["active"])
            self.assertEqual(s["level"], 0)
        self.board.control.assert_called_once_with(False)
        self.enable()
        self.assertGreater(self.sample()["level"], 0)

    def test_interruptions_pause_and_never_rearm(self):
        faults = dict(disconnect=dict(online=False), missing=dict(filtered_lux=None),
                      negative=dict(filtered_lux=-1), nonfinite=dict(filtered_lux=float("nan")),
                      lost_capability=dict(cap=None), mismatched_command=dict(command=20))
        for cause in ("hidden", "timeout", *faults):
            with self.subTest(cause=cause):
                self.enable()
                self.assertGreater(self.sample()["level"], 0)
                self.board.control.reset_mock()
                if cause == "hidden":
                    self.app.action(dict(type="hidden"), self.t)
                elif cause == "timeout":
                    self.t += 4
                    self.app.state(self.t)
                else:
                    self.row.update(faults[cause])
                    self.sample()
                    self.row.update(online=True, filtered_lux=50, cap=40)
                self.board.control.assert_called_once_with(False)
                self.board.face_level.reset_mock()
                state = self.sample(4)
                self.assertFalse(state["portrait"]["active"])
                self.assertEqual(state["level"], 0)
                self.board.face_level.assert_not_called()
