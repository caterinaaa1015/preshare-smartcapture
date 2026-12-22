"""Loopback-only contract test. Images are echoed for transport checks, no AI inference."""
import base64
import json
import os
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from threading import Thread


class Fixture(BaseHTTPRequestHandler):
    def reply(self, item):
        self.send_response(200)
        self.send_header("Content-Type","image/jpeg" if isinstance(item,bytes) else "application/json")
        self.end_headers()
        self.wfile.write(item if isinstance(item,bytes) else json.dumps(item).encode())

    def do_GET(self):
        if self.path == "/api/health":
            self.reply({"status":"ok"})
        elif self.path == "/":
            self.reply(b"const defaultBare={name:'bareface1.png',data:'iVBORw0KGgo='}; mode='two_stage_reference'")
        elif self.path in self.server.images:
            self.reply(self.server.images[self.path])
        else:
            self.send_error(404)

    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/api/run" and data["mode"] == "two_stage_reference"
        assert set(data)=={"mode","uploads"}
        assert set(data["uploads"]) == {"makeup","bare_reference","style_reference"}
        assert data["uploads"]["bare_reference"] == {"name":"bareface1.png","data":"iVBORw0KGgo="}
        assert data["uploads"]["style_reference"]["name"] == "style_reference.png"
        photo=base64.b64decode(data["uploads"]["makeup"]["data"])
        assert photo.startswith(b"\xff\xd8")
        paths={name:"/result/test/"+name+".jpg" for name in ("makeup","removed","transferred")}
        self.server.images={url:photo for url in paths.values()}
        self.reply({"run_id":"fixture_123","delete_token":"test-only","images":paths})

    def do_DELETE(self):
        if self.path!="/api/run/fixture_123" or self.headers.get("X-Delete-Token")!="test-only":
            self.send_error(403)
            return
        self.server.images.clear()
        self.reply({"ok":True})


def start_fixture():
    server=ThreadingHTTPServer(("127.0.0.1",0),Fixture)
    server.images={}
    os.environ["PRESHARE_MODEL_URL"]=f"http://127.0.0.1:{server.server_port}"
    Thread(target=server.serve_forever,daemon=True).start()
