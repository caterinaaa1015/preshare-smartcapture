import csv
import json
import tempfile
import unittest
from unittest.mock import call, patch

from backend.app.logger import DataLogger
from backend.app.session import Session


class BoardSessionTests(unittest.TestCase):
    face = dict(face_count=1, centered=True, face_ratio=.18, pose_ok=True,
                face_brightness=130, brightness_difference=4, sharpness_score=100)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch.dict("os.environ", PRESHARE_DATA=temp.name):
            self.log = DataLogger()

    def session(self, mode):
        usb = mode == "usb"
        provider = "SerialProvider" if usb else "ReplayProvider"
        with patch("backend.app.session." + provider) as factory:
            session = Session(mode, self.log, port="COM3") if usb else Session(mode, self.log)
        self.addCleanup(session.close)
        self.sample = dict(online=True, measured=340, filtered_lux=338.6, target=36,
                           command=36, pwm=92, board="AUTO", port="COM3" if usb else "",
                           message="", seq=1, distance=None, distance_seq=None,
                           actual=None, ambient=None, ack=True)
        factory.return_value.latest.side_effect = self.sample.copy
        factory.return_value.control.return_value = True
        session.action(dict(type="camera", on=True), 0)
        return session

    def frame(self, session, now, final=False, **changes):
        session.action(dict(type="ping"), now)
        return session.analyze(dict(self.face, **changes), now, final)

    def test_capture_timing_and_mixed_csv(self):
        for mode in ("usb", "replay"):
            session = self.session(mode)
            for t in (0, 1, 1.99):
                self.assertFalse(self.frame(session, t)["ready"])
            self.assertTrue(self.frame(session, 2)["ready"])
            session.action(dict(type="start"), 2)
            self.assertEqual(session.state(2)["countdown"], 3)
            for t in (3, 4, 4.99):
                self.assertNotIn("result", self.frame(session, t, final=True))
            result = self.frame(session, 5, final=True)["result"]
            self.assertIsNone(result["record"]["led_brightness_percent"])
            self.assertIsNone(result["record"]["distance_cm"])
            if mode == "usb":
                session.provider.control.assert_called_once_with(False)
            else:
                session.provider.control.assert_not_called()

        # Put the legacy row first in the export to catch headers derived from one row.
        legacy = dict(data_source="mock", distance_cm=55, capture_status="captured")
        self.log.execute("INSERT INTO captures(metadata,prior) VALUES(?,?)",
                         (json.dumps(legacy), "null"))
        rows = {r["data_source"]: r for r in csv.DictReader(self.log.csv().lstrip("\ufeff").splitlines())}
        self.assertEqual(rows["mock"]["distance_cm"], "55")
        self.assertEqual(rows["mock"]["face_ratio"], "")
        for mode, status in (("usb", "captured"), ("replay", "replay")):
            expected = dict(capture_status=status, distance_source="face_ratio", face_ratio="0.18",
                            distance_cm="", led_brightness_percent="", led_command_percent="36",
                            led_pwm="92", measured_light_lux="340", filtered_light_lux="338.6")
            self.assertEqual({k: rows[mode][k] for k in expected}, expected)

    def test_bad_final_frame_or_sensor_cancels(self):
        cases = [
            (dict(face_ratio=.01), {}), (dict(face_ratio=.8), {}), (dict(centered=False), {}),
            (dict(face_count=2), {}), (dict(pose_ok=False), {}), (dict(sharpness_score=0), {}),
            ({}, dict(online=False)), ({}, dict(ack=False)), ({}, dict(board="WARMUP")),
            ({}, dict(measured=None, filtered_lux=None)),
            ({}, dict(measured=100, filtered_lux=100)),
        ]
        for mode in ("usb", "replay"):
            session = self.session(mode)
            for i, (face, sensor) in enumerate(cases):
                with self.subTest(mode=mode, face=face, sensor=sensor):
                    t = 6*i
                    for dt in (0, 1, 2):
                        self.frame(session, t+dt)
                    session.action(dict(type="start"), t+2)
                    self.frame(session, t+3)
                    self.assertEqual(self.frame(session, t+4)["countdown"], 1)
                    with patch.dict(self.sample, sensor):
                        state = self.frame(session, t+5, final=True, **face)
                    self.assertTrue(state["cancelled"])
                    self.assertIsNone(state["countdown"])
                    self.assertFalse(state["ready"])
        self.assertFalse(self.log.records())

    def test_timeout_pauses_once_without_auto_resume(self):
        session = self.session("usb")
        self.frame(session, 0)
        session.state(2.9)
        session.provider.control.assert_not_called()
        for now in (3.1, 3.5, 4):
            state = session.state(now)
            self.assertFalse(state["sensor"]["online"])
            self.assertIsNone(state["level"])
        self.frame(session, 4.5)
        session.provider.control.assert_called_once_with(False)

    def test_immediate_retake_keeps_previous_after_sensor_only(self):
        session = self.session("replay")
        self.frame(session, 0)
        self.frame(session, 2)
        session.action(dict(type="start"), 2)
        for t in (3, 4, 5):
            self.frame(session, t, final=t == 5)
        session.action(dict(type="camera", on=True), 5.3)
        state = self.frame(session, 5.7)
        self.assertEqual(state["face"]["face_count"], 1)
        after = self.log.records()[0]["after"]
        self.assertIsNone(after["face_count"])
        self.assertIsNone(after["face_ratio"])
        self.assertEqual(after["measured_light_lux"], 340)

    def test_only_board_controls_reach_usb(self):
        session = self.session("usb")
        for msg in (dict(type="dev", on=True), dict(type="mock", lux=0, distance=55),
                    dict(type="light", auto=False, level=80), dict(type="manual", level=90)):
            session.action(msg, 0)
        state = self.frame(session, 0)
        self.assertFalse(state["dev"])
        self.assertEqual(state["level"], 36)
        self.assertEqual(state["sensor"]["measured"], 340)
        session.provider.control.assert_not_called()
        for auto in (False, True):
            session.action(dict(type="board", auto=auto), 1)
        self.assertEqual(session.provider.control.call_args_list, [call(False), call(True)])
        replay = self.session("replay")
        replay.action(dict(type="board", auto=False), 0)
        replay.provider.control.assert_not_called()
        replay.action(dict(type="restart"), 0)
        replay.provider.restart.assert_called_once()
