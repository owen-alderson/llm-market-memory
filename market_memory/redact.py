"""Hide the dates in a press release, and optionally the company, as fixed in PREREGISTRATION.md."""

import re

DATE = "[DATE]"
COMPANY = "[COMPANY]"

_MONTH_NAMES = (
    "January February March April May June July August September October November December "
    "Jan Feb Mar Apr Jun Jul Aug Sept Sep Oct Nov Dec"
).split()
# Title or upper case only, so the verb "may" is never read as a month.
_MONTH = "(?:" + "|".join(n for m in _MONTH_NAMES for n in (m, m.upper())) + r")\.?"
_YEAR = r"(?:199\d|20[0-2]\d)"  # 1990 to 2029
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_DAYS = rf"{_DAY}(?:\s*[-–]\s*{_DAY})?"
_ORDINAL = r"(?i:first|second|third|fourth|1st|2nd|3rd|4th)"
# A two-digit year counts only with an apostrophe ('24) or glued to Q/H/FY (3Q24, FY24),
# so "first quarter 12 stores" is left alone.
_FISCAL_YEAR = rf"(?:{_YEAR}|['’]\d{{2}})"

# Order matters: longer forms first, so "March 5, 2024" is one [DATE], not "[DATE], [DATE]".
_PATTERNS = [
    # March 5, 2024 / Feb. 7, 2022 / March 5-7 / March 5th
    rf"\b{_MONTH}\s+{_DAYS}\b(?:,?\s*{_YEAR}\b)?",
    # 5 March 2024
    rf"\b{_DAYS}\s+{_MONTH}(?:,?\s*{_YEAR}\b)?",
    # March 2024 / March of 2024
    rf"\b{_MONTH}(?:\s+(?i:of))?,?\s+{_YEAR}\b",
    # 3/5/2024, 03/05/24, 3-5-2024, 2024-03-05
    r"\b\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    # third quarter of fiscal 2024 / fourth-quarter 2023 / first half of 2024
    rf"\b{_ORDINAL}[\s-]+(?i:quarter|half)\s+(?i:of\s+)?(?i:fiscal\s+(?:year\s+)?)?{_FISCAL_YEAR}\b",
    # Q3 2024 / Q3'24 / 3Q24 / Q3 FY24 / H1 2024 / 1H24
    rf"\b(?:Q[1-4]|[1-4]Q|H[12]|[1-4]H)(?:\s*(?:FY\s*)?{_FISCAL_YEAR}|\s*FY\s*\d{{2}}|(?:FY)?\d{{2}})\b",
    # FY24 / FY 2024 / FY'24
    rf"\bFY\s*(?:{_FISCAL_YEAR}|\d{{2}})\b",
    # fiscal 2024 / fiscal year 2024 / fiscal '24
    rf"\b(?i:fiscal\s+(?:year\s+)?){_FISCAL_YEAR}\b",
    # 2024-25 / 2024/25: the second part would give the year away
    rf"\b{_YEAR}\s*[-–/]\s*\d{{2}}\b",
    # any other year from 1990 to 2029
    rf"\b{_YEAR}\b",
]
_DATE_RE = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))

# EDGAR puts a line like "EX-99.1 2 tm254756d1_ex99-1.htm EX-99.1" before the exhibit.
# It is not part of the release, and its file name often encodes the filing date.
_EDGAR_HEADER = re.compile(r"\AEX-\S+\s+\d+\s+\S+.*\n")


def redact_dates(text: str) -> str:
    return _DATE_RE.sub(DATE, _EDGAR_HEADER.sub("", text))
