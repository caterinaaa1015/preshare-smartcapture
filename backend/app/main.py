import asyncio
import os
import time
from pathlib import Path
from dataclasses import asdict

import cv2
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from .config import THRESHOLDS
from .face_analyzer import FaceAnalyzer
from .session import Session
from .logger import DataLogger
from .beauty import router as beauty_router
from .serial_board import list_ports

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT/".env")
MODE = os.getenv("APP_MODE", "mock")
if MODE not in ("mock", "hardware", "replay"):
    raise ValueError("APP_MODE must be mock, replay or hardware. Choose USB explicitly on the settings page.")
app = FastAPI(title="PreShare")
app.include_router(beauty_router)
logger = DataLogger()
analyzer = FaceAnalyzer()
hardware = asyncio.Lock()
local_ports = {8000, 5173, int(os.getenv("PRESHARE_TEST_PORT", "8000"))}
origins = {f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in local_ports}


@app.get("/api/health")
def health():
    return dict(ok=True, mode=MODE, analyzer="OpenCV YuNet")


@app.get("/api/config")
def config():
    return dict(mode=MODE, thresholds=asdict(THRESHOLDS))


@app.get("/api/ports")
def ports():
    # Discovery alone must not open or reset any serial port.
    return {"ports": list_ports()}


@app.get("/api/records")
def records():
    return logger.records()


@app.get("/api/records.csv")
def export(id: int | None = None):
    return Response(logger.csv(id), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="PreShare.csv"'})


@app.websocket("/ws")
async def stream(ws: WebSocket):
    if ws.headers.get("origin") not in origins:
        await ws.close(code=1008)
        return
    await ws.accept()
    mode = ws.query_params.get("mode", MODE)
    if mode not in ("mock", "hardware", "usb", "replay"):
        await ws.close(code=1008)
        return
    exclusive = mode in ("hardware", "usb")
    if exclusive and hardware.locked():
        await ws.close(code=1013)
        return
    if exclusive:
        await hardware.acquire()
    session = None
    try:
        try:
            session = Session(mode, logger, port=ws.query_params.get("port", ""))
        except (ValueError, OSError):
            if mode not in ("usb", "replay"):
                raise
            await ws.close(code=4001 if mode == "usb" else 4002)
            return
        session.last_ping = time.monotonic()
        await ws.send_json(session.state(session.last_ping))
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=0.25)
            except asyncio.TimeoutError:
                now = time.monotonic()
                await ws.send_json(session.state(now))
                if now-session.last_ping > 8:
                    break
                continue
            if msg["type"] == "websocket.disconnect":
                break
            now = time.monotonic()
            if now-session.last_ping > 8:
                break
            data = msg.get("bytes")
            if data is not None:
                if len(data)>600000 or not data[1:3] == b"\xff\xd8":
                    raise ValueError("Invalid JPEG")
                session.state(now)
                try:
                    frame = await asyncio.to_thread(analyzer.analyze, data[1:])
                except (cv2.error, ValueError):
                    frame = {}
                state = session.analyze(frame, time.monotonic(), data[0] == 1)
                state["received"] = True
            else:
                import json
                action = json.loads(msg["text"])
                session.action(action, now)
                state = session.state(now)
            await ws.send_json(state)
    except WebSocketDisconnect:
        pass
    finally:
        try:
            if session and mode != "mock":
                await asyncio.to_thread(session.close)
        finally:
            if exclusive:
                hardware.release()


dist = ROOT/"frontend/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="site")
