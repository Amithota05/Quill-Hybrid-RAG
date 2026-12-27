"""Validate an upload and extract bounded text in a separate process."""

import json
import re
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import HTTPException

from .sources import enqueue, split

MAX_BINARY = 5 * 1024**2
FORMATS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
slots = threading.BoundedSemaphore(2)


def extract(ext, raw):
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Document readers busy. Please retry shortly.")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("read_file.py")), ext],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=True,
            env={"LANG": "C.UTF-8"},
        )
        records = json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise HTTPException(
            422, "Unreadable, protected or oversized document. Try a smaller unencrypted export."
        ) from None
    finally:
        slots.release()
    if not records:
        raise HTTPException(422, "No readable text. For scans, run OCR before uploading.")
    chunks = []
    for label, body in records:
        if re.search(
            r"[\x00-\x08\x0b\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", body
        ):
            raise HTTPException(422, "Unsupported control characters in document")
        for passage in split(body):
            chunks.append([label, passage])
            if len(chunks) > 160:
                raise HTTPException(422, "Exceeds 160 passages. Split the file.")
    return json.dumps(chunks, ensure_ascii=False)


def upload_document(owner, name, raw, mime):
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in FORMATS:
        if mime not in ("text/plain", "text/markdown"):
            raise HTTPException(415, "Use TXT, MD, PDF or DOCX")
        return enqueue(owner, name, raw)
    if mime != FORMATS[ext]:
        raise HTTPException(415, "File type does not match extension")
    if not re.fullmatch(r"[\w][\w .()\-]{0,119}\.(pdf|docx)", name, re.I) or ".." in name:
        raise HTTPException(422, "Choose a simple filename without paths")
    if len(raw) > MAX_BINARY:
        raise HTTPException(413, "Maximum document size is 5 MiB")
    from .sources import store_document

    return store_document(owner, name, extract(ext, raw))
