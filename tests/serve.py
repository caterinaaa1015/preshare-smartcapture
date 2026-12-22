"""Isolated test server. Generate a Chrome fake camera file from a public test photo."""
import os
from pathlib import Path
import tempfile

import cv2
import uvicorn
from fake_serial import isolated_serial
from model_fixture import start_fixture

start_fixture()

run = Path("tests/run").resolve()
run.mkdir(exist_ok=True)
os.environ.update(APP_MODE="mock", MQTT_PORT="1", MQTT_BROKER="127.0.0.1")
img = cv2.imread("tests/astronaut.png")[:240, 15:441]
frame = cv2.resize(img, (640,360))
with (run/"sample.y4m").open("wb") as out:
    out.write(b"YUV4MPEG2 W640 H360 F15:1 Ip A1:1 C420jpeg\n")
    buf = cv2.cvtColor(frame,cv2.COLOR_BGR2YUV_I420).tobytes()
    for i in range(15):
        out.write(b"FRAME\n"+buf)
with tempfile.TemporaryDirectory(dir=run) as data, isolated_serial():
    os.environ["PRESHARE_DATA"] = data
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.getenv("PRESHARE_TEST_PORT", "8000")),app_dir="backend",
                headers=[("X-PreShare-Test","isolated")])
