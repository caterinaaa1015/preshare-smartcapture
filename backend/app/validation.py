from collections import deque
from statistics import median

from .config import THRESHOLDS as cfg


def distance_state(x):
    return "ERROR" if x is None else "NEAR" if x < cfg.distance_near else "FAR" if x > cfg.distance_far else "OK"


def light_state(x):
    return "ERROR" if x is None else "DARK" if x < cfg.light_dark else "BRIGHT" if x > cfg.light_bright else "OK"


class DistanceFilter:
    def __init__(self):
        self.samples = deque(maxlen=3)
        self.votes = deque(maxlen=3)
        self.last = self.value = None
        self.state = "WAIT"

    def add(self, x, seq):
        if x is None:
            self.__init__()
            self.state = "ERROR"
        elif seq != self.last:
            self.last = seq
            self.samples.append(x)
            if len(self.samples) == 3:
                self.value = median(self.samples)
                self.votes.append(distance_state(self.value))
                if len(self.votes) == 3 and len(set(self.votes)) == 1:
                    self.state = self.votes[0]

    def valid(self, raw):
        # Immediate safety veto even when the displayed stable state is delayed.
        return self.state == distance_state(raw) == distance_state(self.value) == "OK" and list(self.votes) == ["OK"]*3


class CaptureValidator:
    def __init__(self):
        self.since = self.deadline = None
        self.cancelled = ""

    def evaluate(self, now, s, dist, frame, dev, camera, note, use_face_ratio=False, portrait=None):
        checks = []
        one = frame.get("face_count") == 1 and "face_brightness" in frame
        b = frame.get("face_brightness", -1)
        light = light_state(s["measured"])
        ds = distance_state(s["distance"])

        def check(name, ok, hint, visual=False, waiting=False):
            status = "skip" if visual and dev else "pass" if ok else "wait" if waiting else "fail"
            checks.append(dict(name=name, status=status, hint=hint))

        if use_face_ratio:
            check("照度資料有效", s["online"] and s["ack"] and light != "ERROR" and s["board"] in ("AUTO","PAUSED","FACE"),
                  s.get("message") or "等待穩定的照度資料")
        else:
            check("感測資料有效", s["online"] and light != "ERROR" and ds != "ERROR" and s["ack"],
                  "裝置離線，請確認連線" if not s["online"] else "光照感測器異常" if light == "ERROR" else
                  "超音波感測器異常" if ds == "ERROR" else "等待補光設備回應")
        check("攝影機運作中", camera and bool(frame), "等待影像分析" if camera else "請開啟攝影機", True, True)
        check("單一人臉", one, "請確認畫面中只有一位使用者" if frame.get("face_count", 0)>1 else "請將臉部移至畫面中央", True, not frame)
        check("人臉位置適中", frame.get("centered"), frame.get("position_note") or "請移至畫面中央", True, not one)
        if use_face_ratio:
            ratio = frame.get("face_ratio") or 0
            check("臉部占比適中", one and cfg.min_face_ratio <= ratio <= cfg.max_face_ratio,
                  "請稍微靠近鏡頭" if ratio < cfg.min_face_ratio else "請稍微向後移動", waiting=not one)
        else:
            check("拍攝距離適合", dist.valid(s["distance"]),
                  {"NEAR":"請稍微向後移動","FAR":"請稍微靠近鏡頭"}.get(ds,"正在確認拍攝距離"), waiting=ds=="OK")
        dark_hint = "請增加環境光" if use_face_ratio else note
        by_face = portrait and portrait["active"] and portrait.get("source") == "face"
        if portrait:
            check("臉部高光正常", one and not portrait["clipped"],
                  "臉部高光過多，請調低主光或改變角度", waiting=not one)
            # A dim sensor beside the camera should not force fill onto a well-lit subject.
            exposed = one and cfg.face_brightness_low <= b <= cfg.face_brightness_high
            check("現場光線適合", light == "OK" or (light == "DARK" and exposed),
                  "環境光線過亮，請降低環境光" if light == "BRIGHT" else
                  note if by_face else "請確認感測器沒有遮擋，並調整拍攝光線", waiting=not one)
        else:
            check("環境光線充足", light == "OK", "環境光線過亮，請降低環境光" if light=="BRIGHT" else "環境光線不足，"+dark_hint)
        check("臉部亮度正常", cfg.face_brightness_low <= b <= cfg.face_brightness_high,
              (note if by_face else "臉部過暗，請增加實際光源")
              if b < cfg.face_brightness_low else "臉部過亮，請降低光源", True, not one)
        check("左右光線均勻", frame.get("brightness_difference",999) <= cfg.max_side_brightness_difference,
              "臉部光線不均，請調整位置", True, not one)
        check("影像清晰", frame.get("sharpness_score",0) >= cfg.min_sharpness,
              "目前影像較模糊，請保持穩定", True, not one)
        check("臉部角度適合", frame.get("pose_ok"), frame.get("pose_note") or "請正對鏡頭", True, not one)
        reason = next((c["hint"] for c in checks if c["status"] in ("fail","wait")), "")
        if reason or not camera or not frame:
            self.since = None
            if self.deadline is not None:
                self.cancelled = reason or "攝影機中斷"
                self.deadline = None
        elif self.since is None:
            self.since = now
        progress = min(1, (now-self.since)/cfg.stable_seconds) if self.since is not None else 0
        ready = progress == 1
        guide = reason or ("測試模式需開啟攝影機才能拍攝" if not camera or not frame else
                           "已就緒，請保持姿勢" if ready else "請保持穩定")
        return dict(checks=checks, guide=guide, ready=ready, progress=progress, cancelled=self.cancelled,
                    countdown=None if self.deadline is None else max(0, self.deadline-now))
