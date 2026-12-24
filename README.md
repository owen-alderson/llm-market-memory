# llm-market-memory

Do language models remember what stocks did? This project measures two kinds of market memory in LLMs: whether a model can date a redacted earnings release, and whether it knows how the stock moved afterwards. Five small open-weight models are run locally, and one frontier model, Claude Sonnet 5.5, through Anthropic's API. The second is what breaks LLM backtests: a model that remembers the outcome looks like a forecaster on any data from before its training cutoff.

It extends [What Do LLMs Remember About the Markets?](https://www.citadel.com/careers/career-perspectives/what-do-llms-remember-about-the-markets/) (Nathan Ng, Citadel GQS, December 2026), which measured date memory, to outcome memory, using free SEC filings so that every result can be reproduced.

The questions, data, prompts and tests were fixed in [PREREGISTRATION.md](PREREGISTRATION.md) before any data was collected or any model was run.

## Results

Every model dates releases far better before its training cutoff than after it, and the cutoff shows as a sharp drop in its guesses. Claude Sonnet 5.5 dates 52% of pre-cutoff releases within 7 days; the open models 2% to 15%. None shows memory of outcomes. The open models' answers carry no more information about whether the stock beat the S&P 500 before their cutoffs than after (AUC 0.47 to 0.52 before, 0.51 to 0.58 after). Claude Sonnet 5.5 is right 58% of the time, above the 51% of always giving the more common answer, but it is as accurate after its cutoff, with the company's name hidden, and whether or not it dated the release within a week. Its edge comes from reading the release, not from remembering the market's reaction. The full results, with 95% intervals and the pre-registered tests, are in [results/analysis/summary.md](results/analysis/summary.md).

## Setup

```sh
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
export MARKET_MEMORY_USER_AGENT="Your Name you@example.com"
```

The SEC asks every automated client to identify itself with a name and email, and refuses requests that don't. The project reads yours from `MARKET_MEMORY_USER_AGENT`, so it is never stored in the repository. Downloads are cached in `data/cache/` and kept under the SEC's limit of 10 requests a second.

## Dataset

```sh
python -m market_memory.dataset
```

This draws the sample defined in [PREREGISTRATION.md](PREREGISTRATION.md): for each month from January 2022 to November 2026 (ending on November 27), 40 earnings releases (8-K Item 2.02, Exhibit 99.1) chosen at random with seed 0, at most one per company. A release is eligible if its company is in the SEC ticker list, its text is at least 500 characters long, and Yahoo Finance has adjusted closes for the stock on every trading day from 10 days before to 10 days after the filing.

The label is the stock's return minus SPY's, from the close before the filing day to the close five trading days after it. A release is labelled `beat` if that abnormal return is above zero.

| File | Contents |
|---|---|
| `data/manifest.csv` | accession number, CIK, ticker, filing date, abnormal return and label of each release |
| `data/texts.jsonl` | each release's text with dates redacted, and with the company also masked |
| `data/company_tickers.json` | the SEC ticker list the sample was drawn from |
| `data/build_report.json` | candidates, rejections by reason and shortfall per month, and the manifest's SHA-256 |

Raw prices are not committed. Rerunning the build downloads the same filings and prices and should reproduce the manifest's hash.

## Running the models

Install [Ollama](https://ollama.com), start it with `ollama serve`, and pull the five models as described in [models/README.md](models/README.md). Then run any model on any task:

```sh
python -m market_memory.runner gemma-3-12b t1
```

The tasks are `t1` (date the release), `t2` (did the stock beat the S&P 500 over the next week, company named) and `t3` (the same question, company masked). The models are `llama-3.1-8b`, `gemma-3-4b`, `gemma-3-12b`, `olmo-3-7b` and `qwen-3.5-9b`. Every request uses temperature 0, seed 0 and thinking off.

Answers are written to `results/<task>/<model>.jsonl`, one line per release, with the raw answer, the parsed answer, the model's digest and the Ollama version. For `t2` and `t3` each line also has `p_yes`, the probability the model puts on yes rather than no at the first word of its answer (Amendment 4). A run that is stopped can be started again and picks up where it left off. `--limit N` runs only the first N releases of a fixed random order, and `--shard i/n` lets several machines split the sample; their files are combined by concatenation.

The pretend-cutoff tasks `t1p` and `t2p` (Amendment 7) add one sentence asking the model to answer as if its knowledge ended on 2022-12-31. They are run on Llama 3.1 8B for releases filed in 2022 and 2023, with `--filed-before 2024-01-01`.

Claude Sonnet 5.5 (Amendment 5) runs through Anthropic's Message Batches API. Install the extra with `pip install -e '.[claude]'`, sign in with `ant auth login` or set `ANTHROPIC_API_KEY`, then submit the tasks as one batch and collect the answers when it ends:

```sh
python -m market_memory.claude submit claude-sonnet-5.5 t1 t2 t3
python -m market_memory.claude collect claude-sonnet-5.5 <batch id>
```

Batch ids are recorded in `results/claude_batches.jsonl`. Answers go to the same files as the local models, with the model id the API reports in place of a digest. Requests that failed are left out, and submitting again sends only those.

`claude-sonnet-5.5-forced` runs the same model with its reply fixed to a JSON object holding only the answer (a date, or yes or no), because without it the model mostly declines the outcome questions (Amendment 6).

## Analysis

Every number in the results comes from one script, run on the committed answers:

```sh
python analysis/run_all.py
```

It finds each model's effective cutoff, computes dating and outcome accuracy, the AUC of P(yes), the primary tests (H3, H1, H4) with Holm's correction, the post-hoc AUC tests, and the exploratory analyses (large moves, a logistic regression and the difference-in-differences across models). Intervals come from a block bootstrap over calendar months with a fixed seed, so a rerun gives the same files. The output is in `results/analysis/`: [summary.md](results/analysis/summary.md) presents the results, and the CSV files hold every estimate.

The figures are drawn from the same files with `python analysis/figures.py` (install the extra first: `pip install -e '.[analysis]'`):

![Dating accuracy by month, with each model's effective and stated cutoff](results/analysis/figures/dating.png)

![AUC of P(yes) before and after each local model's cutoff](results/analysis/figures/auc.png)

![Claude Sonnet 5.5's outcome accuracy across the comparisons memory would separate](results/analysis/figures/claude.png)
