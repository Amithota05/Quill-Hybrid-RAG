import hmac
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import cache, db
from .engine import Answer, Question, run, tracer
from .neural import embed, rank
from .questions import decompose
from .security import (
    ORIGIN,
    SECURE,
    Challenge,
    box,
    limit,
    match,
    router,
    secret,
    signed_in,
    verify,
)
from .sources import SAMPLES, enqueue
from .uploads import FORMATS, MAX_BINARY, upload_document

STATIC = Path(__file__).parent / "static"
WEBHOOK = secret("WEBHOOK_SECRET")


@asynccontextmanager
async def lifespan(app):
    embed(["warmup"])
    rank("ready", ["ready"])
    yield
    try:
        if tracer():
            tracer().flush()
    except Exception:
        logging.warning("Trace flush failed")


app = FastAPI(title="Quill", lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[urlsplit(ORIGIN).hostname, "127.0.0.1", "localhost", "api"],
)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse(
        {"detail": "Invalid fields. Check username, password length, code or message."},
        422,
    )


@app.middleware("http")
async def guard(req, call_next):
    path = req.url.path
    try:
        if req.method not in ("GET", "HEAD"):
            if path != "/hooks/ingest" and (
                req.headers.get("origin") != ORIGIN or req.headers.get("x-quill") != "1"
            ):
                raise HTTPException(403, "Origin or required header rejected")
            length = req.headers.get("content-length", "0" if req.method == "DELETE" else "")
            if (
                not re.fullmatch(r"[0-9]{1,7}", length)
                or int(length)
                > (
                    MAX_BINARY
                    if path == "/api/upload"
                    and req.headers.get("content-type", "").split(";")[0].lower()
                    in FORMATS.values()
                    else 100000
                )
                or "transfer-encoding" in req.headers
            ):
                raise HTTPException(413, "Request too large or missing length")
            if (
                path not in ("/api/upload", "/api/logout", "/api/sample")
                and req.method == "POST"
                and req.headers.get("content-type", "").split(";")[0] != "application/json"
            ):
                raise HTTPException(415, "JSON required")
            ip = req.client.host if req.client else "unknown"
            auth = path in ("/api/register", "/api/login")
            await run_in_threadpool(
                limit, ("entry:" if auth else "write:") + ip, 20 if auth else 90
            )
        response = await call_next(req)
    except HTTPException as exc:
        response = JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)
    except Exception as exc:
        logging.error("Request failed (%s)", type(exc).__name__)
        response = JSONResponse(
            {"detail": "Service unavailable. Check database and cache health."}, 503
        )
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    if SECURE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    with db() as c:
        row = c.execute(
            "SELECT current_user AS role,rolsuper OR rolbypassrls AS unsafe FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        if row["unsafe"] or row["role"] != "quill_api":
            raise HTTPException(503, "Unsafe role")
        c.execute("SELECT count(*) FROM chunks")
    cache.ping()
    return {"status": "ok"}


@app.post("/api/sample", status_code=202)
def sample(uid=Depends(signed_in)):
    return [enqueue(uid, k, v.encode()) for k, v in SAMPLES.items()]


@app.post("/api/upload", status_code=202)
async def upload(req: Request, name: str, uid=Depends(signed_in)):
    mime = req.headers.get("content-type", "").split(";")[0].lower()
    return await run_in_threadpool(upload_document, uid, name, await req.body(), mime)


class Hook(BaseModel):
    owner: uuid.UUID
    name: str
    text: str


@app.post("/hooks/ingest", status_code=202)
async def hook(req: Request):
    raw = await req.body()
    ts = req.headers.get("x-timestamp", "")
    sig = req.headers.get("x-signature", "")
    if (
        not re.fullmatch("[0-9]{10}", ts)
        or abs(time.time() - int(ts)) > 300
        or not re.fullmatch("[a-f0-9]{64}", sig)
    ):
        raise HTTPException(401, "Invalid signature")
    expected = hmac.digest(WEBHOOK, ts.encode() + b"." + raw, "sha256").hex()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(401, "Invalid signature")
    try:
        data = Hook.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Invalid event") from None
    if not await run_in_threadpool(cache.set, "hook:" + sig, "1", nx=True, ex=610):
        raise HTTPException(409, "Already received")
    return await run_in_threadpool(enqueue, data.owner, data.name, data.text.encode())


@app.get("/api/docs")
def docs(uid=Depends(signed_in)):
    with db(uid, True) as c:
        return c.execute("""SELECT d.id,d.name,d.status,count(part) AS parts FROM documents d
        LEFT JOIN chunks ON d.id=chunks.doc GROUP BY d.id ORDER BY d.created DESC""").fetchall()


@app.delete("/api/docs/{doc}")
def remove(doc: uuid.UUID, uid=Depends(signed_in)):
    with db(uid) as c:
        if not c.execute(
            "DELETE FROM documents WHERE id=%s AND owner_id=%s RETURNING id", (doc, uid)
        ).fetchone():
            raise HTTPException(404, "Source not found")
        # Turns include excerpts. Remove affected histories as well.
        c.execute(
            "DELETE FROM turns WHERE result->'citations' @> %s::jsonb",
            (Jsonb([{"document_id": str(doc)}]),),
        )
    return {"deleted": True}


@app.get("/api/threads")
def threads(uid=Depends(signed_in)):
    with db(uid, True) as c:
        return c.execute("""SELECT thread,(array_agg(question ORDER BY seq))[1] AS title
        FROM turns GROUP BY thread ORDER BY max(seq) DESC LIMIT 30""").fetchall()


@app.get("/api/threads/{thread}")
def history(thread: uuid.UUID, uid=Depends(signed_in)):
    with db(uid, True) as c:
        rows = c.execute(
            "SELECT question,result FROM turns WHERE thread=%s ORDER BY seq DESC LIMIT 40",
            (thread,),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "Chat not found")
        return rows[::-1]


@app.delete("/api/threads/{thread}")
def clear(thread: uuid.UUID, uid=Depends(signed_in)):
    with db(uid) as c:
        if not c.execute("DELETE FROM turns WHERE thread=%s RETURNING seq", (thread,)).fetchone():
            raise HTTPException(404, "Chat not found")
    return {"deleted": True}


def begin(uid, data):
    try:
        cost = len(decompose(data.question))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    limit("ask:" + str(uid), 30, cost=cost)
    if data.thread:
        history(data.thread, uid)
    return data.thread or uuid.uuid4()


def events(uid, thread, question):
    for kind, out in run(uid, thread, question):
        if kind == "result":
            with db(uid) as c:
                for hit in out["citations"]:
                    if not c.execute(
                        "SELECT id FROM documents WHERE id=%s FOR KEY SHARE",
                        (hit["document_id"],),
                    ).fetchone():
                        raise HTTPException(409, "Source changed. Retry.")
                c.execute(
                    "INSERT INTO turns(owner_id,thread,question,result) VALUES(%s,%s,%s,%s)",
                    (uid, thread, question, Jsonb(out)),
                )
            for piece in re.findall(r"\S+\s*", out["answer"]):
                yield "delta", {"text": piece}
        yield kind, out


@app.post("/api/ask", response_model=Answer)
def ask(data: Question, uid=Depends(signed_in)):
    return list(events(uid, begin(uid, data), data.question))[-1][1]


@app.post("/api/stream")
def stream(data: Question, uid=Depends(signed_in)):
    thread = begin(uid, data)

    def send():
        try:
            for kind, payload in events(uid, thread, data.question):
                yield f"event: {kind}\ndata: {json.dumps(payload)}\n\n"
        except Exception as exc:
            logging.warning("Stream interrupted (%s)", type(exc).__name__)
            yield 'event: error\ndata: {"detail":"Stream interrupted. Retry."}\n\n'

    return StreamingResponse(
        send(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.post("/api/account/delete")
def delete_account(data: Challenge, req: Request, res: Response, uid=Depends(signed_in)):
    limit("totp:" + str(uid), 6)
    with db(uid) as c:
        row = c.execute("SELECT * FROM accounts WHERE owner_id=%s FOR UPDATE", (uid,)).fetchone()
        if not verify(data.password, row["digest"]):
            raise HTTPException(401, "Invalid credentials")
        if row["totp"]:
            match(box.decrypt(row["totp"]).decode(), data.code, row["last_step"])
        c.execute("DELETE FROM accounts WHERE owner_id=%s", (uid,))
    cache.delete("session:" + req.state.jti)
    res.delete_cookie("session", path="/")
    return {"deleted": True}
