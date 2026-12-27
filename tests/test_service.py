import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import psycopg
import pyotp
import pytest

from app.db import db
from tools.live import demo

URL = os.getenv("QUILL_URL", "http://127.0.0.1:8080")
ORIGIN = os.getenv("ORIGIN", "http://localhost:8080")


def client():
    return httpx.Client(
        base_url=URL,
        headers={"Origin": ORIGIN, "X-Quill": "1"},
        trust_env=False,
        timeout=100,
    )


@pytest.fixture(scope="module")
def workspace():
    with demo() as c:
        yield c


@pytest.fixture(scope="module")
def other():
    with client() as c:
        password = secrets.token_urlsafe()
        profile = (
            c.post(
                "/api/register",
                json={"handle": "u" + secrets.token_hex(6), "password": password},
            )
            .raise_for_status()
            .json()
        )
        c.headers["X-CSRF"] = profile["csrf"]
        yield c
        c.post("/api/account/delete", json={"password": password}).raise_for_status()


def test_access_and_headers(workspace):
    with client() as anonymous:
        assert anonymous.get("/api/docs").status_code == 401
        assert anonymous.get("/static/app.js.map").status_code == 404
        assert "frame-ancestors" in anonymous.get("/").headers["content-security-policy"]
        anonymous.cookies.set("session", "invalid")
        assert anonymous.get("/api/me").status_code == 401
    assert workspace.post("/api/sample", headers={"X-CSRF": "bad"}, json={}).status_code == 403
    cross = workspace.post("/api/sample", headers={"Origin": "https://wrong.invalid"}, json={})
    assert cross.status_code == 403 and "access-control-allow-origin" not in cross.headers


def test_rls(workspace, other):
    uid = workspace.get("/api/me").json()["id"]
    stranger = other.get("/api/me").json()["id"]
    with db() as c:
        assert c.execute("SELECT * FROM documents").fetchall() == []
    with db(uid) as c:
        assert len(c.execute("SELECT * FROM documents").fetchall()) == 4
        assert (
            c.execute("SELECT digest FROM accounts").fetchone()["digest"].startswith("$argon2id$")
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO documents(owner_id,name,body,fingerprint) VALUES(%s,'a','b','c')",
                (stranger,),
            )
    with db(uid) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM claim_job()")


def test_isolation(workspace, other):
    doc = workspace.get("/api/docs").json()[0]["id"]
    assert other.delete("/api/docs/" + doc).status_code == 404
    assert other.get("/api/docs").json() == []
    reply = (
        workspace.post("/api/ask", json={"question": "List my sources"}).raise_for_status().json()
    )
    assert reply["status"] == "catalog" and "Backup policy.md" in reply["answer"]
    thread = reply["thread"]
    assert other.get("/api/threads/" + thread).status_code == 404
    assert other.delete("/api/threads/" + thread).status_code == 404
    assert other.post("/api/ask", json={"question": "hello", "thread": thread}).status_code == 404
    assert (
        other.post("/api/ask", json={"question": "hi", "owner": str(uuid.uuid4())}).status_code
        == 422
    )
    assert workspace.delete("/api/threads/" + thread).status_code == 200


def test_file_validation(other):
    url = "/api/upload?name=paper.md"
    assert other.post(url, content=b"hello").status_code == 415
    for body, status in [
        (b"\xff", 422),
        (b"", 422),
        (b"x" * 65537, 413),
        (b"x" * 101000, 413),
    ]:
        assert (
            other.post(url, content=body, headers={"Content-Type": "text/plain"}).status_code
            == status
        )


def test_concurrent_duplicate(other):
    def send(_):
        return (
            other.post(
                "/api/upload?name=notes.txt",
                headers={"Content-Type": "text/plain"},
                content=b"Sam's file with <em>plain text</em>",
            )
            .raise_for_status()
            .json()
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(send, range(4)))
    assert len({row["id"] for row in rows}) == 1
    assert sum(r.get("duplicate", False) for r in rows) == 3
    assert other.delete("/api/docs/" + rows[0]["id"]).status_code == 200


def test_webhook(other):
    uid = other.get("/api/me").json()["id"]
    data = json.dumps(
        {
            "owner": uid,
            "name": "signed.txt",
            "text": "signed event " + secrets.token_hex(),
        }
    ).encode()

    def send(offset=0, tamper=False):
        stamp = str(int(time.time()) + offset)
        sig = hmac.new(
            os.environ["WEBHOOK_SECRET"].encode(),
            stamp.encode() + b"." + data,
            hashlib.sha256,
        ).hexdigest()
        return other.post(
            "/hooks/ingest",
            headers={
                "Content-Type": "application/json",
                "X-Timestamp": stamp,
                "X-Signature": sig,
            },
            content=data + (b" " if tamper else b""),
        )

    assert send(-600).status_code == 401
    assert send(tamper=True).status_code == 401
    first = send().raise_for_status()
    assert (
        other.post("/hooks/ingest", headers=first.request.headers, content=data).status_code
        == 409
    )
    other.delete("/api/docs/" + first.json()["id"]).raise_for_status()


def test_grounding_and_memory(workspace):
    reply = (
        workspace.post("/api/ask", json={"question": "How long are backups retained?"})
        .raise_for_status()
        .json()
    )
    assert "30 days" in reply["answer"]
    follow = (
        workspace.post(
            "/api/ask",
            json={"question": "How often are they taken?", "thread": reply["thread"]},
        )
        .raise_for_status()
        .json()
    )
    assert follow["memory_used"] and "6 hours" in follow["answer"]
    refusal = (
        workspace.post("/api/ask", json={"question": "Who won the FIFA World Cup?"})
        .raise_for_status()
        .json()
    )
    assert refusal["status"] == "insufficient_evidence" and not refusal["citations"]


def test_rollback_regression(workspace):
    reply = (
        workspace.post("/api/ask", json={"question": "What is the rollback threshold?"})
        .raise_for_status()
        .json()
    )
    assert "2 percent" in reply["answer"] and "3 consecutive minutes" in reply["answer"]


def test_questions_are_data(workspace):
    literal = "What's a backup? <b>text</b>"
    reply = workspace.post("/api/ask", json={"question": literal}).raise_for_status().json()
    assert workspace.get("/api/threads/" + reply["thread"]).json()[0]["question"] == literal
    js = Path("app/static/app.js").read_text()
    assert "innerHTML" not in js and "localStorage" not in js
    assert len(workspace.get("/api/docs").json()) == 4


def test_totp_and_revocation():
    creds = {"handle": "m" + secrets.token_hex(6), "password": secrets.token_urlsafe()}
    password = {"password": creds["password"]}
    with client() as c, client() as old:
        response = c.post("/api/register", json=creds).raise_for_status()
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        c.headers["X-CSRF"] = response.json()["csrf"]
        old.post("/api/login", json=creds).raise_for_status()
        data = c.post("/api/mfa/start", json=password).raise_for_status().json()
        assert data["qr"].startswith("data:image/png;base64,")
        otp = pyotp.TOTP(data["seed"])
        # Keep the prior-window test away from a TOTP clock transition.
        remaining = 30 - time.time() % 30
        if remaining < 3:
            time.sleep(remaining + 0.1)
        code = otp.at(time.time() - 30)
        confirm = (
            c.post("/api/mfa/confirm", json={**password, "code": code}).raise_for_status().json()
        )
        assert confirm["mfa"] and old.get("/api/me").status_code == 401
        c.headers["X-CSRF"] = confirm["csrf"]
        token = c.cookies.get("session")
        c.post("/api/logout", json={}).raise_for_status()
        assert c.get("/api/me", headers={"Cookie": "session=" + token}).status_code == 401
        assert c.post("/api/login", json=creds).status_code == 401
        assert c.post("/api/login", json={**creds, "code": code}).status_code == 401
        fresh = c.post("/api/login", json={**creds, "code": otp.now()}).raise_for_status().json()
        c.headers["X-CSRF"] = fresh["csrf"]
        c.post(
            "/api/account/delete", json={**password, "code": otp.at(time.time() + 30)}
        ).raise_for_status()


def test_deleted_account_does_not_revive_sessions():
    creds = {"handle": "z" + secrets.token_hex(6), "password": secrets.token_urlsafe()}
    with client() as c, client() as stale:

        def create():
            c.headers["X-CSRF"] = (
                c.post("/api/register", json=creds).raise_for_status().json()["csrf"]
            )

        def erase():
            c.post("/api/account/delete", json={"password": creds["password"]}).raise_for_status()

        create()
        stale.post("/api/login", json=creds).raise_for_status()
        erase()
        create()
        assert stale.get("/api/me").status_code == 401
        erase()


def test_delete_removes_cited_turns(other):
    result = (
        other.post(
            "/api/upload?name=Project.txt",
            headers={"Content-Type": "text/plain"},
            content=b"The Zephyr project deadline is July 12.",
        )
        .raise_for_status()
        .json()
    )
    for _ in range(60):
        if any(
            d["id"] == result["id"] and d["status"] == "ready"
            for d in other.get("/api/docs").json()
        ):
            break
        time.sleep(0.25)
    answer = (
        other.post("/api/ask", json={"question": "What is the Zephyr project deadline?"})
        .raise_for_status()
        .json()
    )
    assert answer["citations"][0]["document_id"] == result["id"]
    assert other.delete("/api/docs/" + result["id"]).status_code == 200
    assert other.get("/api/threads/" + answer["thread"]).status_code == 404


def test_database_read_only(workspace):
    uid = workspace.get("/api/me").json()["id"]
    with db(uid, True) as c, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        c.execute("DELETE FROM turns WHERE FALSE")
