# Redaction audit

PREREGISTRATION.md requires that 50 randomly chosen redacted texts be checked by hand before any model is run, and that the redaction rules be fixed only after that check. This folder holds the sample and the findings.

## Sample

`sample.jsonl` holds 50 earnings releases drawn by `scripts/redaction_audit.py` with seed 0. Companies are taken in random order from the SEC ticker list, and for each company one of its earnings releases filed between January 2022 and November 2026 is picked at random. Each row has the accession number, filing date, ticker, registered name, the redacted text and the masked text, both cut to 4,000 characters.

Filing years in the sample: 2022 (11), 2023 (7), 2024 (8), 2025 (10), 2026 (14).

To redraw it: `python scripts/redaction_audit.py` (needs `MARKET_MEMORY_USER_AGENT`).

## Method

Each redacted text was read from the start: the headline, dateline and opening paragraphs, where dates cluster. All 4,000 characters of every text were also scanned with patterns for date-like strings that the rules might have missed: four-digit numbers, month and weekday names, numeric dates in any separator, and two-digit fiscal years. In the masked texts, the scan looked for the company's names, its ticker, and email and web addresses.

The check was run, the rules were changed to close what it found, and the sample was redrawn and checked again. Both rounds are reported below.

## Before the first round

Inspecting a few releases while writing the rules showed that EDGAR puts a header line before each exhibit, such as `EX-99.1 2 tm254756d1_ex99-1.htm EX-99.1`. Its file name often encodes the filing date (`estaprq22025`, or `tm25…` for 2025). The header is not part of the release, so it is dropped.

## Round 1: leaks found

Dates (out of 50 texts):

| Leak | Releases | Example | Fix |
|---|---|---|---|
| Year marked as an estimate | 1 (2 places) | `FY 2024E capital expenditures` | years may end in E or A |
| Month on its own | 7 (8 places) | `In March, the Company announced` | month names on their own are redacted |
| Day left visible | 1 | `Exhibit 99.1` then `July 17, 2024` on the next line was read as "1 July", leaving `17,` | a date never spans a line break, and a day-first date cannot start inside a number |
| Dotted date | 1 | `FOR RELEASE (04.27.2022)` | `mm.dd.yyyy` is redacted, but not phone numbers like `952.417.3733` |

Company identity, in the masked texts:

| Leak | Release | Fix |
|---|---|---|
| Former name and ticker | XRN, reported as Global Medical REIT (NYSE: GMRE) | names include every former name in the company's SEC submissions; any ticker printed next to an exchange is masked everywhere |
| Curly apostrophe | FBYD, `Falcon’s` vs registered `Falcon's` | `'` and `’` match each other |
| `&` written as `and` | AIV, Apartment Investment and Management Company | `&` and `and` match each other |
| Suffix not recognised | OFRM, `Once Upon a Farm, PBC` | PBC added to the suffixes |
| Short web domain | KLAC, `kla.com` | names of three letters or more are masked in addresses, but only as a whole part of the address (`ir.kla.com`, not `oklahoma.gov`) |

## Round 2: after the fixes

No explicit date remains in any of the 50 redacted texts: no year from 1990 to 2029, no month name, and no numeric date.

What remains, and why:

- **Years outside 1990 to 2029**, as the pre-registration specifies. One release mentions notes `due 2034`.
- **A weekday** in one release (`on Thursday, [DATE]`). With the date removed it narrows little, so it is left in.
- **Named events and topics**, which the pre-registration leaves in on purpose, as Ng (2026) did. In this sample: COVID, the pandemic and the Omicron variant (2 releases), tariffs, inflation and interest rates (5), ether and bitcoin treasuries (2) and AI (2). These let a model reason about the era rather than remember the filing. The post-cutoff period in the analysis measures how much reasoning alone achieves.
- **Phone numbers** whose last four digits fall between 1990 and 2029 are redacted (one case, `843-740-[DATE]`). This hides nothing useful and leaks nothing.

In the masked texts:

- **Brand names and domains that differ from the registered name** stay visible: `Aimco` (Apartment Investment and Management), `Journal Technologies` (a Daily Journal subsidiary), `pr@ffin.kz` (Freedom Holding) and `ir@gov2x.com` (V2X). Masking every brand would need a hand-made list per company, which would not scale to the full sample, so this is reported as a limitation of the masked variant.
- **Tickers of one or two letters** (`TH`) are masked only next to an exchange name, because elsewhere they are ordinary words.

## A release with no text

One exhibit (GNLX, filed 2025-03-25) converts to nothing but `Exhibit 99.1`: the release is published as an image. The dataset build will exclude releases with fewer than 500 characters of text after conversion, recorded as Amendment 1 in PREREGISTRATION.md.
