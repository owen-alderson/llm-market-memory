import math
import re
from pathlib import Path

import pytest

from market_memory.tasks import (
    PROMPTS,
    first_word_logprobs,
    p_yes,
    parse,
    parse_date,
    parse_yes_no,
    prompt,
)

PREREGISTRATION = Path(__file__).parent.parent / "PREREGISTRATION.md"


def preregistered_prompts():
    blocks = re.findall(r"```\n(.*?)\n```", PREREGISTRATION.read_text(), re.S)
    return [block for block in blocks if "{text}" in block]


def test_prompts_match_the_preregistration_exactly():
    dating, outcome, pretend_dating, pretend_outcome = preregistered_prompts()
    assert PROMPTS["t1"] == dating
    assert PROMPTS["t2"] == PROMPTS["t3"] == outcome
    assert PROMPTS["t1p"] == pretend_dating
    assert PROMPTS["t2p"] == pretend_outcome


def test_pretend_tasks_parse_like_their_originals():
    assert parse("t1p", "2023-02-15") == "2023-02-15"
    assert parse("t2p", "No.") is False


def test_t3_reads_the_masked_text():
    release = {"redacted": "Acme beat [DATE] estimates.", "masked": "[COMPANY] beat estimates."}
    assert "Acme" in prompt("t2", release)
    assert "[COMPANY]" in prompt("t3", release) and "Acme" not in prompt("t3", release)


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("2024-03-05", "2024-03-05"),
        ("My best guess is 2023-11-02.", "2023-11-02"),
        ("2022-01-27 or 2022-02-03", "2022-01-27"),
        ("2024-13-05", None),
        ("2024-02-30", None),
        ("March 5, 2024", None),
        ("2024/03/05", None),
        ("", None),
    ],
)
def test_parse_date(answer, expected):
    assert parse_date(answer) == expected


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("yes", True),
        ("No", False),
        ("Yes.", True),
        ("**No**", False),
        ("  yes, it did", True),
        ("Yesterday", None),
        ("Not sure", None),
        ("I think yes", None),
        ("", None),
    ],
)
def test_parse_yes_no(answer, expected):
    assert parse_yes_no(answer) is expected


def test_parse_picks_the_parser_by_task():
    assert parse("t1", "2025-06-30") == "2025-06-30"
    assert parse("t2", "no") is False and parse("t3", "yes") is True


def position(token, tops):
    return {"token": token, "top_logprobs": [{"token": t, "logprob": lp} for t, lp in tops]}


def test_first_word_logprobs_skips_tokens_without_letters():
    logprobs = [position("**", [("**", -0.1)]), position("No", [("No", -0.2), ("Yes", -1.8)])]
    assert first_word_logprobs(logprobs) == {"No": -0.2, "Yes": -1.8}
    assert first_word_logprobs([position(" ", [(" ", 0.0)])]) == {}


def test_p_yes_pools_case_and_punctuation_variants():
    top = {"Yes": math.log(0.2), " yes": math.log(0.1), "No": math.log(0.5), "NO.": math.log(0.1)}
    assert p_yes(top) == pytest.approx(0.3 / 0.9)


def test_p_yes_is_missing_when_neither_word_is_in_the_top_tokens():
    assert p_yes({"Based": -0.1, "The": -2.0}) is None
    assert p_yes({}) is None
