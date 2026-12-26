"""Local visual sandbox only. Not imported by the app and not shipped in the image."""

import os
import sys
from pathlib import Path

if __name__ != "__main__":
    raise RuntimeError("Run tests/studio.py as a local script only")

# Ignore app and payment environment variables before importing settings.
for name in list(os.environ):
    if name not in {"PATH", "HOME", "TEMP", "TMPDIR", "TMP", "SystemRoot", "LANG"}:
        del os.environ[name]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json
import threading

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fixture import Sandbox, old
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import WEB

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
host = f"http://127.0.0.1:{port}"
f = Sandbox()
f.setUp()
lock = threading.Lock()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local(req: Request, call_next):
    if (
        req.headers.getlist("host") != [f"127.0.0.1:{port}"]
        or req.headers.get("origin", host) != host
        or req.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"error": "local only"}, status_code=403)
    if req.url.path in (
        "/assets/tonconnect-ui.min.js",
        "/assets/index.html",
    ) or req.url.path.startswith(("/v1/ton/items/", "/v1/ton/collections")):
        return JSONResponse({"detail": "Sandbox"}, status_code=403)
    # Present the already-validated local request to the in-process fixture
    # with its configured mock host. No outbound HTTP.
    if req.url.path.startswith(("/v1/", "/assets/")):
        req.scope["scheme"] = "https"
        req.scope["headers"] = [
            (k, v) for k, v in req.scope["headers"] if k not in (b"host", b"origin")
        ]
        req.scope["headers"].extend(
            [(b"host", b"example.org"), (b"origin", b"https://example.org")]
        )
    res = await call_next(req)
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
    )
    res.headers["Cache-Control"] = "no-store"
    return res


@app.get("/")
def page(admin: bool = False, legacy: bool = False):
    uid = old.ADMIN if admin else old.USER
    proof = f.init_data(uid)
    stub = """<script>
    document.addEventListener('click',e=>{if(e.target.closest('a'))e.preventDefault()},true);
    window.Telegram={WebApp:{ready(){},expand(){},initData:PROOF,
    isVersionAtLeast(){return MODERN},openInvoice(_url,done){done('cancelled')}}}
    </script>""".replace("PROOF", json.dumps(proof)).replace(
        "MODERN", json.dumps(not legacy)
    )
    html = (WEB / "index.html").read_text(encoding="utf-8")
    header = """<div style="display:flex;flex-wrap:wrap;gap:10px;justify-content:center;padding:9px;background:#162654;color:white;font-size:13px">
    <b>TEST · ROLE</b> Tashqi ulanishlar yopiq
    <button style="color:white" onclick="location.href='/sandbox'">Bot simulyatori ↗</button></div>"""
    return HTMLResponse(
        html.replace(
            '<script defer src="https://telegram.org/js/telegram-web-app.js?62"></script>',
            stub,
        ).replace(
            "<body>", "<body>" + header.replace("ROLE", "Admin" if admin else "Mijoz")
        )
    )


@app.get("/sandbox")
def simulator():
    return HTMLResponse(
        Path(__file__).with_name("studio.html").read_text(encoding="utf-8")
    )


@app.post("/sandbox/bot")
def bot(data: dict):
    with lock:
        f.responses = [400, 400] if data.get("legacy") else []
        msg = f.msg(
            str(data.get("action", "/start"))[:400],
            old.ADMIN if data.get("admin") else old.USER,
        )
        return {"message": msg, "method": f.sent[-1][0] if f.sent else ""}


@app.post("/sandbox/settle")
def simulate(pause: bool = False):
    with lock:
        orders = f.db.orders(old.USER)
        if not orders or orders[0]["status"] != "reserved" or orders[0]["days"] != 2:
            raise HTTPException(409, "Avval mijoz sifatida 2 kunlik band yarating.")
        oid = orders[0]["id"]
        if not f.settle(oid):
            raise HTTPException(409, "Sinov to‘lovi rad etildi.")
        if pause:
            return {"detail": "Mock to‘lov qabul qilindi."}
        return activate_order(oid)


def activate_order(oid):
    f.activate(oid)
    return {"detail": "Mock ijara faol. /orders orqali ulashni sinang."}


@app.post("/sandbox/activate")
def activate():
    with lock:
        rows = f.db.orders(old.USER)
        if (
            not rows
            or rows[0]["status"] not in ("paid", "signing")
            or rows[0]["days"] != 2
        ):
            raise HTTPException(409, "Mock to‘lov topilmadi.")
        return activate_order(rows[0]["id"])


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
app.mount("/", f.web.app)
try:
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False)
finally:
    f.doCleanups()
