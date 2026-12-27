"""Separate retention from recurrence before answering time-sensitive questions."""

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
    retention = bool(_RETENTION.search(question))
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
