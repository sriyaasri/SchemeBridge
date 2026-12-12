"""SchemeBridge server (FastAPI): serves the PWA and runs the Sahayak agent API.

    pip install -r requirements.txt
    uvicorn server:app --port 8000
"""
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).parent

# Load GEMINI_API_KEY from .env (kept out of git) before the agent reads it.
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8-sig").splitlines():
        if "=" in _line and not _line.strip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

import api  # noqa: E402
app = FastAPI(title="SchemeBridge · Sahayak agent")


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "DELETE"])
async def api_route(rest: str, request: Request):
    body = {}
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}
    status, data = api.handle(request.method, "/api/" + rest, dict(request.query_params), body)
    return JSONResponse(data, status_code=status)


@app.get("/rules/schemes.json")
def rules():
    return FileResponse(ROOT / "rules" / "schemes.json", media_type="application/json")


@app.get("/sw.js")
def service_worker():
    # Served from the root so it can control the whole app.
    return FileResponse(ROOT / "web" / "sw.js", media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/"})


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
