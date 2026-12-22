import csv
import io
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone


class DataLogger:
    def __init__(self):
        self.path = Path(os.getenv("PRESHARE_DATA") or Path(os.getenv("LOCALAPPDATA", Path.home()))/"PreShare")
        self.path.mkdir(parents=True, exist_ok=True)
        self.db = self.path/"captures.sqlite"
        self.execute("CREATE TABLE IF NOT EXISTS captures (id INTEGER PRIMARY KEY, metadata TEXT, prior TEXT, later TEXT)")

    def execute(self, query, params=()):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            cur = conn.execute(query, params)
            return cur.fetchall() if cur.description else cur.lastrowid

    @staticmethod
    def snapshot(state):
        s, f = state["sensor"], state["face"]
        fill = state.get("portrait") or {}
        use_lux = fill.get("source") == "lux"
        status = "replay" if state["mode"] == "replay" else "development" if state["dev"] else "captured"
        return dict(timestamp=datetime.now(timezone.utc).isoformat(), data_source=state["mode"],
                    distance_cm=state["median"], ambient_light_lux=s["ambient"], measured_light_lux=s["measured"],
                    led_brightness_percent=s["actual"], led_command_percent=state["level"],
                    **{k:f.get(k) for k in ("face_brightness","left_face_brightness","right_face_brightness",
                         "brightness_difference","sharpness_score","face_count")},
                    capture_status=status,
                    distance_source={"usb":"face_ratio", "replay":"face_ratio", "mock":"mock"}.get(state["mode"], "ultrasonic"),
                    face_ratio=f.get("face_ratio"), filtered_light_lux=s.get("filtered_lux"),
                    led_target_percent=s.get("target"), led_pwm=s.get("pwm"), board_state=s.get("board"),
                    replay_seconds=s.get("replay_seconds"),
                    highlight_percent=f.get("highlight_percent"), shadow_percent=f.get("shadow_percent"),
                    fill_target=None if use_lux else fill.get("target"),
                    fill_limit=fill.get("limit"), fill_source=fill.get("source"),
                    fill_cutoff_lux=fill.get("cutoff") if use_lux else None)

    def capture(self, state, before):
        record = self.snapshot(state)
        key = self.execute("INSERT INTO captures(metadata,prior) VALUES(?,?)", (json.dumps(record), json.dumps(before)))
        return dict(id=key, record=record, before=before, after=None)

    def after(self, key, state):
        self.execute("UPDATE captures SET later=? WHERE id=?", (json.dumps(self.snapshot(state)),key))

    def records(self):
        return [dict(id=k, record=json.loads(r), before=json.loads(b), after=json.loads(a) if a else None)
                for k,r,b,a in self.execute("SELECT * FROM captures ORDER BY id DESC")]

    def csv(self, key=None):
        rows = [r["record"] for r in self.records() if key is None or r["id"] == key]
        if not rows:
            return ""
        out = io.StringIO()
        # Legacy SQLite rows lack the USB fields. Keep stable order and blanks.
        writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
        return "\ufeff"+out.getvalue()
