import csv
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from backend.app.face_analyzer import FaceAnalyzer, pose
from backend.app.logger import DataLogger
from backend.app.providers import MQTTSensorProvider
from backend.app.session import Session
from backend.app.validation import DistanceFilter, distance_state, light_state


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analyzer = FaceAnalyzer()
        cls.img = cv2.imread("tests/astronaut.png")[:240,15:441]
        cls.frame = cls.inspect(cls.img)

    @classmethod
    def inspect(cls, img):
        return cls.analyzer.analyze(cv2.imencode(".jpg",img)[1])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch.dict("os.environ", PRESHARE_DATA=temp.name):
            self.log = DataLogger()
        self.session = Session("mock", self.log)
        self.session.camera = True
        self.t = 0

    def ticks(self, count=1, frame=None):
        for i in range(count):
            self.t += .2
            self.session.action(dict(type="ping"), self.t)
            state = self.session.analyze(self.frame if frame is None else frame, self.t, False)
        return state

    def test_boundaries(self):
        self.assertEqual([distance_state(x) for x in [None,20,30,55,100,150]],
                         ["ERROR","NEAR","OK","OK","OK","FAR"])
        self.assertEqual([light_state(x) for x in [None,100,200,2000,2500]],
                         ["ERROR","DARK","OK","OK","BRIGHT"])

    def test_median_and_votes(self):
        d = DistanceFilter()
        for i,x in enumerate([55,200,55,55]):
            d.add(x,i)
        self.assertEqual(d.value,55)
        self.assertEqual(d.state,"WAIT")
        d.add(55,4)
        self.assertTrue(d.valid(55))
        d.add(20,5)
        self.assertFalse(d.valid(20))
        self.assertEqual(d.state,"OK")
        for i in range(6,9):
            d.add(20,i)
        self.assertEqual(d.state,"NEAR")

    def test_real_pixels(self):
        self.assertEqual(self.frame["face_count"],1)
        self.assertTrue(self.frame["pose_ok"])
        self.assertGreater(self.frame["sharpness_score"],45)
        self.assertLess(self.inspect(cv2.convertScaleAbs(self.img,alpha=.65))["face_brightness"],self.frame["face_brightness"])
        self.assertEqual(self.inspect(np.zeros_like(self.img))["face_count"],0)
        self.assertEqual(self.inspect(np.hstack([self.img,self.img]))["face_count"],2)

    def test_pose(self):
        a = np.array([[0,0],[20,0],[10,10],[4,20],[16,20]],float)
        self.assertTrue(pose(a)["pose_ok"])
        for nose in ([19,10],[10,19],[10,2]):
            a[2] = nose
            self.assertFalse(pose(a)["pose_ok"])

    def test_distance_lock(self):
        for x in (20,55,150):
            self.session.provider.distance=x
            self.assertEqual(self.ticks(25)["ready"],x==55)

    def test_auto_feedback(self):
        p = self.session.provider
        p.lux = 100
        self.assertEqual(self.ticks()["level"],0)
        self.assertEqual(self.ticks()["level"],10)
        self.assertEqual(self.ticks(2)["level"],10)
        state = self.ticks(35)
        self.assertEqual(state["level"],30)
        self.assertEqual(state["sensor"]["measured"],220)
        self.assertEqual(state["face"],self.frame)
        p.lux = 2500
        state = self.ticks()
        self.assertEqual(state["level"],0)
        self.assertEqual(state["light_state"],"BRIGHT")
        self.assertFalse(state["ready"])

    def test_manual(self):
        self.session.provider.lux=100
        self.session.action(dict(type="light",auto=False,level=50),0)
        self.assertEqual(self.ticks()["sensor"]["measured"],300)
        self.session.action(dict(type="manual",level=0),0)
        self.assertEqual(self.ticks()["sensor"]["measured"],100)

    def test_faults(self):
        for fault in ("offline","distance","light","led"):
            self.session.provider.fault=fault
            state=self.ticks(20)
            self.assertFalse(state["ready"])
            self.assertEqual(state["level"],0)

    def test_stale(self):
        self.assertTrue(self.ticks(20)["ready"])
        self.assertFalse(self.session.state(self.t+1.5)["ready"])
        self.assertFalse(self.session.state(self.t+4)["sensor"]["online"])

    def test_dev_independent(self):
        self.session.camera=False
        self.session.provider.lux=100
        self.assertEqual(self.ticks(15,{})["level"],0)
        self.session.action(dict(type="dev",on=True),self.t)
        state=self.ticks(25,{})
        self.assertGreater(state["level"],0)
        self.assertEqual(sum(c["status"]=="skip" for c in state["checks"]),7)
        self.assertFalse(state["ready"])

    def test_no_effect(self):
        self.session.provider.lux=100
        self.session.provider.gain=0
        state=self.ticks(130)
        self.assertEqual(state["level"],100)
        self.assertTrue(self.session.light.locked)
        self.assertFalse(state["ready"])
        self.assertLessEqual(self.session.light.steps,12)

    def test_dark_face_stops(self):
        state=self.ticks(100,dict(self.frame,face_brightness=65))
        self.assertFalse(state["ready"])
        self.assertTrue(self.session.light.locked)

    def test_timeout_and_max_steps(self):
        self.session.provider.lux=100
        self.ticks(2)
        self.t += 15
        self.assertIn("逾時",self.ticks()["note"])
        self.session.light.reset()
        self.session.light.steps = 12
        self.assertIn("次數",self.ticks()["note"])

    def test_excessive_feedback_locks_off(self):
        self.session.provider.lux=1990
        state=self.ticks(60,dict(self.frame,face_brightness=60))
        self.assertEqual(state["level"],0)
        self.assertIn("過亮",state["note"])

    def test_cancel_on_light_and_connection(self):
        for change in ({"lux":2500},{"fault":"offline"},{"fault":"light"},{"fault":"distance"}):
            self.session.action(dict(type="mock",lux=500,distance=55),self.t)
            self.assertTrue(self.ticks(20)["ready"])
            self.session.action(dict(type="start"),self.t)
            self.session.action(dict(type="mock",**change),self.t)
            self.assertTrue(self.ticks()["cancelled"])

    def test_dev_still_checks_distance(self):
        self.session.action(dict(type="dev",on=True),self.t)
        self.session.provider.distance = 20
        self.assertFalse(self.ticks(20,{"face_count":0})["ready"])
        self.session.provider.distance = 55
        self.assertTrue(self.ticks(20,{"face_count":0})["ready"])

    def test_countdown_recheck(self):
        for bad in ({},{"face_count":2},dict(self.frame,pose_ok=False),dict(self.frame,sharpness_score=0)):
            self.assertTrue(self.ticks(20)["ready"])
            self.session.action(dict(type="start"),self.t)
            self.assertEqual(self.session.validator.deadline,self.t+3)
            state=self.ticks(1,bad)
            self.assertIsNone(state["countdown"])
            self.assertTrue(state["cancelled"])
        self.assertEqual(self.log.records(),[])

    def test_capture_csv(self):
        self.assertFalse(self.ticks(10)["ready"])
        self.assertTrue(self.ticks(10)["ready"])
        self.session.action(dict(type="start"),self.t)
        self.ticks(15)
        state=self.session.analyze(self.frame,self.t+.1,True)
        self.assertIn("result",state)
        self.ticks(5)
        entry=self.log.records()[0]
        self.assertIsNotNone(entry["after"])
        self.assertIsNone(entry["after"]["face_count"])
        rows=list(csv.DictReader(self.log.csv().lstrip("\ufeff").splitlines()))
        self.assertEqual(rows[0]["capture_status"],"captured")
        self.assertEqual(rows[0]["data_source"],"mock")
        self.assertEqual(len(list(Path(self.log.path).iterdir())),1)

    def test_hardware_stale_or_mock(self):
        with patch("paho.mqtt.client.Client") as client:
            p = MQTTSensorProvider()
            client.return_value.is_connected.return_value=True
            self.assertIsNone(p.latest()["distance"])
            for topic in ["device/status","led/status","sensor/light","sensor/distance"]:
                for source in ["mock","hardware"]:
                    data=dict(source=source,device_id=p.device,timestamp=time.time(),online=True,
                              enabled=False,brightness=0,light_lux=500,distance_cm=55,sensor_valid=True)
                    p.receive(None,None,SimpleNamespace(topic="preshare/"+topic,retain=False,payload=json.dumps(data)))
                    if source=="mock":
                        self.assertNotIn(topic,p.cache)
            self.assertTrue(p.latest()["ack"])
            self.assertEqual(p.latest()["distance"],55)
            with patch("time.time",return_value=time.time()+5):
                self.assertFalse(p.latest()["online"])
                self.assertIsNone(p.latest()["measured"])
            p.disconnected()
            self.assertEqual(p.cache,{})
