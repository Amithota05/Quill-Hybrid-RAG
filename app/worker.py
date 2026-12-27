"""Durable Postgres queue with expiring leases and transactional publication."""

import json
import logging
import time
from pathlib import Path

from .db import db
from .neural import embed
from .sources import split


def once():
    with db() as c:
        item = c.execute("SELECT * FROM claim_job()").fetchone()
    if not item:
        return False
    owner, doc, attempt = item["tenant"], item["job"], item["attempt"]
    try:
        with db(owner, True) as c:
            row = c.execute("SELECT name,body FROM documents WHERE id=%s", (doc,)).fetchone()
        if not row:
            return True
        if row["name"].lower().endswith((".pdf", ".docx")):
            located = json.loads(row["body"])
        else:
            located = [(None, p) for p in split(row["body"])]
        passages = [p for _, p in located]
        if attempt > 3 or not passages:
            raise ValueError("Indexing failed")
        vectors = embed([row["name"] + " " + p for p in passages])
        with db(owner) as c:
            current = c.execute(
                "SELECT attempts FROM documents WHERE id=%s FOR UPDATE", (doc,)
            ).fetchone()
            if current and current["attempts"] == attempt:
                c.cursor().executemany(
                    "INSERT INTO chunks(owner_id,doc,part,passage,embedding,location) VALUES(%s,%s,%s,%s,%s::vector,%s)",
                    [
                        (owner, doc, i, p, str(v), located[i - 1][0])
                        for i, (p, v) in enumerate(zip(passages, vectors, strict=True), 1)
                    ],
                )
                c.execute(
                    "UPDATE documents SET status='ready',lease_until=NULL WHERE id=%s",
                    (doc,),
                )
    except Exception as exc:
        logging.warning("Indexing failed (%s)", type(exc).__name__)
        with db(owner) as c:
            c.execute(
                "UPDATE documents SET status=%s WHERE id=%s AND attempts=%s",
                ("failed" if attempt >= 3 else "queued", doc, attempt),
            )
    return True


def main():
    embed(["warmup"])
    while True:
        try:
            worked = once()
            Path("/tmp/quill-worker").touch()
            if not worked:
                time.sleep(1)
        except Exception as exc:
            logging.warning("Worker unavailable (%s)", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
