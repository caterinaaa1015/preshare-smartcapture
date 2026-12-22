"""AMB82 USB telemetry and time-based playback of a recorded session.

Only live sessions write to the board. A new or recovered connection requests
pause after the first valid sample. Closing a fresh connection also requests
pause when possible. USB loss cannot guarantee that the board received it.
Only an explicit user request can send A. Level commands require a fresh
cap=40 sample and are never sent to legacy devices. The board's PWM is a
command. There is no lamp or distance feedback here.
"""
import csv
import re
import threading
from bisect import bisect_right
from datetime import datetime
from pathlib import Path
from time import monotonic

try:
    import serial
    from serial.tools.list_ports import comports
except ImportError:  # The recorded USB data can still be replayed offline.
    comports = None


_CSV = (Path(__file__).resolve().parents[2] / "firmware" / "measurements"
        / "auto_light_fixed_USB_20261222_183308.csv")
_STALE = 1.2  # Same timeout as STALE_MS in auto_light_fixed.
_RETRY = 1.0
_ROW = re.compile(
    rb"(AUTO|PAUSED|WARMUP|FACE) lux=([0-9]{1,5}(?:\.[0-9])?) "
    rb"filtered_lux=([0-9]{1,5}(?:\.[0-9])?) target=([0-9]{1,3})% "
    rb"led_cmd=([0-9]{1,3})% pwm=([0-9]{1,3})(?: cap=(40))?"
)
_WAIT = "等待開發板回報照度"
_OFFLINE = "連線中斷或序列埠使用中，正在重試"
_PENDING = {"PAUSED": "已要求暫停，等待開發板確認", "AUTO": "已要求自動補光，等待開發板確認",
            "FACE": "等待開發板確認臉部補光指令"}


def list_ports():
    """Restrict the selection to enumerated USB serial COM devices on Windows."""
    if comports is None:
        return []
    found = {}
    try:
        for device in comports():
            port = device.device.upper()
            if not re.fullmatch(r"COM[1-9][0-9]{0,4}", port):
                continue
            if device.vid is None and not (device.hwid or "").upper().startswith(("USB", "FTDIBUS")):
                continue
            found[port] = device.description or port
    except OSError:
        return []
    return [dict(port=p, description=found[p]) for p in sorted(found, key=lambda x: int(x[3:]))]


def _empty(port, message):
    return dict(port=port, message=message, online=False, ack=False, pending=None, seq=None, cap=None,
                measured=None, filtered_lux=None, target=None, command=None, pwm=None, board=None,
                ambient=None, actual=None, distance=None, distance_seq=None)


def _sample(board, lux, filtered, target, command, pwm, cap=None):
    lux, filtered = float(lux), float(filtered)
    target, command, pwm = int(target), int(command), int(pwm)
    cap = int(cap) if cap is not None else None
    limit = cap if cap is not None else 100
    if not (cap in (None, 40) and 0 <= lux <= 54612.5 and 0 <= filtered <= 54612.5 and 0 <= target <= limit
            and 0 <= command <= limit and pwm == (command * 255 + 50) // 100
            and (board == "AUTO" or (board == "FACE" and cap == 40)
                 or (board in ("PAUSED", "WARMUP") and command == 0))):
        raise ValueError("感測資料超出韌體範圍")
    return dict(board=board, cap=cap, measured=lux, filtered_lux=filtered, target=target,
                command=command, pwm=pwm, online=True, ack=True, pending=None,
                ambient=None, actual=None, distance=None, distance_seq=None)


class SerialProvider:
    def __init__(self, port):
        if not isinstance(port, str) or port not in {p["port"] for p in list_ports()}:
            raise ValueError("請選擇已連接的 USB 序列埠")
        self.port = port
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._link = None
        self._seq = 0
        self._pending_until = 0
        self._clear(_WAIT)
        self._thread = threading.Thread(target=self._run, name=f"AMB82-{port}", daemon=True)
        self._thread.start()

    def _clear(self, message):
        self._face_target = None
        self._snapshot = (0, _empty(self.port, message))

    def _current(self):
        # Writers replace the complete snapshot. Readers never wait for USB I/O.
        expires, row = self._snapshot
        if row["online"] and monotonic() >= expires:
            return _empty(self.port, "開發板資料逾時，等待重新回報")
        return row.copy()

    def latest(self):
        return _empty(self.port, "已中斷連線") if self._stop.is_set() else self._current()

    def _request(self, mode, row, expires, level=None):
        if mode == "FACE":
            data = f"P{level:02d}\n".encode("ascii")
        else:
            data = b"A" if mode == "AUTO" else b"0"
        # Repeats refresh only the firmware watchdog, never our confirmation deadline.
        if mode != "FACE" or level != self._face_target:
            self._face_target = level
            self._pending_until = monotonic() + _STALE
            self._snapshot = (expires, dict(row, ack=False, pending=mode, message=_PENDING[mode]))
        if self._link.write(data) != len(data):
            raise OSError("序列埠寫入失敗")

    def _send(self, mode, row, level=None):
        try:
            self._request(mode, row, self._snapshot[0], level)
            return True
        except (OSError, ValueError):
            self._link = None
            self._clear(_OFFLINE)
            return False

    def control(self, auto):
        """True means a byte was written. Only a later sample can confirm it."""
        with self._lock:
            row = self.latest()
            if (type(auto) is not bool or self._link is None or not row["online"]
                    or (auto and not row["ack"])):
                return False
            return self._send("AUTO" if auto else "PAUSED", row)

    def face_level(self, level: int) -> bool:
        """Send one scoped level or refresh the current request. No automatic resumption."""
        with self._lock:
            row = self.latest()
            if (type(level) is not int or not 0 <= level <= 40 or self._link is None
                    or not row["online"] or row["cap"] != 40 or row["board"] not in ("PAUSED", "FACE")):
                return False
            if not row["ack"]:
                if row["pending"] != "FACE" or level != self._face_target:
                    return False
                if monotonic() >= self._pending_until:
                    self._send("PAUSED", row)
                    return False
            return self._send("FACE", row, level)

    def _line(self, line):
        if line in (b"", b"AUTO enabled", b"PAUSED led_cmd=0% pwm=0 | send A to resume"):
            return  # A control echo has no measurement or sequence number.
        match = _ROW.fullmatch(line)
        if not match:
            if line.startswith(b"BH1750 ERROR"):
                self._clear("BH1750 讀取失敗，請檢查接線")
            elif line.startswith(b"BH1750_CHECK"):
                self._clear("目前為診斷程式，請上傳 portrait_light 或 auto_light_fixed")
            else:
                self._clear(_WAIT)
            return
        board = match[1].decode("ascii")
        try:
            row = _sample(board, *match.groups()[1:])
        except ValueError:
            self._clear("開發板資料異常，等待有效讀值")
            return
        self._seq += 1
        row.update(port=self.port, seq=self._seq, message={
            "PAUSED": "已暫停補光", "WARMUP": "感測器準備中", "AUTO": "開發板自動補光",
            "FACE": "臉部補光"
        }[board])
        now = monotonic()
        previous = self._current()
        pending = previous["pending"]
        face_matches = board == "FACE" and row["target"] == row["command"] == self._face_target
        if (not previous["online"] or row["cap"] != previous["cap"]
                or (pending == "FACE" and board in ("WARMUP", "AUTO"))
                or (pending and now >= self._pending_until)):
            self._request("PAUSED", row, now + _STALE)
        elif pending and (board != pending or (pending == "FACE" and not face_matches)):
            self._snapshot = (now + _STALE, dict(row, ack=False, pending=pending,
                                                 message=_PENDING[pending]))
        elif not pending and (board == "WARMUP" or (board == "AUTO" and previous["board"] != "AUTO")
                              or (board == "FACE" and not face_matches)):
            self._request("PAUSED", row, now + _STALE)
        else:
            if board != "FACE":
                self._face_target = None
            self._snapshot = (now + _STALE, row)

    def _read(self, link):
        partial = bytearray()
        discard = False
        started = 0
        while not self._stop.is_set():
            chunk = link.read(256)
            with self._lock:
                if self._link is not link or self._stop.is_set():
                    return
                if partial and monotonic() - started >= _STALE:
                    discard = True
                    partial.clear()
                for byte in chunk:
                    if byte == 10:
                        if not discard:
                            self._line(bytes(partial).rstrip(b"\r"))
                        partial.clear()
                        discard = False
                    elif not discard:
                        if not partial:
                            started = monotonic()
                        if len(partial) >= 256:
                            self._clear(_WAIT)
                            discard = True
                            partial.clear()
                        else:
                            partial.append(byte)

    def _run(self):
        while not self._stop.is_set():
            link = None
            try:
                if self.port not in {p["port"] for p in list_ports()}:
                    raise OSError("找不到所選序列埠")
                if self._stop.is_set():
                    return
                link = serial.Serial(self.port, 115200, timeout=0.08, write_timeout=0.15)
                with self._lock:
                    self._link = link
                    self._clear(_WAIT)
                self._read(link)
            except (OSError, ValueError):
                pass
            finally:
                with self._lock:
                    if self._stop.is_set() and link is not None and self._current()["online"]:
                        try:
                            link.write(b"0")
                        except (OSError, ValueError):
                            pass
                    self._link = None
                    self._clear(_OFFLINE)
                if link is not None:
                    try:
                        link.close()
                    except OSError:
                        pass
            self._stop.wait(_RETRY)

    def close(self):
        self._stop.set()
        self._thread.join(timeout=0.6)


class ReplayProvider:
    """Loop the USB capture using its original millisecond sample offsets."""
    def __init__(self):
        self._times = []
        self._rows = []
        with _CSV.open(encoding="utf-8-sig", newline="") as stream:
            for r in csv.DictReader(stream):
                try:
                    t = datetime.strptime(r["time"], "%H:%M:%S.%f")
                    sample = _sample("AUTO", r["lux"], r["filtered_lux"], r["target_percent"],
                                     r["led_cmd_percent"], r["pwm"])
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError("回放檔的欄位或數值錯誤") from error
                if not self._times:
                    start = t
                offset = round((t - start).total_seconds() * 1000)
                if self._times and offset <= self._times[-1]:
                    raise ValueError("回放資料時間順序錯誤")
                self._times.append(offset)
                self._rows.append(sample)
        if not self._rows:
            raise ValueError("回放檔沒有資料")
        self._period = self._times[-1] + 250  # Hold the last row for one sampling period.
        self.restart()

    def restart(self):
        self._start = monotonic()

    def latest(self):
        elapsed = max(0, round((monotonic() - self._start) * 1000, 5))
        cycle, offset = divmod(elapsed, self._period)
        index = bisect_right(self._times, offset) - 1
        return dict(self._rows[index], port=None, message="USB 紀錄回放", replay_seconds=offset / 1000,
                    duration=self._period / 1000, seq=int(cycle) * len(self._rows) + index + 1)

    def control(self, auto):
        return False

    def close(self):
        pass
