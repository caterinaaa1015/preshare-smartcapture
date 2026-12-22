"""Synthetic camera metrics with deterministic USB acknowledgements. No real I/O."""
import unittest
from unittest.mock import Mock, patch

from backend.app.session import Session


class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(online=True, measured=280, command=0, target=20, board="PAUSED",
                        cap=40, pending=None, ack=True, distance=None, seq=0, message="暫停")
        with patch("backend.app.session.SerialProvider") as factory:
            self.app = Session("usb", Mock(), "COM98")
        self.board = factory.return_value
        self.board.latest.side_effect = self.row.copy
        self.levels = []
        def set_level(value):
            self.levels.append(value)
            self.row.update(board="FACE", command=value, target=value)
            return True
        def control(auto):
            self.assertFalse(auto)
            self.row.update(board="PAUSED", command=0, target=20)
            return True
        self.board.face_level.side_effect = set_level
        self.board.control.side_effect = control
        self.t = 0
        self.app.action(dict(type="camera", on=True), 0)
        self.frame()
        self.app.action(dict(type="portrait", enable=True), self.t)

    def frame(self, b=130, **options):
        self.t += .25
        self.row["seq"] += 1
        self.app.action({"type":"ping"}, self.t)
        face = dict(face_brightness=b, face_count=1, pose_ok=True, centered=True,
                    face_ratio=.2, brightness_difference=4, highlight_percent=.2,
                    shadow_percent=1, sharpness_score=100)
        return self.app.analyze(dict(face, **options), self.t, False)

    def run_frames(self, b, n=12, **options):
        for _ in range(n):
            state = self.frame(b, **options)
        return state

    def test_dim_room_with_correct_face_uses_no_fill(self):
        self.row["measured"] = 105
        s = self.run_frames(133)
        self.assertTrue(s["ready"])
        self.assertEqual(s["portrait"]["baseline"], 133)
        self.assertEqual(set(self.levels), {0})

    def test_ramp_hold_and_highlights_override_average(self):
        self.run_frames(90, 14)
        self.assertEqual(sorted(set(self.levels)), [0,3,6])
        self.assertEqual(self.run_frames(130)["level"], 6)
        s = self.frame(130, highlight_percent=3.0)
        self.assertEqual(s["level"], 0)
        self.assertFalse(s["ready"])
        self.assertTrue(s["portrait"]["clipped"])

    def test_no_repeated_frames_or_stale_raise(self):
        self.run_frames(90, 5)
        for _ in range(10):
            self.row['seq'] += 1
            self.app.state(self.t+.01)
        self.assertEqual(max(self.levels), 0)
        self.app.state(self.t+1.4)
        self.assertFalse(self.app.fill.active)
        self.board.control.assert_called_once_with(False)

    def test_user_limit_and_explicit_pause(self):
        self.app.action(dict(type="portrait",limit=5), self.t)
        self.app.action(dict(type="portrait",limit=80), self.t)
        self.assertEqual(self.run_frames(90, 35)["level"], 5)
        self.assertLessEqual(max(self.levels), 5)
        self.app.action(dict(type="hidden"), self.t)
        self.assertFalse(self.app.fill.active)
        self.assertEqual(self.run_frames(90)["level"], 0)

    def test_missing_subject_and_very_bright_room(self):
        for changes in ({"face_count":2}, {"face_count":0}, {"face_brightness":185}):
            self.app.action(dict(type="portrait",limit=10), self.t)
            self.assertGreater(self.run_frames(92,9)["level"],0)
            self.assertEqual(self.frame(**changes)["level"],0)
        self.row["measured"]=2800
        self.assertEqual(self.run_frames(90)["level"],0)

    def test_pending_cannot_hide_a_highlight(self):
        self.run_frames(90, 8)
        self.row.update(ack=False, pending="FACE")
        self.frame(140, highlight_percent=5)
        self.board.control.assert_called_once_with(False)
        self.assertFalse(self.app.fill.active)

    def test_sensor_loss_never_rearms(self):
        self.run_frames(90, 8)
        self.row.update(online=False, measured=None)
        self.frame(90)
        self.assertFalse(self.app.fill.active)
        self.row.update(online=True, measured=240)
        self.assertEqual(self.run_frames(90)["level"],0)

    def test_dim_face_with_uneven_light_does_not_ramp_up(self):
        self.run_frames(98, brightness_difference=45)
        self.assertEqual(max(self.levels),0)

    def test_overexposure_cancels_countdown(self):
        state=self.run_frames(132)
        self.assertTrue(state["ready"])
        self.app.action(dict(type="start"),self.t)
        self.assertIsNotNone(self.frame()["countdown"])
        self.assertIsNone(self.frame(135,highlight_percent=4)["countdown"])
        self.app.logger.capture.assert_not_called()
