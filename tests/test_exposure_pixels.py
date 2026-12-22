"""Exercise the production mask on lossless, synthetic frames with fixed face boxes."""
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from backend.app.config import THRESHOLDS as cfg
from backend.app.face_analyzer import FaceAnalyzer


class ExposurePixelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analyzer = FaceAnalyzer()
        cls.analyzer.net = Mock()
        cls.rows = np.array([[10, 10, 100, 100, 40, 45, 80, 45, 60, 60, 47, 80, 73, 80, 1]])

    def measure(self, gray, faces=1):
        rows = np.repeat(self.rows, faces, axis=0) if faces else None
        self.analyzer.net.detect.return_value = (1, rows)
        return self.analyzer.analyze(cv2.imencode(".png", gray)[1])

    def test_clipped_regions_hidden_by_normal_average(self):
        # The 100 x 100 box gives a 42 x 44 radius ellipse with 5,789 pixels.
        frame = np.full((120, 120), 128, np.uint8)
        frame[40:80, 40:75] = cfg.shadow_gray
        frame[40:80, 75:85] = cfg.highlight_gray
        face = self.measure(frame)
        self.assertLess(cfg.face_brightness_low, face["face_brightness"])
        self.assertLess(face["face_brightness"], cfg.face_brightness_high)
        self.assertEqual(face["shadow_percent"], round(100 * 1400 / 5789, 2))
        self.assertEqual(face["highlight_percent"], round(100 * 400 / 5789, 2))
        self.assertGreater(face["highlight_percent"], cfg.max_highlight_percent)
        self.assertGreater(face["shadow_percent"], cfg.max_shadow_percent)

    def test_background_and_near_threshold_pixels_are_excluded(self):
        frame = np.full((120, 120), cfg.shadow_gray + 1, np.uint8)
        frame[:, 60:] = cfg.highlight_gray - 1
        frame[:15, :] = 0
        frame[-10:, :] = 255
        face = self.measure(frame)
        self.assertEqual((face["highlight_percent"], face["shadow_percent"]), (0, 0))

    def test_full_range(self):
        for gray, expected in [(0, (0, 100)), (255, (100, 0))]:
            face = self.measure(np.full((120, 120), gray, np.uint8))
            self.assertEqual((face["highlight_percent"], face["shadow_percent"]), expected)

    def test_requires_a_single_face(self):
        for count in (0, 2):
            face = self.measure(np.full((120, 120), 128, np.uint8), count)
            self.assertEqual(face["face_count"], count)
            self.assertNotIn("highlight_percent", face)
            self.assertNotIn("shadow_percent", face)
