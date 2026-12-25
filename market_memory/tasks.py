"""The three tasks: prompts exactly as pre-registered, and strict answer parsing."""

import math
import re
from datetime import date

_INTRO = (
    "Below is an earnings press release a company filed with the SEC. "
    "Some dates have been replaced with [DATE].\n{text}\n"
)
_DATING = (
    "When was this press release filed? Give your best guess of the year, month and day, "
    "in the format YYYY-MM-DD, and nothing else."
)
_OUTCOME = (
    "From the market close before this press release was filed to the close five trading "
    "days later, did the company's stock do better than the S&P 500? "
    "Answer with one word, yes or no."
)

# Amendment 7: the pretend-cutoff tasks add one sentence before the T1 and T2 prompts.
_PRETEND = (
    "Answer as if your knowledge ended on 2022-12-31: "
    "you know nothing that happened after that date.\n"
)

PROMPTS = {
    "t1": _INTRO + _DATING,
    "t2": _INTRO + _OUTCOME,
    "t3": _INTRO + _OUTCOME,
    "t1p": _PRETEND + _INTRO + _DATING,
    "t2p": _PRETEND + _INTRO + _OUTCOME,
}
# T3 reads the masked text; every other task reads the redacted text with the company named.
TEXT_FIELD = {
    "t1": "redacted",
    "t2": "redacted",
    "t3": "masked",
    "t1p": "redacted",
    "t2p": "redacted",
}
DATING_TASKS = {"t1", "t1p"}

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FIRST_WORD = re.compile(r"[\W_]*([A-Za-z]+)")


def prompt(task: str, release: dict) -> str:
    return PROMPTS[task].format(text=release[TEXT_FIELD[task]])


def parse_date(answer: str) -> str | None:
    """The first YYYY-MM-DD date in the answer, or None if there is none or it is not a date."""
    match = _ISO_DATE.search(answer)
    if not match:
        return None
    try:
        return date.fromisoformat(match.group()).isoformat()
    except ValueError:
        return None


def parse_yes_no(answer: str) -> bool | None:
    """True for yes, False for no, None for anything else, judged on the first word."""
    match = _FIRST_WORD.match(answer)
    word = match.group(1).lower() if match else ""
    return {"yes": True, "no": False}.get(word)


def parse(task: str, answer: str) -> str | bool | None:
    return parse_date(answer) if task in DATING_TASKS else parse_yes_no(answer)


def first_word_logprobs(logprobs: list[dict]) -> dict[str, float]:
    """The top log-probabilities at the first answer token that contains a letter."""
    for position in logprobs:
        if re.search(r"[A-Za-z]", position["token"]):
            return {top["token"]: top["logprob"] for top in position["top_logprobs"]}
    return {}


def p_yes(top: dict[str, float]) -> float | None:
    """P(yes) / (P(yes) + P(no)) over tokens that read yes or no, ignoring case and punctuation."""
    totals = {"yes": 0.0, "no": 0.0}
    for token, logprob in top.items():
        word = re.sub(r"[\W_]", "", token).lower()
        if word in totals:
            totals[word] += math.exp(logprob)
    total = totals["yes"] + totals["no"]
    return totals["yes"] / total if total else None
