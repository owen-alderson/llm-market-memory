# llm-market-memory

Do small open-weight language models remember what stocks did? This project measures two kinds of market memory in LLMs run locally: whether a model can date a redacted earnings release, and whether it knows how the stock moved afterwards. The second is what breaks LLM backtests: a model that remembers the outcome looks like a forecaster on any data from before its training cutoff.

It extends [What Do LLMs Remember About the Markets?](https://www.citadel.com/careers/career-perspectives/what-do-llms-remember-about-the-markets/) (Nathan Ng, Citadel GQS, December 2026), which measured date memory, to outcome memory, using free SEC filings so that every result can be reproduced.

The questions, data, prompts and tests were fixed in [PREREGISTRATION.md](PREREGISTRATION.md) before any data was collected or any model was run.

## Setup

```sh
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
export MARKET_MEMORY_USER_AGENT="Your Name you@example.com"
```

The SEC asks every automated client to identify itself with a name and email, and refuses requests that don't. The project reads yours from `MARKET_MEMORY_USER_AGENT`, so it is never stored in the repository. Downloads are cached in `data/cache/` and kept under the SEC's limit of 10 requests a second.
