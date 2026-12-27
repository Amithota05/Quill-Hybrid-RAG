"""Check the subject and requested relation before answering a factual question."""

import re

from .retrieve import words

_RETENTION = re.compile(r"\b(?:retain(?:ed|s|ing)?|retention|kept|keep(?:s|ing)?)\b", re.I)
_FREQUENCY = re.compile(r"\b(?:how (?:often|frequently)|frequency|cadence|interval)\b", re.I)
_RECURRENCE = re.compile(
    r"\b(?:every|each|hourly|daily|weekly|monthly|quarterly|annually|yearly|once|twice)\b", re.I
)
_DURATION = re.compile(
    r"\b\d+(?:\.\d+)?[ -]+(?:seconds?|minutes?|hours?|days?|weeks?|months?|quarters?|years?)\b",
    re.I,
)


def _durations(text):
    return {m.group().lower().replace("-", " ") for m in _DURATION.finditer(text)}


def focus_time_fact(question, topic, evidence):
    """Choose a single unambiguous temporal statement, preserving the original citation.

    Only the latest question selects intent. Older turns may help resolve the subject.
    Return None for other queries and for compound or ambiguous requests.
    """
    retention = bool(
        _RETENTION.search(question) or re.search(r"\bhow far back\b", question, re.I)
    )
    frequency = bool(_FREQUENCY.search(question))
    if retention == frequency:
        return None
    cue = _RETENTION if retention else _RECURRENCE
    focus = set(words(question))
    context = set(words(topic))
    candidates = []
    for hit in evidence:
        for sentence in re.split(r"(?<=[.!?;])\s+", hit["quote"]):
            if not cue.search(sentence):
                continue
            if not (_durations(sentence) or _RECURRENCE.search(sentence)):
                continue
            terms = set(words(sentence))
            score = (len(focus & terms), len(context & terms))
            candidates.append((score, hit, sentence))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    best, hit, sentence = candidates[0]
    if len(candidates) > 1 and candidates[1][0] == best:
        return None
    return hit, sentence


def supported_time_answer(answer, sentence):
    """Require matching time values and reject a reversal of the source relation."""
    values = _durations(sentence)
    if len(values) != 1 or _durations(answer) != values:
        return False
    if _RETENTION.search(sentence) and _RECURRENCE.search(answer):
        return False
    if _RECURRENCE.search(sentence) and _RETENTION.search(answer):
        return False
    return True


def scoped_evidence(question, hits):
    """Conservative pre-generation checks for explicit constraints in English queries.

    Exact identifiers and named qualifiers must be in the cited evidence. A
    street address or count request needs evidence of the requested type.
    """
    codes = set(re.findall(r"\b[a-z]{1,12}-?\d+\b", question.casefold()))
    names = {
        s.casefold()
        for s in re.findall(r"\b[A-Z][a-z]{2,}\b", question)
        if s.casefold() in words(question)
        and s.casefold()
        not in {
            "why",
            "where",
            "which",
            "explain",
            "compare",
            "describe",
            "give",
            "list",
            "show",
            "could",
            "would",
            "and",
            "also",
            "find",
            "summarize",
            "define",
        }
    }
    # Don't infer proper names from a title-cased query or a capitalized verb.
    if len(names) > 1 or (names and question.split()[0].casefold() in names):
        names = set()
    # A duration or an approval for a different operation should not stand
    # in for a monetary amount or an explicit exception policy.
    money = re.search(r"\b(?:price|pricing|fee|salary|costs?|budget)\b", question, re.I)
    exception = re.search(r"\b(?:exceptions?|waivers?|exemptions?)\b", question, re.I)
    selected = []
    for hit in hits:
        text = hit["quote"]
        tokens = set(words(hit.get("file", "") + " " + text))
        if not codes.union(names).issubset(tokens):
            continue
        count = re.search(r"\bhow many\s+(\w+)", question, re.I)
        if (
            count
            and not _DURATION.search("2 " + count[1])
            and not re.search(
                r"\d|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand)\b",
                _DURATION.sub("", text),
                re.I,
            )
        ):
            continue
        if re.search(r"\b(?:street|mailing|postal) address\b", question, re.I) and not re.search(
            r"\b(?:address|street|road|avenue|lane|boulevard|drive|st|rd|ave)\b", text, re.I
        ):
            continue
        if money and not re.search(
            r"[$₹€£¥]|\b(?:free|complimentary|no charge|costs?|fees?|price|dollars?|rupees?|usd|eur|gbp|inr|budget|salary)\b",
            text,
            re.I,
        ):
            continue
        if exception and not re.search(
            r"\b(?:exceptions?|waiv\w+|exempt\w*|unless|except|override\w*)\b", text, re.I
        ):
            continue
        selected.append(hit)
    # For a single fact, drop less specific alternatives when a more
    # complete match already covers every one of their query terms.
    if len(selected) > 1 and not re.search(
        r"\b(compare|versus|difference|list|both|or)\b", question, re.I
    ):
        terms = set(words(question))
        best = terms.intersection(words(selected[0]["quote"]))
        return [h for h in selected if not terms.intersection(words(h["quote"])) < best]
    return selected


def sentence_score(question, focus, sentence):
    # Reward the relation requested by the user, even when its subject was
    # already introduced in the preceding sentence.
    agent = bool(
        re.search(
            r"\b(?:who|whose|accountable|responsible|which team|which group)\b", question, re.I
        )
    )
    relation = bool(
        re.search(
            r"\b(?:owns?|owner|accountable|responsible|handles?|manages?|leads?)\b",
            sentence,
            re.I,
        )
    )
    # A threshold question can share a paragraph with a rollout percentage.
    threshold = bool(re.search(r"\b(?:threshold|error rate|limit|trigger)\b", question, re.I))
    condition = bool(
        re.search(
            r"\b(?:exceeds?|above|below|over|under|at least|more than|less than|reaches?)\b|[<>]",
            sentence,
            re.I,
        )
    )
    return (agent and relation, threshold and condition, len(focus.intersection(words(sentence))))
