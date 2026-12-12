"""No-install fallback server (Python standard library only). Same routes as server.py.

    python dev_server.py        ->  http://localhost:8000
"""
import json
import mimetypes
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent


def fail(msg):
    """Show the problem and keep the window open (double-clicking closes it otherwise)."""
    print("\n*** SchemeBridge could not start ***\n" + msg)
    try:
        input("\nPress Enter to close...")
    except EOFError:
        pass
    sys.exit(1)


def load_env():
    env = ROOT / ".env"
    if env.exists():
        try:
            # utf-8-sig: Notepad may add an invisible BOM at the start of the file.
            text = env.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return  # reported by why_ai_off()
        for line in text.splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if v and not os.environ.get(k):  # an empty system variable must not hide the .env value
                    os.environ[k] = v


def why_ai_off():
    """Plain-language reason the Gemini key was not found."""
    env = ROOT / ".env"
    near = sorted(f.name for f in ROOT.iterdir() if f.name.lower().startswith(".env") or f.name.lower() == "env"
                  or f.name.lower().startswith("env."))
    if not env.exists():
        hint = f"\n  Files I found: {', '.join(near)}" if near else ""
        extra = ("\n  Your file is named '.env.txt'. Rename it to exactly '.env'." if ".env.txt" in near else
                 "\n  Notepad: File > Save As, 'Save as type: All files', file name: .env")
        return f"No .env file in {ROOT}{hint}{extra}"
    try:
        text = env.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return ".env is saved in the wrong encoding. In Notepad: File > Save As > Encoding: UTF-8."
    keys = [l.split("=", 1)[0].strip() for l in text.splitlines() if "=" in l and not l.strip().startswith("#")]
    if "GEMINI_API_KEY" not in keys:
        return f".env has no line starting with GEMINI_API_KEY= (found: {', '.join(keys) or 'nothing'})"
    return ".env has GEMINI_API_KEY= but nothing after the '='. Paste your key right after it, on the same line."


if sys.version_info < (3, 8):
    fail(f"Python 3.8 or newer is needed. You have {sys.version.split()[0]}. Install it from python.org.")
if not (ROOT / "rules" / "schemes.json").is_file() or not (ROOT / "web" / "index.html").is_file():
    fail(f"Files are missing next to dev_server.py in:\n  {ROOT}\n"
         "Extract the WHOLE zip first (right-click > Extract All), then run dev_server.py from the\n"
         "'schemebridge' folder that contains the 'rules' and 'web' folders.")
load_env()
try:
    import api  # noqa: E402  (import after .env is loaded so agent sees the key)
except Exception:
    fail(traceback.format_exc())

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, data, ctype="application/json", extra=None):
        payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def _route(self, method):
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            body = {}
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except json.JSONDecodeError:
                    body = {}
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            status, data = api.handle(method, u.path, q, body)
            return self._send(status, data)
        if u.path == "/rules/schemes.json":
            f = ROOT / "rules" / "schemes.json"
        else:
            rel = u.path.lstrip("/") or "index.html"
            f = (ROOT / "web" / rel).resolve()
            if not str(f).startswith(str((ROOT / "web").resolve())) or not f.is_file():
                return self._send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, {"Cache-Control": "no-cache"})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    except OSError as e:
        fail(f"Port {port} is busy ({e}).\nAnother copy is probably already running: close it, or open\n"
             f"http://localhost:{port} in your browser. To use another port on Windows: set PORT=8080")
    print(f"SchemeBridge running at http://localhost:{port}")
    if api.agent.GEMINI_KEY:
        print(f"AI: on  (model {api.agent.GEMINI_MODEL}, key ...{api.agent.GEMINI_KEY[-4:]})")
    else:
        print("AI: off. Reason: " + why_ai_off())
    print("Keep this window open while you use the app. Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
