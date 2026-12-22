"""USB fill light. The PC chooses one source and the board enforces the ceiling."""
import math

from .config import THRESHOLDS as cfg


def clipped(frame):
    return frame.get("highlight_percent", 0) >= cfg.max_highlight_percent


def brightness_advice(frame, lux, level, target):
    if lux is None:
        return "等待照度資料"
    if lux > cfg.light_bright:
        return "照度過高，請避開直射光"
    b = frame.get("face_brightness")
    if b is None or frame.get("face_count") != 1:
        return "請讓一張臉完整入鏡"
    if clipped(frame) or b > cfg.face_brightness_high:
        return "臉部過亮，正在收光" if level else "臉部過亮，請調低主燈或避開直射光"
    if frame.get("brightness_difference", 0) > cfg.max_side_brightness_difference:
        return "左右光線不均，請調整燈條角度或增加柔光"
    if frame.get("shadow_percent", 0) >= cfg.max_shadow_percent and b < target-5:
        return "臉部暗區偏多"
    if b < target - cfg.fill_margin:
        return "臉部偏暗"
    if b > target + cfg.fill_margin:
        return "臉部偏亮" if level else "環境光已足夠，無需補光"
    return "臉部亮度適中"


class PortraitFill:
    def __init__(self, provider):
        self.provider = provider
        self.source = "lux"
        self.cutoff = cfg.sensor_off_lux
        self.target = cfg.fill_target
        self.limit = cfg.fill_limit
        self.active = False
        self.note = ""
        self.requested = 0
        self.baseline = None

    def settings(self, msg):
        target, limit = msg.get("target", self.target), msg.get("limit", self.limit)
        # The previous UI sent a camera-only enable without a source.
        source = msg.get("source", "face" if msg.get("enable") is True else self.source)
        cutoff = msg.get("cutoff", self.cutoff)
        if (type(target) is not int or not 100 <= target <= 155 or
                source not in ("lux", "face") or type(cutoff) is not int or not 100 <= cutoff <= 600 or
                type(limit) is not int or not 5 <= limit <= 40):
            return False
        if source != self.source:
            if self.active:
                self.stop()
            else:
                self.note = ""
            self.source = source
        self.cutoff = cutoff
        self.target, self.limit = target, limit
        self.reset_votes()
        self.ceiling = limit
        self.updates = 0
        self.blocked = False
        return True

    def reset_votes(self):
        self.direction = self.votes = 0
        self.last_sample = self.last_frame = None

    def enable(self, now, sensor):
        if (self.active or sensor.get("cap") != 40 or not sensor["online"] or
                not sensor["ack"] or sensor["board"] != "PAUSED"):
            return
        self.reset_votes()
        self.ceiling = self.limit
        self.active = True
        self.note = ""
        self.lux_seq = sensor.get("seq")
        self.baseline = None
        self.reduced_at_lux = None
        self.delivered_at = None
        self.updates = 0
        self.blocked = False
        self.send(now, 0)

    def stop(self, reason=""):
        self.active = False
        self.baseline = None
        self.note = reason
        if not self.provider.control(False):
            self.note = "未確認暫停，請檢查 USB 連線"
        self.requested = 0

    def send(self, now, level):
        if not self.provider.face_level(level):
            self.stop("調光指令未確認，請重新啟用")
            return
        self.sent_at = now
        if self.requested != level:
            self.delivered_at = None
            self.reset_votes()
        self.requested = level

    def update(self, now, s, frame, stamp):
        if not self.active:
            return
        if (not s["online"] or s.get("cap") != 40 or s["measured"] is None or
                (s.get("pending") != "FACE" and s["board"] != "FACE")):
            self.stop("補光已中斷，請確認連線後重新啟用")
            return
        if self.source == "lux":
            self.update_lux(now, s)
            return
        b = frame.get("face_brightness")
        single = frame.get("face_count") == 1 and b is not None
        high = single and (clipped(frame) or b > cfg.face_brightness_high)
        over = s["measured"] > cfg.light_bright
        if not single:
            self.baseline = None
        elif self.baseline is None and not self.requested and s["ack"] and s["command"] == 0:
            self.baseline = b
        self.note = brightness_advice(frame, s["measured"], self.requested, self.target)
        unsafe = not single or high or over
        if unsafe:
            self.reset_votes()
            if self.requested:
                # Never let a pending increase delay an emergency off.
                if not s["ack"]:
                    self.stop("拍攝條件改變，補光已暫停")
                    return
                if high:
                    # Do not repeat an overshoot, even when auto exposure darkens again.
                    self.ceiling = max(0, self.requested - cfg.fill_step)
                    self.reduced_at_lux = s["measured"]
                self.send(now, 0)
                return
        if not s["ack"]:
            self.note = "等待開發板確認亮度"
            return  # Missing ack must not extend the board watchdog.
        if s["command"] != self.requested or s["target"] != self.requested:
            self.stop("開發板指令不一致，請重新啟用")
            return
        if self.delivered_at is None:
            self.delivered_at = now
        if not unsafe:
            new = self.next_level(now, s, frame, stamp)
            if new != self.requested:
                self.send(now, new)
                return
        if now - self.sent_at >= cfg.fill_heartbeat:
            self.send(now, self.requested)

    def lux_target(self, s):
        lux = s.get("filtered_lux")
        if type(lux) not in (float, int) or not math.isfinite(lux) or lux < 0:
            return None
        fraction = (self.cutoff - lux) / (self.cutoff - cfg.sensor_full_lux)
        return int(self.limit * min(1, max(0, fraction)) + 0.5)

    def update_lux(self, now, s):
        # Pnn addresses a PWM setpoint. Using it instead of standalone 'A'
        # retains the USB watchdog even when the camera is intentionally off.
        target = self.lux_target(s)
        if target is None or s.get("seq") is None:
            self.stop("照度讀值無效，請檢查 BH1750")
            return
        if not s["ack"]:
            self.note = "等待開發板確認亮度"
            return
        if s["command"] != self.requested or s["target"] != self.requested:
            self.stop("補光指令不一致，請重新啟用")
            return
        current = self.requested
        if abs(target-current) == 1 and target not in (0, self.limit) and current > 0:
            target = current  # Ignore small fluctuations except at the endpoints.
        self.note = ("光線充足，燈條待命" if target == current == 0 else
                     "照度下降，逐步補光" if target > current else
                     "正在降低補光" if target < current else
                     "已達補光上限" if current == self.limit else "維持目前補光")
        if s["seq"] != self.lux_seq:
            self.lux_seq = s["seq"]
            delta = max(-cfg.sensor_step, min(cfg.sensor_step, target-current))
            level = min(self.limit, current + delta)
            if level != current:
                self.send(now, level)
                return
        if now - self.sent_at >= cfg.fill_heartbeat:
            self.send(now, current)

    def next_level(self, now, s, frame, stamp):
        current = self.requested
        if current > self.limit:
            return self.limit
        if now - self.delivered_at < cfg.fill_settle:
            self.note = "等待相機曝光穩定"
            return current
        b = frame["face_brightness"]
        # The BH1750 can see a wall or the LED itself. A low lux value alone
        # must never brighten a correctly exposed face.
        shadows = frame.get("shadow_percent", 0) >= cfg.max_shadow_percent
        dark = b < self.target - cfg.fill_margin or (shadows and b < self.target-5)
        bright = b > self.target + cfg.fill_margin
        if dark and (not frame.get("centered") or not frame.get("pose_ok")):
            self.reset_votes()
            self.note = "請正對鏡頭並移到畫面中央"
            return 0
        if dark and frame.get("brightness_difference", 0) > cfg.max_side_brightness_difference:
            self.reset_votes()
            return current
        direction = 1 if dark else -1 if bright and current else 0
        if dark and self.reduced_at_lux is not None and s["measured"] < self.reduced_at_lux * 0.75:
            self.ceiling = self.limit
            self.reduced_at_lux = None
        if not direction:
            self.reset_votes()
            self.updates = 0
            return current
        if direction > 0 and (current >= self.ceiling or self.blocked):
            self.note = ("已限制補光，請改善主光或重新設定上限" if self.blocked or self.ceiling < self.limit
                         else "已達補光上限，請增加環境光或微調上限")
            return current
        self.note = "確認臉部偏暗" if dark else "確認臉部偏亮"
        if stamp == self.last_frame or self.last_sample == s["seq"]:
            return current
        self.last_sample, self.last_frame = s["seq"], stamp
        self.votes = self.votes + 1 if self.direction == direction else 1
        self.direction = direction
        if self.votes < 2:
            return current
        self.updates += 1
        if self.updates > cfg.max_steps and direction > 0:
            self.blocked = True
            self.note = "調光次數已達上限，請檢查主光與感測器位置"
            return current
        if direction < 0:
            # Avoid bouncing back to the previous setting under steady light.
            self.ceiling = min(self.ceiling, max(0, current-1))
            self.reduced_at_lux = s["measured"]
        return max(0, min(self.ceiling, current + direction * cfg.fill_step))

    def info(self, frame, s):
        return dict(active=self.active, target=self.target, limit=self.limit, baseline=self.baseline,
                    source=self.source, cutoff=self.cutoff, full_lux=cfg.sensor_full_lux,
                    lux_target=self.lux_target(s) if self.source == "lux" else None,
                    margin=cfg.fill_margin, requested=self.requested if self.active else None,
                    advice=brightness_advice(frame, s["measured"], s["command"], self.target),
                    clipped=clipped(frame))
