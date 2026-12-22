"""Test-only AMB82 for the isolated browser server. No physical serial access."""
import os
import re
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch

import serial
from serial.tools import list_ports


def mock_ports():
    ports = [SimpleNamespace(device="COM99", description="測試用 AMB82", vid=0x1A86, hwid="USB TEST")]
    if os.getenv("PRESHARE_TEST_FACE_PORT") == "1":
        ports.append(SimpleNamespace(device="COM98", description="測試用 AMB82 FACE",
                                     vid=0x1A86, hwid="USB TEST FACE"))
    return ports


class FakeSerial:
    def __init__(self, port, baudrate, *, timeout, write_timeout):
        if port not in {p.device for p in mock_ports()} or baudrate != 115200:
            raise OSError("Only simulated ports are available")
        self.timeout = timeout
        self.capable = port == "COM98"
        # Presence alone covers the simulated BH1750. Scope it to this test server.
        self.cover = None
        if self.capable and os.getenv("PRESHARE_TEST_FACE_PORT") == "1":
            test_port = int(os.getenv("PRESHARE_TEST_PORT", "8000"))
            self.cover = Path(__file__).resolve().parent / "run" / f"com98-{test_port}.covered"
        self.mode = "PAUSED"
        self.ambient_target = 14 if self.capable else 36  # 340 lux, capped at 40 or 100%.
        self.target = self.ambient_target
        self.level = 0
        self.deadline = 0
        self.next_sample = 0
        self.lock = Lock()
        self.closed = False
        self.buffer = b""

    def write(self, command):
        with self.lock:
            if self.closed:
                raise OSError("Port closed")
            if command in (b"A", b"0"):
                self.mode = "AUTO" if command == b"A" else "PAUSED"
                self.target = self.ambient_target
                if self.mode == "PAUSED":
                    self.level = 0
                elif not self.capable:
                    self.level = self.target
            elif self.capable and re.fullmatch(rb"P(?:[0-3][0-9]|40)\n", command):
                self.mode = "FACE"
                self.target = int(command[1:3])
                self.deadline = monotonic() + 1.8
            else:
                raise OSError("Unexpected serial command")
        return len(command)

    def read(self, size):
        if self.closed:
            raise OSError("Port closed")
        if not self.buffer:
            wait = min(self.timeout, max(0, self.next_sample - monotonic())) if self.capable else self.timeout
            sleep(wait)
            with self.lock:
                lux = 340
                if self.capable:
                    now = monotonic()
                    if now < self.next_sample:
                        return b""
                    self.next_sample = now + .25
                    if self.cover is not None and self.cover.is_file():
                        lux = 20
                    self.ambient_target = 40 if lux == 20 else 14
                    if self.mode != "FACE":
                        self.target = self.ambient_target
                    if self.mode == "FACE" and now >= self.deadline:
                        self.mode, self.target, self.level = "PAUSED", self.ambient_target, 0
                    elif self.mode == "FACE":
                        self.level = min(self.target, self.level + 4)
                    elif self.mode == "AUTO":
                        self.level += max(-4, min(4, self.target - self.level))
                pwm = (self.level * 255 + 50) // 100
                cap = " cap=40" if self.capable else ""
                self.buffer = (f"{self.mode} lux={lux}.0 filtered_lux={lux}.0 target={self.target}% "
                               f"led_cmd={self.level}% pwm={pwm}{cap}\r\n").encode("ascii")
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def close(self):
        self.closed = True


@contextmanager
def isolated_serial():
    # Install before app.serial_board imports comports by name.
    with patch.object(list_ports, "comports", mock_ports), patch.object(serial, "Serial", FakeSerial):
        yield
