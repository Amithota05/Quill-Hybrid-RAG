"""Deterministic decomposition keeps order, repetitions and compound noun phrases."""

import re

START = r"(?:who|what|where|when|why|how|which|can|does|do|is|are|list|show|explain|compare|describe)\b"
MARKER = r"(?:\d{1,2}[.)]|[-*•])\s+"
BOUNDARY = re.compile(
    r"(?<=\?)\s+|\n+|;\s*|\s+(?=\d{1,2}[.)]\s+[A-Za-z])"
    rf"|\s+(?:and(?: also)?|also|then)\s+(?={START})",
    re.I,
)


def decompose(text):
    sections = []
    for raw in BOUNDARY.split(text.strip()):
        q = re.sub(r"^" + MARKER, "", raw.strip())
        q = re.sub(rf"^(?:and|also|then)\s+(?={START})", "", q, flags=re.I).strip().rstrip(",")
        if q and q.strip(" ?!.,"):
            sections.append(q)
    if not 1 <= len(sections) <= 8:
        raise ValueError("Send between 1 and 8 questions at a time.")
    if any(len(q) > 480 for q in sections):
        raise ValueError("Keep each question to 480 characters or fewer.")
    return sections
