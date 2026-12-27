"""Workspace-scoped BM25 and cosine search with reciprocal rank fusion."""

import math
import re
from collections import Counter

from langchain_core.tools import tool

from .db import db
from .neural import embed, rank

STOP = set(
    "a an the are is do does be to of in at and or i on from it what who how when can please my we about that for with this should our must many often there tell me".split()
)


def words(s):
    return [w for w in re.findall(r"\w+(?:-\w+)*", s.casefold()) if w not in STOP]


def bm25(question, corpus, k1=1.5, b=0.75):
    if not corpus:
        return []
    docs = [Counter(words(p)) for p in corpus]
    freq = Counter(t for doc in docs for t in doc)
    n = len(docs)
    avg = sum(d.total() for d in docs) / n or 1
    terms = set(words(question))
    return [
        sum(
            math.log(1 + (n - freq[t] + 0.5) / (freq[t] + 0.5))
            * doc[t]
            * (k1 + 1)
            / (doc[t] + k1 * (1 - b + b * doc.total() / avg))
            for t in terms
            if doc[t]
        )
        for doc in docs
    ]


def fuse(*lists):
    scores = Counter()
    for items in lists:
        for i, key in enumerate(items, 1):
            scores[key] += 1 / (60 + i)
    return [key for key, _ in scores.most_common()]


def catalog(owner):
    with db(owner, True) as c:
        return c.execute("SELECT name,status FROM documents ORDER BY created,name").fetchall()


def search(owner, query):
    vector = str(embed([query])[0])
    with db(owner, True) as c:
        # One consistent snapshot. RLS scopes the entire corpus before computing IDF.
        rows = c.execute(
            """SELECT doc::text,part,name,passage,location,1-(embedding <=> %s::vector) AS similarity
        FROM chunks JOIN documents ON doc=id AND chunks.owner_id=documents.owner_id
        WHERE status='ready' ORDER BY similarity DESC,name,part,doc""",
            (vector,),
        ).fetchall()
    scores = bm25(query, [r["name"] + " " + r["passage"] for r in rows])
    lexical = sorted(
        [i for i, s in enumerate(scores) if s > 0], key=scores.__getitem__, reverse=True
    )[:16]
    dense = list(range(min(16, len(rows))))
    fused = fuse(lexical, dense)[:10]
    logits = rank(query, [rows[i]["name"] + " " + rows[i]["passage"] for i in fused])
    hits = []
    for i, logit in zip(fused, logits, strict=True):
        r = rows[i]
        hits.append(
            dict(
                document_id=r["doc"],
                file=r["name"],
                part=r["part"],
                quote=r["passage"],
                location=r["location"],
                cosine=round(r["similarity"], 4),
                bm25=round(scores[i], 4),
                rerank=round(logit, 4),
                fused_rank=fused.index(i) + 1,
            )
        )
    return sorted(hits, key=lambda h: h["rerank"], reverse=True)


def tools_for(owner):
    @tool
    def search_sources(query: str) -> list:
        """Find evidence inside the current workspace."""
        return search(owner, query)

    @tool
    def list_sources() -> list:
        """List the current workspace's indexed files and job status."""
        return catalog(owner)

    return {"search_sources": search_sources, "list_sources": list_sources}
