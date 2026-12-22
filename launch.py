"""Windows entry point. Reuse installed packages and a current production build."""
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
web = ROOT / "frontend"
venv = Path(sys.prefix)
requirements = ROOT / "backend/requirements.txt"


def outdated(target, sources):
    return not target.exists() or any(src.stat().st_mtime > target.stat().st_mtime for src in sources if src.is_file())


def install():
    stamp = venv / ".preshare-ready"
    if outdated(stamp, [requirements]):
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements)], check=True)
        stamp.touch()
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    sources = [web / name for name in ("package.json", "package-lock.json", "vite.config.ts",
                                      "index.html", "postcss.config.cjs", "tsconfig.json")]
    if outdated(web/"node_modules/.package-lock.json", sources[:2]):
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=web, check=True)
    if outdated(web/"dist/index.html", [*sources, *(web/"src").rglob("*")]):
        subprocess.run([npm, "run", "build"], cwd=web, check=True)


def open_tab():
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=.5) as res:
                if b"YuNet" in res.read():
                    webbrowser.open("http://127.0.0.1:8000/")
                    return
        except OSError:
            pass
        time.sleep(.25)


if __name__ == "__main__":
    if sys.prefix == sys.base_prefix:
        sys.exit("Use start.bat or run launch.py in .venv")
    install()
    import uvicorn
    if not os.getenv("PRESHARE_NO_BROWSER"):
        threading.Thread(target=open_tab,daemon=True).start()
    uvicorn.run("app.main:app", app_dir="backend",host="127.0.0.1",port=8000,ws_max_size=650000)
