import hashlib
import re

from fastapi import HTTPException

from .db import db

SAMPLES = {
    "Incident handbook.md": """For a SEV-1 incident, the primary on-call engineer must acknowledge the page within 5 minutes. The incident commander posts a status update every 15 minutes until recovery.

After recovery, the incident commander publishes a blameless postmortem within 48 hours. The report includes a timeline, customer impact, and owners for follow-up actions.""",
    "Backup policy.md": """Production database backups run every 6 hours. Encrypted backups are retained for 30 days. The platform team performs a restore drill every quarter.

The recovery time objective (RTO) is 2 hours and the recovery point objective (RPO) is 6 hours for production databases.""",
    "Release checklist.md": """Canary deployments initially send 5 percent of traffic to the new version. If the error rate exceeds 2 percent for 3 consecutive minutes, roll back the release.

Production changes require approval from two reviewers. The release manager records the change ticket and deployment time.""",
    "Access controls.md": """Contractor accounts expire after 90 days. Extensions require written approval from the sponsoring manager.

Rotate service account keys every 60 days. Revoke a compromised credential immediately and notify the security team.""",
}


def split(text):
    out = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = " ".join(paragraph.split())
        while paragraph:
            end = len(paragraph)
            if end > 650:
                end = max(paragraph.rfind(" ", 400, 650), 400)
            out.append(paragraph[:end])
            if end == len(paragraph):
                break
            paragraph = paragraph[end - 75 :].strip()
    return out


def validate(name, raw):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,75}\.(?:md|txt)", name, re.I):
        raise HTTPException(422, "Use a simple .txt or .md filename")
    if len(raw) > 65536:
        raise HTTPException(413, "Maximum file size is 64 KiB")
    try:
        text = raw.decode("utf-8-sig").strip()
    except UnicodeError:
        raise HTTPException(422, "Expected UTF-8 text") from None
    if (
        not text
        or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", text)
        or len(split(text)) > 160
    ):
        raise HTTPException(422, "Invalid text or too many passages")
    return text


def enqueue(owner, name, raw):
    text = validate(name, raw)
    return store_document(owner, name, text)


def store_document(owner, name, text):
    fingerprint = hashlib.sha256(text.encode()).hexdigest()
    with db(owner) as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (str(owner),))
        old = c.execute(
            "SELECT id,status FROM documents WHERE fingerprint=%s", (fingerprint,)
        ).fetchone()
        if old:
            return {**old, "duplicate": True}
        if c.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] >= 32:
            raise HTTPException(409, "Workspace limit is 32 documents")
        return c.execute(
            "INSERT INTO documents(owner_id,name,body,fingerprint) VALUES(%s,%s,%s,%s) RETURNING id,status",
            (owner, name, text, fingerprint),
        ).fetchone()
