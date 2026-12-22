"""Local proxy for the private Ubuntu PreShare two-stage API. No image files on disk."""
import base64
import binascii
import json
import os
import re
from http.client import HTTPException as HTTPProtocolError
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel

router = APIRouter(prefix="/api/beauty")
ROLES = ("makeup", "style_reference")
MAX_FILE = 8 * 1024 * 1024
ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def destination():
    url = os.environ.get("PRESHARE_MODEL_URL", "").rstrip("/")
    try:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.hostname and not (
            parts.username or parts.password or parts.query or parts.fragment
        ):
            return url
    except ValueError:
        pass
    raise HTTPException(503, "請在 .env 設定正確的 Ubuntu 模型網址")


def request_model(path, method="GET", data=None, headers=None, timeout=6, limit=1024*1024):
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or ".." in path or "\\" in path:
        raise HTTPException(502, "模型回傳的路徑無效")
    try:
        req = Request(destination()+path, data=data, method=method, headers=headers or {})
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=timeout) as res:
            raw = res.read(limit+1)
            if len(raw)>limit:
                raise HTTPException(502, "模型回應過大")
            return raw
    except HTTPError as exc:
        detail = f"模型服務回應 HTTP {exc.code}"
        try:
            msg = json.loads(exc.read(4096)).get("error")
            if isinstance(msg, str):
                detail += " · " + msg[:200]
        except (ValueError, AttributeError, HTTPProtocolError, OSError):
            pass
        raise HTTPException(502, detail) from exc
    except TimeoutError as exc:
        raise HTTPException(504, "模型回應逾時，請先到 Ubuntu 確認本次紀錄") from exc
    except (URLError, OSError) as exc:
        raise HTTPException(503, "連不到 Ubuntu 模型服務，請確認 Tailscale 與 8785 服務") from exc
    except (HTTPProtocolError, ValueError) as exc:
        raise HTTPException(502, "模型服務的網址或回應格式無效") from exc


def json_response(raw):
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    raise HTTPException(502, "模型服務回應格式不符")


@router.get("/health")
def health(response: Response):
    response.headers["Cache-Control"] = "no-store"
    if json_response(request_model("/api/health")).get("status") != "ok":
        raise HTTPException(503, "Ubuntu 模型服務尚未就緒")
    default_bare()
    return {"online": True, "mode":"two_stage_reference"}


def kind(raw):
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


class BeautyRequest(BaseModel):
    makeup: str
    style_reference: str


def default_bare():
    # The deployed Ubuntu UI embeds the default reference, not a public file URL.
    # Read only the literal, without executing JavaScript or storing the photo.
    page = request_model("/", limit=12*1024*1024)
    match = re.search(
        rb"""const\s+defaultBare\s*=\s*\{\s*name\s*:\s*['"]([\w.-]+)['"]\s*,\s*data\s*:\s*['"]([A-Za-z0-9+/=]+)['"]\s*\}""",
        page,
    )
    if match and b"two_stage_reference" in page:
        try:
            raw = base64.b64decode(match[2],validate=True)
            if len(raw)<=MAX_FILE and kind(raw):
                return {"name":match[1].decode("ascii"),"data":match[2].decode("ascii")}
        except ValueError:
            pass
    raise HTTPException(502,"無法取得 Ubuntu 內建的素顏參考，未送出照片。請確認新版試妝服務。")


@router.post("/run")
def run(body: BeautyRequest, response: Response, x_preshare_consent: str = Header("")):
    response.headers["Cache-Control"] = "no-store"
    if x_preshare_consent != "upload":
        raise HTTPException(403, "請先確認傳送照片")
    uploads = {}
    for role in ROLES:
        encoded = getattr(body,role)
        try:
            if len(encoded) > ((MAX_FILE+2)//3)*4:
                raise HTTPException(413, "每張照片上限 8 MB")
            raw = base64.b64decode(encoded,validate=True)
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(400, "無法讀取參考照片") from exc
        ext = kind(raw)
        if not ext or len(raw)>MAX_FILE:
            raise HTTPException(400, "請選擇 8 MB 以內的 JPG、PNG 或 WebP")
        uploads[role] = {"name": role+"."+("jpg" if ext=="jpeg" else ext), "data": encoded}
    uploads["bare_reference"] = default_bare()
    payload = dict(mode="two_stage_reference",uploads=uploads)
    remote = json_response(request_model("/api/run","POST",json.dumps(payload).encode(),
                                         {"Content-Type":"application/json"},timeout=240,limit=24*1024*1024))
    run_id = remote.get("run_id")
    if not isinstance(run_id,str) or not ID.fullmatch(run_id):
        run_id = None
    images = {}
    token = remote.get("delete_token")
    if not run_id or not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        token = None
    result = dict(run_id=run_id, delete_token=token, images=images)
    missing = []
    for name, label in (("makeup", "輸入圖"), ("removed", "卸妝圖"), ("transferred", "試妝圖")):
        try:
            paths = remote.get("images")
            if not isinstance(paths,dict) or not paths.get(name):
                raise HTTPException(502, "模型缺少輸出圖片")
            path = paths[name]
            if isinstance(path,str) and path.startswith("data:image/"):
                try:
                    raw = base64.b64decode(path.split(",",1)[1],validate=True)
                except (ValueError,IndexError) as exc:
                    raise HTTPException(502,"模型圖片無法解碼") from exc
            else:
                raw = request_model(path,timeout=20,limit=16*1024*1024)
            ext = kind(raw)
            if not ext:
                raise HTTPException(502,"模型回傳的圖片格式無效")
            images[name] = f"data:image/{ext};base64," + base64.b64encode(raw).decode()
        except HTTPException:
            # Keep the deletion capability even for an incomplete experiment.
            missing.append(label)
    if missing:
        result["warning"] = "、".join(missing) + "未取得"
    return result


@router.delete("/run/{run_id}")
def delete(run_id: str, x_delete_token: str = Header("")):
    if not ID.fullmatch(run_id) or not x_delete_token:
        raise HTTPException(400,"缺少實驗編號或刪除憑證")
    reply = request_model("/api/run/"+run_id,"DELETE",headers={"X-Delete-Token":x_delete_token},timeout=20)
    if reply.strip():
        status = json_response(reply)
        if (status.get("error") or status.get("deleted") is False or status.get("ok") is False
                or not (status.get("ok") is True or status.get("deleted") is True or status.get("status") == "ok")):
            raise HTTPException(502, "Ubuntu 尚未確認刪除")
    return {"deleted":True}
