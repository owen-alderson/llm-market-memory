"""Hide the dates in a press release, and optionally the company, as fixed in PREREGISTRATION.md."""

import re

MAX_CHARS = 4000  # each text is cut to this length after redaction
DATE = "[DATE]"
COMPANY = "[COMPANY]"

_MONTH_NAMES = (
    "January February March April May June July August September October November December "
    "Jan Feb Mar Apr Jun Jul Aug Sept Sep Oct Nov Dec"
).split()
# Title or upper case only, so the verb "may" is never read as a month.
_MONTH = "(?:" + "|".join(n for m in _MONTH_NAMES for n in (m, m.upper())) + r")\.?"
_YEAR = r"(?:199\d|20[0-2]\d)[EA]?"  # 1990 to 2029, also 2024E (estimate) and 2024A (actual)
_S = r"[^\S\n]"  # a space that is not a line break: a date never spans two lines
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_DAYS = rf"{_DAY}(?:{_S}*[-–]{_S}*{_DAY})?"
_ORDINAL = r"(?i:first|second|third|fourth|1st|2nd|3rd|4th)"
# A two-digit year counts only with an apostrophe ('24) or glued to Q/H/FY (3Q24, FY24),
# so "first quarter 12 stores" is left alone.
_FISCAL_YEAR = rf"(?:{_YEAR}|['’]\d{{2}})"

# Order matters: longer forms first, so "March 5, 2024" is one [DATE], not "[DATE], [DATE]".
_PATTERNS = [
    # March 5, 2024 / Feb. 7, 2022 / March 5-7 / March 5th
    rf"\b{_MONTH}{_S}+{_DAYS}\b(?:,?{_S}*{_YEAR}\b)?",
    # 5 March 2024 (not the "1" of "Exhibit 99.1" before a month on the next line)
    rf"(?<![\d.]){_DAYS}{_S}+{_MONTH}(?:,?{_S}*{_YEAR}\b)?",
    # March 2024 / March of 2024
    rf"\b{_MONTH}(?:{_S}+(?i:of))?,?{_S}+{_YEAR}\b",
    # 3/5/2024, 03/05/24, 3-5-2024, 2024-03-05, 04.27.2022
    r"\b\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    # 04.27.2022 (but not phone numbers such as 952.417.3733)
    r"(?<![\d.])\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})(?![\d.]\d)",
    # third quarter of fiscal 2024 / fourth-quarter 2023 / first half of 2024
    rf"\b{_ORDINAL}(?:{_S}|-)+(?i:quarter|half){_S}+(?i:of{_S}+)?(?i:fiscal{_S}+(?:year{_S}+)?)?{_FISCAL_YEAR}\b",
    # Q3 2024 / Q3'24 / 3Q24 / Q3 FY24 / H1 2024 / 1H24
    rf"\b(?:Q[1-4]|[1-4]Q|H[12]|[1-4]H)(?:{_S}*(?:FY{_S}*)?{_FISCAL_YEAR}|{_S}*FY{_S}*\d{{2}}|(?:FY)?\d{{2}})\b",
    # FY24 / FY 2024 / FY'24
    rf"\bFY{_S}*(?:{_FISCAL_YEAR}|\d{{2}})\b",
    # fiscal 2024 / fiscal year 2024 / fiscal '24
    rf"\b(?i:fiscal{_S}+(?:year{_S}+)?){_FISCAL_YEAR}\b",
    # 2024-25 / 2024/25: the second part would give the year away
    rf"\b{_YEAR}{_S}*[-–/]{_S}*\d{{2}}\b",
    # any other year from 1990 to 2029
    rf"\b{_YEAR}\b",
    # a month on its own ("In March, the company..."): it still narrows the date
    r"\b(?:" + "|".join(n for m in _MONTH_NAMES[:12] for n in (m, m.upper())) + r")\b",
]
_DATE_RE = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))

# EDGAR puts a line like "EX-99.1 2 tm254756d1_ex99-1.htm EX-99.1" before the exhibit.
# It is not part of the release, and its file name often encodes the filing date.
_EDGAR_HEADER = re.compile(r"\AEX-\S+\s+\d+\s+\S+.*\n")


def redact_dates(text: str) -> str:
    return _DATE_RE.sub(DATE, _EDGAR_HEADER.sub("", text))


_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "llc",
    "lp", "l.p", "plc", "pbc", "holdings", "holding", "group", "n.v", "nv", "s.a", "sa", "ag",
    "se",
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
_TICKER_AT_EXCHANGE = re.compile(rf"({_EXCHANGES}\s*:\s*)([A-Z][A-Z.]{{0,5}})\b")


def _word_pattern(word: str) -> str:
    # The SEC writes "Falcon's" and "&"; releases often write "Falcon’s" and "and".
    if word in ("&", "and", "AND"):
        return r"(?:&|and)"
    return re.escape(word).replace("'", "['’]")


def mask_company(text: str, names: list[str], ticker: str) -> str:
    """Replace the company's names (current and former), short forms, tickers and web addresses.

    Any ticker printed next to an exchange name is masked everywhere, which also catches the
    company's former tickers.
    """
    forms = sorted({f for name in names for f in name_forms(name)}, key=len, reverse=True)
    for form in forms:  # longest first, so "Tetra Tech, Inc." is one marker
        words = r"\s+".join(_word_pattern(w) for w in form.split())
        pattern = rf"(?<!\w){words}(?!\w){_SUFFIX_RE}"
        text = re.sub(pattern, _capitalised, text, flags=re.IGNORECASE)
    for squashed in {re.sub(r"[^a-z0-9]", "", f.lower()) for f in forms}:
        if len(squashed) >= 3:
            # The name must start the address or follow a dot, @ or slash: ir.kla.com, not
            # oklahoma.gov.
            address = rf"(?<![\w.@/-])(?:[\w.-]*[.@/])?{squashed}{_ADDRESS_TAIL}"
            text = re.sub(address, COMPANY, text, flags=re.IGNORECASE)
    symbols = {ticker} | {m.group(2) for m in _TICKER_AT_EXCHANGE.finditer(text)}
    text = _TICKER_AT_EXCHANGE.sub(rf"\g<1>{COMPANY}", text)
    for symbol in symbols:
        if len(symbol) >= 3:  # shorter tickers (F, ON, IT) are ordinary words
            text = re.sub(rf"(?<![\w$.]){re.escape(symbol)}(?!\w)", COMPANY, text)
    return text
