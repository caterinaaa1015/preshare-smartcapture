import math

from .config import THRESHOLDS as cfg
from .lighting import AutoLightingController
from .portrait import PortraitFill
from .providers import MockSensorProvider, MQTTSensorProvider
from .serial_board import SerialProvider, ReplayProvider
from .validation import CaptureValidator, DistanceFilter, light_state


class Session:
    def __init__(self, mode, logger, port=""):
        self.mode, self.logger = mode, logger
        self.board_mode = mode in ("usb", "replay")
        if mode == "usb":
            self.provider = SerialProvider(port)
        elif mode == "replay":
            self.provider = ReplayProvider()
        elif mode == "mock":
            self.provider = MockSensorProvider()
        elif mode == "hardware":
            self.provider = MQTTSensorProvider()
        else:
            raise ValueError("未知資料來源")
        # FACE and standalone board AUTO must never control D7 together.
        self.fill = PortraitFill(self.provider) if mode == "usb" else None
        self.light = None if self.board_mode else AutoLightingController(self.provider.lamp)
        self.validator = CaptureValidator()
        self.dist = DistanceFilter()
        self.dev = self.camera = False
        self.frame = {}
        self.last_frame = self.last_ping = -100
        self.before = self.pending = None
        self.sample_time = -1
        self.control_error = ""
        self.pause_on_timeout = False

    def close(self):
        if self.mode != "mock":
            self.provider.close()

    def control_board(self, auto):
        if self.mode == "usb":
            if self.fill.active:
                if not auto:
                    self.fill.stop()
                return
            if auto and self.provider.latest().get("cap"):
                return  # Standalone AUTO is reserved for the legacy interface.
            self.control_error = "" if self.provider.control(auto) else "指令未送達，請確認 USB 連線"

    def action(self, msg, now):
        kind = msg["type"]
        if kind == "ping":
            self.last_ping = now
            self.pause_on_timeout = False
            return
        if kind == "start":
            if self.validator.deadline is None and self.state(now)["ready"]:
                self.validator.deadline = now+3
                self.validator.cancelled = ""
                self.before = self.logger.snapshot(self.latest)
            return
        if kind == "cancel":
            self.validator.deadline = None
            return
        if kind == "hidden" and self.fill:
            if self.fill.active:
                self.control_board(False)
            self.validator = CaptureValidator()
            return
        if kind == "camera":
            if self.camera and not msg["on"]:
                self.control_board(False)
            self.camera = bool(msg["on"])
            self.frame = {}
        elif self.board_mode:
            if kind == "board" and self.mode == "usb" and type(msg.get("auto")) is bool:
                if msg["auto"] and now - self.last_ping > cfg.data_stale_seconds:
                    return
                self.control_board(msg["auto"])
            elif kind == "portrait" and self.fill:
                if self.validator.deadline is not None or not self.fill.settings(msg):
                    return
                if (msg.get("enable") is True and (self.fill.source == "lux" or self.camera)
                        and now-self.last_ping < cfg.data_stale_seconds):
                    self.control_error = ""
                    self.fill.enable(now, self.provider.latest())
            elif kind == "restart" and self.mode == "replay":
                self.provider.restart()
            else:
                return
        elif kind == "reset":
            self.light.set_mode(True)
        elif kind == "dev" and self.mode == "mock":
            self.dev = bool(msg["on"])
            self.light.set_mode(True)
        elif kind == "mock" and self.mode == "mock":
            p = self.provider
            for k, low, high in [("lux",0,3000),("distance",2,400),("gain",0,3000)]:
                if k in msg:
                    value = float(msg[k])
                    if not math.isfinite(value) or not low <= value <= high:
                        raise ValueError("超出模擬範圍")
                    setattr(p,k,value)
            p.fault = msg.get("fault", "")
            if self.light.auto and ("lux" in msg or "gain" in msg):
                self.light.reset()
            return
        elif kind == "light":
            self.light.set_mode(bool(msg["auto"]), min(100, max(0,int(msg.get("level",0)))))
        elif kind == "manual" and not self.light.auto:
            self.light.manual = min(100,max(0,int(msg["level"])))
            return
        else:
            return
        self.validator = CaptureValidator()

    def state(self, now):
        p = self.provider
        s = p.latest()
        if self.mode == "mock":
            # Multiple WebSocket events may arrive within one sampling period.
            if now - self.sample_time >= 0.19:
                self.sample_time = now
            s["seq"] = s["distance_seq"] = self.sample_time
            s["step_lux"] = cfg.light_step*p.gain/100
        frame = self.frame if self.camera and now-self.last_frame <= cfg.frame_timeout else {}
        if now-self.last_ping > cfg.data_stale_seconds:
            # Don't wait for socket teardown to pause a live board. The page
            # must request AUTO again after a lost heartbeat.
            if self.mode == "usb" and not self.pause_on_timeout and s["online"]:
                self.control_board(False)
                self.pause_on_timeout = True
            s.update(online=False, measured=None, distance=None, ambient=None, actual=None, ack=False)
            if self.board_mode:
                s.update(filtered_lux=None, command=None, board=None, target=None, pwm=None, message="網頁連線逾時")
        if self.fill and self.fill.active:
            if (now-self.last_ping > cfg.data_stale_seconds or
                    (self.fill.source == "face" and (now-self.last_frame > cfg.frame_timeout or not self.camera))):
                self.fill.stop("相機或網頁暫停更新，請重新啟用補光")
            else:
                self.fill.update(now, s, frame, self.last_frame)
            if now-self.last_ping <= cfg.data_stale_seconds:
                s = p.latest()
        if self.board_mode:
            if s["ack"] and s["board"] == "PAUSED":
                self.control_error = ""
            note = self.control_error or (self.fill.note if self.fill and s["online"] else "") or s["message"]
            level, auto = s["command"], s["board"] in ("AUTO","FACE")
        else:
            self.dist.add(s["distance"], s["distance_seq"])
            note = self.light.update(now, s, frame.get("face_brightness"), self.dev)
            if self.light.lamp.level != s["actual"]:
                s = p.latest() if s["online"] else s
            level, auto = p.lamp.level, self.light.auto
        portrait = self.fill.info(frame, s) if self.fill and s.get("cap") == 40 else None
        valid = self.validator.evaluate(now, s, self.dist, frame, self.dev, self.camera, note,
                                        use_face_ratio=self.board_mode, portrait=portrait)
        self.latest = dict(mode=self.mode, dev=self.dev, face=frame, sensor=s, median=self.dist.value,
                           camera=self.camera, portrait=portrait,
                           distance_state="UNAVAILABLE" if self.board_mode else self.dist.state,
                           light_state=light_state(s["measured"]), level=level, auto=auto, note=note,
                           mock=dict(lux=p.lux,distance=p.distance,gain=p.gain,fault=p.fault)
                           if self.mode=="mock" else None, **valid)
        if self.pending and now >= self.pending[1]:
            # An immediate retake may already have a new face on screen.
            self.logger.after(self.pending[0], dict(self.latest, face={}))
            self.latest["updated"] = self.pending[0]
            self.pending = None
        if self.validator.deadline and now-self.validator.deadline > 1.5:
            self.validator.deadline = None
            self.latest["countdown"] = None
            self.validator.cancelled = "擷取畫面逾時"
        return self.latest

    def analyze(self, frame, now, final):
        self.frame, self.last_frame = frame, now
        state = self.state(now)
        if final and state["ready"] and state["countdown"] == 0:
            result = self.logger.capture(state, self.before)
            self.pending = (result["id"], now+0.6)
            self.validator = CaptureValidator()
            self.camera = False
            self.dev = False
            if self.board_mode:
                self.control_board(False)
            else:
                self.light.set_mode(True)
            state.update(countdown=None, result=result)
        return state
