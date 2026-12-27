"""Cookie-bound sessions, synchronizer CSRF tokens, Redis throttles and optional TOTP."""

import base64
import hashlib
import hmac
import os
import secrets
import time
import uuid
from io import BytesIO
from urllib.parse import urlsplit

import jwt
import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .db import cache, db

ORIGIN = os.getenv("ORIGIN", "http://localhost:8080")
SECURE = ORIGIN.startswith("https://")
if not SECURE and urlsplit(ORIGIN).hostname not in ("localhost", "127.0.0.1"):
    raise RuntimeError("Use HTTPS outside loopback")


def secret(name):
    key = os.environ[name]
    if len(key) < 64 or len(set(key)) < 10:
        raise RuntimeError("Generate " + name + " first")
    return key.encode()


KEY = secret("JWT_SECRET")
box = Fernet(base64.urlsafe_b64encode(bytes.fromhex(secret("MFA_KEY").decode())))
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy = hasher.hash(secrets.token_urlsafe())
router = APIRouter(prefix="/api")
TTL = 3600


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle: str = Field(pattern=r"^[a-zA-Z0-9_]{3,32}$")
    password: str = Field(min_length=12, max_length=128)
    code: str = Field(default="", pattern=r"^([0-9]{6})?$")


class Challenge(BaseModel):
    password: str = Field(min_length=12, max_length=128)
    code: str = Field(default="", pattern=r"^([0-9]{6})?$")


def limit(key, n, period=60, *, cost=1):
    value = cache.eval(
        """local n=redis.call('INCRBY',KEYS[1],ARGV[2])
    if n==tonumber(ARGV[2]) then redis.call('EXPIRE',KEYS[1],ARGV[1]) end
    return n""",
        1,
        "rate:" + key,
        period,
        cost,
    )
    if value > n:
        raise HTTPException(
            429, "Slow down and retry later", headers={"Retry-After": str(period)}
        )


def verify(password, digest):
    try:
        return hasher.verify(digest, password)
    except VerificationError:
        return False


def match(secret_key, code, last):
    step = int(time.time() // 30)
    otp = pyotp.TOTP(secret_key)
    for i in (step, step - 1, step + 1):
        if i > last and hmac.compare_digest(otp.at(i * 30), code):
            return i
    raise HTTPException(401, "Enter a fresh authenticator code")


def signed_in(req: Request):
    try:
        info = jwt.decode(
            req.cookies.get("session", ""),
            KEY,
            algorithms=["HS256"],
            issuer="quill",
            audience="web",
            options={"require": ["exp", "iat", "jti", "sub", "epoch"]},
        )
        uid = uuid.UUID(info["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(401, "Sign in again") from None
    token = cache.get("session:" + info["jti"])
    if not token:
        raise HTTPException(401, "Session expired")
    if req.method != "GET" and not hmac.compare_digest(
        token.encode(), req.headers.get("x-csrf", "").encode()
    ):
        raise HTTPException(403, "Missing or invalid CSRF token")
    with db(uid, True) as c:
        user = c.execute(
            "SELECT handle,epoch,totp IS NOT NULL AS mfa FROM accounts WHERE owner_id=%s",
            (uid,),
        ).fetchone()
    if not user or user["epoch"] != info["epoch"]:
        raise HTTPException(401, "Sign in again")
    req.state.jti = info["jti"]
    req.state.profile = {
        "handle": user["handle"],
        "mfa": user["mfa"],
        "csrf": token,
        "id": str(uid),
    }
    return uid


def issue(res, uid, name, epoch, mfa):
    jti = secrets.token_hex(24)
    csrf = secrets.token_urlsafe()
    now = int(time.time())
    token = jwt.encode(
        dict(
            sub=str(uid),
            jti=jti,
            iat=now,
            exp=now + TTL,
            iss="quill",
            aud="web",
            epoch=epoch,
        ),
        KEY,
        algorithm="HS256",
    )
    cache.setex("session:" + jti, TTL, csrf)
    res.set_cookie(
        "session",
        token,
        max_age=TTL,
        httponly=True,
        samesite="strict",
        secure=SECURE,
        path="/",
    )
    return dict(handle=name, mfa=mfa, csrf=csrf, id=str(uid))


@router.post("/register", status_code=201)
def register(data: Login, res: Response):
    name = data.handle.lower()
    uid = uuid.uuid5(uuid.NAMESPACE_URL, "quill:user:" + name)
    with db(uid) as c:
        row = c.execute(
            "INSERT INTO accounts(owner_id,handle,digest,epoch) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING epoch",
            (uid, name, hasher.hash(data.password), secrets.randbits(62)),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Username unavailable")
    return issue(res, uid, name, row["epoch"], False)


@router.post("/login")
def login(data: Login, res: Response):
    name = data.handle.lower()
    limit("login:" + hashlib.sha256(name.encode()).hexdigest(), 8)
    uid = uuid.uuid5(uuid.NAMESPACE_URL, "quill:user:" + name)
    with db(uid) as c:
        row = c.execute("SELECT * FROM accounts WHERE owner_id=%s FOR UPDATE", (uid,)).fetchone()
        if not verify(data.password, row["digest"] if row else dummy) or not row:
            raise HTTPException(401, "Invalid credentials")
        if row["totp"]:
            step = match(box.decrypt(row["totp"]).decode(), data.code, row["last_step"])
            c.execute("UPDATE accounts SET last_step=%s WHERE owner_id=%s", (step, uid))
    return issue(res, uid, name, row["epoch"], bool(row["totp"]))


@router.get("/me")
def me(req: Request, uid=Depends(signed_in)):
    return req.state.profile


@router.post("/logout")
def logout(req: Request, res: Response, uid=Depends(signed_in)):
    cache.delete("session:" + req.state.jti)
    res.delete_cookie("session", path="/")
    return {"ok": True}


@router.post("/mfa/{action}")
def mfa(action: str, data: Challenge, req: Request, res: Response, uid=Depends(signed_in)):
    limit("totp:" + str(uid), 6)
    key = "enroll:" + req.state.jti
    with db(uid) as c:
        row = c.execute("SELECT * FROM accounts WHERE owner_id=%s FOR UPDATE", (uid,)).fetchone()
        if not verify(data.password, row["digest"]):
            raise HTTPException(401, "Invalid password")
        if row["totp"]:
            raise HTTPException(409, "MFA already enabled")
        if action == "start":
            seed = pyotp.random_base32()
            cache.setex(key, 300, box.encrypt(seed.encode()).decode())
            uri = pyotp.TOTP(seed).provisioning_uri(name=row["handle"], issuer_name="Quill")
            buf = BytesIO()
            segno.make(uri, micro=False).save(buf, kind="png", scale=5)
            return {
                "seed": seed,
                "qr": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            }
        pending = cache.get(key)
        if action != "confirm" or not pending:
            raise HTTPException(400, "Restart enrollment")
        step = match(box.decrypt(pending.encode()).decode(), data.code, -1)
        c.execute(
            "UPDATE accounts SET totp=%s,last_step=%s,epoch=epoch+1 WHERE owner_id=%s",
            (pending.encode(), step, uid),
        )
    cache.delete(key, "session:" + req.state.jti)
    return issue(res, uid, row["handle"], row["epoch"] + 1, True)
