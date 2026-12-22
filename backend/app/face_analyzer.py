from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from .config import THRESHOLDS as cfg

cv2.setNumThreads(2)


def pose(points):
    a, b, nose, m1, m2 = points
    eyes = (a + b) / 2
    axis = (b - a) / max(1, np.linalg.norm(b - a))
    down = np.array([-axis[1], axis[0]])
    height = max(1, ((m1 + m2) / 2 - eyes) @ down)
    pitch = float((nose - eyes) @ down / height)
    yaw = float((nose - eyes) @ axis / max(1, np.linalg.norm(b - a)))
    roll = float(np.degrees(np.arctan2(axis[1], axis[0])))
    note = ""
    if abs(yaw) > cfg.max_yaw_ratio:
        note = "請正對鏡頭"
    elif pitch < cfg.pitch_low:
        note = "請稍微收下巴"
    elif pitch > cfg.pitch_high:
        note = "請稍微抬頭"
    elif abs(roll) > cfg.max_roll_deg:
        note = "請保持頭部水平"
    return dict(pose_ok=not note, pose_note=note, yaw_ratio=round(yaw, 3),
                pitch_ratio=round(pitch, 3), roll=round(roll, 1))


class FaceAnalyzer:
    def __init__(self):
        # Buffer overload works with non-ASCII Windows paths.
        model = (Path(__file__).parents[1] / "models/yunet.onnx").read_bytes()
        self.net = cv2.FaceDetectorYN.create("onnx", np.frombuffer(model, np.uint8),
                                            np.empty(0, np.uint8), (320, 320), cfg.detection_score)
        self.lock = Lock()

    def analyze(self, data):
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if image is None or max(image.shape[:2]) > 1024:
            raise ValueError("無法讀取分析畫面")
        h, w = image.shape[:2]
        with self.lock:
            self.net.setInputSize((w, h))
            _, rows = self.net.detect(image)
        result = dict(faces=[], face_count=0 if rows is None else len(rows))
        if rows is None:
            return result
        for row in rows:
            x, y, fw, fh = map(float, row[:4])
            result["faces"].append(dict(x=x/w, y=y/h, w=fw/w, h=fh/h))
        if len(rows) != 1:
            return result
        points = rows[0][4:14].reshape(5, 2).astype(float)
        dx, dy = (x+fw/2)/w - 0.5, (y+fh/2)/h - 0.5
        ratio = fw*fh/(w*h)
        hint = ""
        if abs(dx) > cfg.max_center_offset:
            hint = "請向畫面左側移動" if dx > 0 else "請向畫面右側移動"
        elif abs(dy) > cfg.max_center_offset:
            hint = "請稍微往上移動" if dy > 0 else "請稍微往下移動"
        elif ratio < cfg.min_face_ratio:
            hint = "臉部占比太小，請靠近鏡頭"
        elif ratio > cfg.max_face_ratio or x < 0 or y < 0 or x+fw > w or y+fh > h:
            hint = "請稍微後退，讓全臉入鏡"
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        yy, xx = np.ogrid[:h, :w]
        mask = ((xx-x-fw*.5)/max(1,fw*.42))**2 + ((yy-y-fh*.51)/max(1,fh*.44))**2 <= 1
        left = mask & (xx < points[2, 0])
        right = mask & ~left
        if not left.any() or not right.any():
            return result
        l, r = float(gray[left].mean()), float(gray[right].mean())
        face = gray[mask]
        # A normal mean can conceal local highlights or deep shadows.
        highlights = np.count_nonzero(face >= cfg.highlight_gray)
        shadows = np.count_nonzero(face <= cfg.shadow_gray)
        sharpness = cv2.Laplacian(gray, cv2.CV_64F)[mask].var()
        result.update(**pose(points), centered=not hint, position_note=hint,
                      face_ratio=round(ratio, 4), face_brightness=round(float(face.mean()), 1),
                      highlight_percent=round(100 * highlights / face.size, 2),
                      shadow_percent=round(100 * shadows / face.size, 2),
                      left_face_brightness=round(l, 1), right_face_brightness=round(r, 1),
                      brightness_difference=round(abs(l-r), 1), sharpness_score=round(float(sharpness), 1))
        return result
