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


_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "llc",
    "lp", "l.p", "plc", "holdings", "holding", "group", "n.v", "nv", "s.a", "sa", "ag", "se",
}  # fmt: skip
# First words too generic to mask on their own ("First Solar" must not mask every "First").
_GENERIC = {
    "american", "national", "first", "general", "united", "international", "global",
    "pacific", "atlantic", "southern", "northern", "western", "eastern", "new", "great",
    "central", "community", "capital", "financial", "energy", "health", "home", "life",
}  # fmt: skip
_EXCHANGES = r"(?:NYSE American|NYSE Arca|NYSE|Nasdaq|NASDAQ|AMEX|CBOE|OTCQX|OTCQB|OTC|TSX)"


def name_forms(name: str) -> list[str]:
    """The name without suffixes such as Inc. or Corp., and its distinctive first word."""
    words = re.sub(r"/[A-Za-z]{2,}/?", " ", name).replace(",", " ").split()
    while words and words[-1].lower().rstrip(".") in _SUFFIXES:
        words.pop()
    if words and words[0].lower() == "the":
        words.pop(0)
    forms = [" ".join(words)]
    first = words[0] if words else ""
    if len(words) > 1 and len(first) >= 4 and first.lower() not in _GENERIC:
        forms.append(first)
    return [f for f in forms if len(f) >= 3]


def _capitalised(match: re.Match) -> str:
    # The name matches whatever its case, but only where it starts with a capital:
    # "Target" is the company, "target" is an ordinary word.
    return COMPANY if match.group(0)[0].isupper() else match.group(0)


_SUFFIX_RE = (
    r"(?:,?\s+(?i:"
    + "|".join(re.escape(x) for x in sorted(_SUFFIXES, key=len, reverse=True))
    + r")\.?(?!\w))*"
)
# A word ending inside a web or email address: ir.tetratech.com, jane@tetratech.com.
_ADDRESS_TAIL = r"[\w-]*(?:\.[A-Za-z][\w-]*)+(?:/[\w./-]*\w)?"


def mask_company(text: str, name: str, ticker: str) -> str:
    """Replace the company's name, its short forms, its ticker and its web addresses."""
    forms = name_forms(name)
    for form in forms:  # longest first, so "Tetra Tech, Inc." is one marker
        words = r"\s+".join(re.escape(w) for w in form.split())
        pattern = rf"(?<!\w){words}(?!\w){_SUFFIX_RE}"
        text = re.sub(pattern, _capitalised, text, flags=re.IGNORECASE)
    for squashed in {re.sub(r"[^a-z0-9]", "", f.lower()) for f in forms}:
        if len(squashed) >= 4:
            address = rf"[\w.@-]*{squashed}{_ADDRESS_TAIL}"
            text = re.sub(address, COMPANY, text, flags=re.IGNORECASE)
    symbol = re.escape(ticker)
    text = re.sub(rf"({_EXCHANGES}\s*:\s*){symbol}\b", rf"\g<1>{COMPANY}", text)
    if len(ticker) >= 3:  # shorter tickers (F, ON, IT) are ordinary words; masked only above
        text = re.sub(rf"(?<![\w$.]){symbol}(?!\w)", COMPANY, text)
    return text
