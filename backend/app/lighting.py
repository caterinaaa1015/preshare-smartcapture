from .config import THRESHOLDS as cfg


class AutoLightingController:
    """A step requires a fresh reading and two consistent requests."""
    def __init__(self, lamp):
        self.lamp = lamp
        self.auto = True
        self.manual = 0
        self.reset()

    def reset(self):
        self.started = self.last_step = self.last_seq = None
        self.steps = self.direction = self.votes = 0
        self.locked = ""
        self.rising = False

    def set_mode(self, auto, level=0):
        self.reset()
        self.auto, self.manual = auto, level
        self.lamp.command(0, auto)

    def safe(self, reason):
        self.reset()
        self.manual = 0
        if self.lamp.level:
            self.lamp.command(0, self.auto)
        return reason

    def update(self, now, sensor, brightness, dev):
        lux, level = sensor["measured"], self.lamp.level
        if not sensor["online"] or lux is None or sensor["distance"] is None:
            return self.safe("感測資料異常，已停止補光")
        if not sensor["ack"]:
            if self.last_step is not None and now-self.last_step < cfg.data_stale_seconds:
                return "等待設備回報"
            return self.safe("補光設備無回應")
        if not self.auto:
            if level != self.manual:
                self.lamp.command(self.manual, False)
                self.last_step = now
            return "手動調整"
        if lux > cfg.light_bright and level and (sensor["ambient"] or 0) <= cfg.light_bright:
            self.lamp.command(0, True)
            self.locked = "回讀過亮，已停用補光，請重設"
            return self.locked
        if lux > cfg.light_bright or (sensor["ambient"] or 0) > cfg.light_bright:
            return self.safe("環境過亮，補光已關閉")
        if brightness is None and not dev:
            return self.safe("等待單一人臉")
        dark = not dev and brightness < cfg.face_brightness_low
        bright = not dev and brightness > cfg.face_brightness_high
        if self.started is not None and now-self.started >= cfg.light_timeout:
            self.locked = "調整逾時，請改善環境光"
        if self.locked:
            return self.locked
        if self.last_step is not None and now-self.last_step < cfg.light_wait:
            return "等待重新量測"
        if sensor["seq"] == self.last_seq:
            return "等待新照度"
        self.last_seq = sensor["seq"]
        margin = cfg.light_hysteresis
        step_lux = sensor.get("step_lux", margin*2)
        direction = 0
        if bright:
            direction = -1 if level else 0
        elif lux < cfg.light_dark + (margin if self.rising else 0) or dark:
            direction = 1
        elif level and lux-step_lux >= cfg.light_dark + 2*margin:
            direction = -1
        if not direction:
            self.reset()
            return "臉部過亮，請降低光源" if bright else ("維持目前亮度" if level else "無需補光")
        if direction == 1 and level == 100:
            self.locked = "已達補光上限，請改善環境光"
            return self.locked
        if self.steps >= cfg.max_steps:
            self.locked = "調整次數已達上限，請改善環境光"
            return self.locked
        self.votes = self.votes+1 if self.direction == direction else 1
        self.direction = direction
        if self.votes < 2:
            return "確認補光需求"
        if self.started is None:
            self.started = now
        self.rising = direction > 0
        self.last_step = now
        self.votes = 0
        self.steps += 1
        self.lamp.command(level+direction*cfg.light_step, True)
        return "逐步提高補光" if direction > 0 else "逐步降低補光"
