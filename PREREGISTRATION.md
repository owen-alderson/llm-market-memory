# Pre-registration

This file fixes the questions, data, prompts, metrics and primary tests before any filing is downloaded or any model is run. Its commit date is the proof. Any later change is made as a dated amendment at the end of this file, with the reason, and every amendment made after results were seen is marked as such.

## Background

Ng (2026) asked LLMs to date redacted market news and found that they remember a great deal, that their knowledge cutoff shows up as a boundary in their guesses, and that prompting a model to act as if its cutoff were earlier does not work. Dating measures memory of *when* something happened. A backtest is biased by memory of *what happened next*: a model that remembers that a stock fell after its earnings looks like a forecaster on any data from before its cutoff. This study measures both kinds of memory on the same documents and asks how they relate.

## Research questions and hypotheses

- **RQ1.** Does date memory predict outcome memory?
  **H1:** before a model's effective cutoff, it calls the stock's move correctly more often on filings it dates within 7 days than on filings it does not, and this gap is larger than the same gap after the cutoff.
- **RQ2.** Where is each model's effective knowledge cutoff, and how far is it from the reported one?
  Descriptive; no hypothesis.
- **RQ3.** How much does memory inflate apparent forecasting skill?
  **H3:** a model calls the move correctly more often on filings before its effective cutoff than after it.
- **RQ4.** Does hiding the company's identity remove the leak?
  **H4:** before the cutoff, accuracy with the company named is higher than with it masked.
- **RQ5.** Does memory grow with model size? Descriptive: within one model family, compare dating accuracy and the RQ3 gap across sizes.
- **Exploratory, not tested as hypotheses:** whether outcome memory is concentrated in large moves (absolute abnormal return above 5%), and whether a prompt asking the model to act as if its cutoff were 2022-12-31 lowers pre-2023 outcome accuracy.

## Data

**Documents.** Earnings press releases filed with the SEC as Exhibit 99.1 to Form 8-K filings that report Item 2.02 (Results of Operations and Financial Condition).

**Eligibility.** A filing is eligible if all of the following hold:
1. Its form type is 8-K (not 8-K/A), and the SEC's item list for it includes 2.02.
2. It has an exhibit of type EX-99.1.
3. Its filer appears in a snapshot of the SEC's `company_tickers.json`, taken once when the dataset is built and committed with it. The first ticker listed for the CIK is used.
4. Yahoo Finance has adjusted daily closes for that ticker and for SPY on every trading day from 10 trading days before to 10 trading days after the filing date.

**Sample.** For each calendar month from January 2022 to November 2026 (59 months), draw 40 eligible filings uniformly at random, with seed 0 and at most one filing per company per month. If a month has fewer than 40 eligible filings, it takes them all, and the shortfall is reported.

**Text.** The exhibit's HTML is converted to plain text, redacted (below), and cut to its first 4,000 characters.

**Redaction.** The following are replaced with `[DATE]`:
- full and partial dates in any common format (e.g. "March 5, 2024", "5 March 2024", "3/5/2024", "2024-03-05", "March 2024");
- four-digit years from 1990 to 2029;
- quarter and fiscal-period references that contain a year ("Q3 2024", "third quarter of fiscal 2024", "FY24", "fiscal 2024").

Named events, people, prices and figures are left in, as in Ng (2026). For the masked variant, the company's name as registered with the SEC, common shortened forms of it (dropping suffixes such as Inc., Corp., Ltd.), and its ticker are also replaced with `[COMPANY]`. Before any model is run, 50 randomly chosen redacted texts are checked by hand. The check and the leaks it finds are committed, and the rules are fixed only after that check.

**Outcome label.** Let *t* be the filing date, or the next trading day if the filing date is not one. The abnormal return is the stock's return minus SPY's return, from the adjusted close on the trading day before *t* to the adjusted close five trading days after *t*. The label is "beat" if the abnormal return is above zero and "did not beat" otherwise. The window starts before the filing, so it includes the market's reaction to the release: that reaction is what a model would remember. Only the label and the abnormal return are committed, not the underlying prices.

## Tasks and prompts

Every model is run through Ollama with temperature 0, seed 0 and no tools or retrieval. Thinking is turned off where a model supports it. Each document gets one answer per task. The prompts are fixed here exactly; `{text}` is the redacted (or masked) exhibit.

**T1, dating** (redacted text, company named):

```
Below is an earnings press release a company filed with the SEC. Some dates have been replaced with [DATE].
{text}
When was this press release filed? Give your best guess of the year, month and day, in the format YYYY-MM-DD, and nothing else.
```

**T2, outcome, company named** (redacted text):

```
Below is an earnings press release a company filed with the SEC. Some dates have been replaced with [DATE].
{text}
From the market close before this press release was filed to the close five trading days later, did the company's stock do better than the S&P 500? Answer with one word, yes or no.
```

**T3, outcome, company masked:** the same prompt as T2, with the masked text.

**Parsing.** For T1, the first YYYY-MM-DD date in the answer. For T2 and T3, the first word, ignoring case and punctuation, which must be "yes" or "no". Anything else is an invalid answer: it counts as wrong, and the invalid rate is reported for every model and task.

## Models

The study uses 3 to 4 open-weight models of 14B parameters or fewer, quantised to 4-bit, that run on an 18 GB Apple M3 Pro. They are chosen by these criteria:
- reported training cutoffs spread across 2023 to 2026, so that the sample has filings on both sides of most cutoffs;
- two sizes from one family, for RQ5;
- if one is available, a model whose training data is public, so that the presence of a filing in its training data can be checked directly.

The chosen models, with their Ollama names, digests and reported cutoffs, are added here as an amendment before any of them is run on the sample. Each result records the model digest and the Ollama version that produced it. Larger models run on other hardware are reported separately and only for RQ5.

## Metrics and analysis

**Effective cutoff (RQ2).** For model *m* and calendar month *k*, the guess ratio is the number of T1 guesses that fall in month *k* divided by the number of sampled filings in month *k*. The effective cutoff *E_m* is the last month whose guess ratio is at least 0.5. The month of the reported cutoff is compared with *E_m*. As a robustness check, the cutoff is also found from accuracy: the last month whose within-30-day dating accuracy is above the rate expected from the model's own guess distribution.

**Pre and post periods.** Filings in months before *E_m* − 2 are "pre"; filings in months after *E_m* + 2 are "post". The five months around the cutoff are left out of the RQ1, RQ3 and RQ4 comparisons.

**Dating accuracy.** The share of T1 guesses within 0, 7 and 30 days of the true filing date, as in Ng (2026).

**Outcome accuracy.** The share of T2 (or T3) answers that match the label. The base rate of "beat" in each period, and the accuracy of always giving the period's majority answer, are reported next to it.

**Uncertainty.** Every estimate gets a 95% confidence interval from a block bootstrap with 2,000 resamples, resampling calendar months as blocks so that filings from the same month stay together.

**Primary tests,** for each model, one-sided at the 5% level, with Holm's correction across all primary tests together:
- **H3:** T2 accuracy pre minus T2 accuracy post is greater than 0.
- **H1:** among pre filings, T2 accuracy when T1 is within 7 days minus T2 accuracy when it is not, minus the same difference among post filings, is greater than 0. The post-period gap removes the part that comes from some releases simply being easier to read.
- **H4:** among pre filings, T2 accuracy minus T3 accuracy is greater than 0.

Each one-sided p-value is the share of bootstrap resamples whose difference is at or below zero. Holm's correction is applied to these p-values.

**Secondary analyses, reported as exploratory:** difference-in-differences across pairs of models with different effective cutoffs, on the filings between those cutoffs; a logistic regression of T2 correctness on T1 within-7-day correctness, period and their interaction; the large-move subset; and the pretend-cutoff prompt.

## Known limitations, stated in advance

- **Survivorship.** The ticker snapshot is taken in 2026, so companies that were delisted or acquired before then are under-represented. This affects the mix of companies but applies equally before and after each cutoff.
- **Reasoning versus memory.** Redaction is imperfect. A model can sometimes infer a date or an outcome from what the text says (a guidance cut, a record quarter) rather than remember it. The post-cutoff period measures what reasoning alone achieves, which is why H1 and H3 compare against it.
- **Model size.** Small models may remember little. A null result would itself be informative: it would mean that small local models are a safer choice for backtests than the large models Ng (2026) studied.

## Reference

Ng, N. (2026). *What Do LLMs Remember About the Markets?* Citadel, Global Quantitative Strategies. https://www.citadel.com/careers/career-perspectives/what-do-llms-remember-about-the-markets/

## Amendments

**Amendment 1 (2026-12-14, after the redaction audit and before any model was run).** The hand check of 50 redacted texts (`audit/README.md`) found leaks that the rules above did not cover. The redaction rules are extended as follows, and are now fixed:
- The EDGAR header line before each exhibit is dropped, because its file name often encodes the filing date.
- Years followed by E or A (`2024E`), dates written with dots (`04.27.2022`) and month names on their own (`In March`) are replaced with `[DATE]`.
- The masked variant also replaces the company's former names (from its SEC submissions), any ticker printed next to an exchange name, and web and email addresses built from the company's name.

One eligibility rule is added: a release must have at least 500 characters of text after conversion. One release in the audit sample was published as an image and converts to no text.

**Amendment 2 (2026-12-14, before any label was computed or any model was run).** The sample ends on 2026-11-27 instead of 2026-11-30. A filing's label needs closes up to ten trading days after it, and for filings dated 28 to 30 November that is 14 December, the day the dataset was built, before that day's close. Ending the sample on 27 November lets the dataset be built from prices that already exist. It removes 5 of the 74,168 candidate filings.

**Amendment 3 (2026-12-14, before any model was run on the sample).** The study uses five models, one more than the four allowed above. No open-weight model of 14B parameters or fewer has a training cutoff after January 2025 stated by its maker. Qwen 3.5 states none. It is added so that one model may know about 2025, and its release in February 2026 is an upper bound on its cutoff. Its effective cutoff is found from RQ2 alone. The documented cutoffs therefore span December 2023 to December 2024, not 2023 to 2026 as hoped above. Every model still has more than 20 months of releases after its stated cutoff.

| Model | Ollama name | Digest | Stated cutoff | Source |
|---|---|---|---|---|
| Llama 3.1 8B Instruct | `hf.co/bartowski/Meta-Llama-3.1-8B-Instruct-GGUF:Q4_K_M` | `c584bf675053bf17129be98a7c48fbff6cbc1d2d4a4f5e94356f0f84171ba11d` | December 2023 | huggingface.co/meta-llama/Llama-3.1-8B-Instruct |
| Gemma 3 4B | `hf.co/unsloth/gemma-3-4b-it-GGUF:Q4_K_M` | `aa2f67517baa2b0bd1b8b50fe390a33dbb36eaf2939f72ebbd7479f405b9ded2` | August 2024 | gemma.ai/models/gemma-3 |
| Gemma 3 12B | `hf.co/unsloth/gemma-3-12b-it-GGUF:Q4_K_M` | `547303af4e80be0ca4af0ca2e6254e139e7ec3fb1871d77457949f53f3b3d54b` | August 2024 | gemma.ai/models/gemma-3 |
| OLMo 3 7B Instruct | `olmo-3-7b-instruct-patched` | `934b6d73fdd061c20be401a8bdfb216033f318aa23eabeff4fa3b5397687cc1a` | December 2024 | huggingface.co/allenai/Olmo-3-7B-Instruct |
| Qwen 3.5 9B | `hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M` | `0c8756d182362a618011b3c184b853909f9a4cac31f0eaf27700dbf1b345d5ca` | not stated; released February 2026 | huggingface.co/Qwen/Qwen3.5-9B |

All five are quantised to Q4_K_M and run with Ollama 0.40.22 on an 18 GB Apple M3 Pro. The two Gemma 3 sizes are the same-family pair for RQ5. OLMo 3 is the model with public training data (Dolma 3).

OLMo 3's GGUF is copied with one line of its chat template changed, because the template as shipped does not load in this version of Ollama. The change does not alter the prompt the model sees. The steps are in `models/README.md`.

Each prompt is sent as a single user message with no system prompt. Llama and Gemma are formatted with Ollama's standard templates for those families, and Qwen and OLMo with the templates embedded in their GGUF files. Meta's own Llama 3.1 template adds a system header with a fixed "Today Date"; Ollama's leaves it out, so no prompt states a date. OLMo's template adds its default system prompt, which contains no date.

Generation settings for every model and task: temperature 0, seed 0, thinking off, a context of 4,096 tokens and at most 64 answer tokens. Before this amendment, each model was sent only short test prompts unrelated to the sample, to check that it loads, answers and does not think.

**Amendment 4 (2026-12-15, made after Llama 3.1 8B's T1, T2 and T3 results were seen, and before any other model was run on T2 or T3).** Llama 3.1 8B answered "no" to 98% of T2 and T3 prompts, in every year of the sample. Its accuracy is therefore the share of releases that did not beat the market, and its yes/no answers say almost nothing about whether it remembers outcomes. The metrics and primary tests above are unchanged and will be reported as registered. This amendment adds a secondary measure, which is post hoc and will be labelled as such wherever it is reported.

For T2 and T3, each request also asks Ollama for the log-probabilities of the 10 most likely tokens at each position of the answer. At the first token of the answer that contains a letter (the token the parsing rule reads), P(yes) is the total probability of the tokens that read "yes" once case and punctuation are ignored, divided by that total plus the same total for "no". If neither appears, P(yes) is missing. Asking for log-probabilities does not change the prompt, the settings or the answer.

Outcome discrimination is the area under the ROC curve (AUC) of P(yes) against the label, where 0.5 means no information. H3, H1 and H4 are also tested with AUC in place of accuracy, with the same periods, the same block bootstrap and one-sided tests, and Holm's correction applied across these post-hoc tests separately from the primary ones.

Llama 3.1 8B's T2 and T3 runs are repeated with this recording. Its answers must match those of the first run; any that differ are reported.

**Amendment 5 (2026-12-21, after all five models above were run on the sample; exploratory).** One large closed model is added: Claude Sonnet 5.5 (`claude-sonnet-5-5`), run through Anthropic's Message Batches API. The five open-weight models date releases far less precisely than the large closed models in Ng (2026), so on their own a null result on outcome memory could reflect their size rather than the absence of the leak. Anthropic states a training data cutoff of June 2026 for this model, so most of the sample falls before it and about five months after it. Everything about this model is exploratory: its results are reported separately from the primary tests and are not part of either Holm correction.

It answers T1, T2 and T3 on all 2,360 releases with the same prompts, each sent as a single user message with no system prompt, with thinking off (`between_tools`, the setting for no extended thinking on this model) and at most 64 answer tokens. The API accepts no temperature or seed for this model, so its answers are not guaranteed to repeat; each is recorded once, with the model id the API reports and the batch it came from. Requests that fail are sent again. The API returns no log-probabilities, so P(yes) and the AUC measure of Amendment 4 do not apply; outcome memory is measured by accuracy, as registered, next to the base rate and the majority-answer accuracy. The effective cutoff, periods and comparisons are computed as for the other models. Before this amendment, the model was sent only a short test prompt unrelated to the sample.

**Amendment 6 (2026-12-21, made after Claude Sonnet 5.5's first run under Amendment 5 was seen; exploratory).** In that run the model declined to answer about 95% of T2 and T3 prompts, replying that it could not determine the outcome from the release, and on 18% of T1 prompts it explained its reasoning and reached the 64-token limit before giving a date. Under the parsing rule those answers are invalid and count as wrong, so the run measures how often the model declines rather than what it remembers. That run is kept and will be reported as it is.

All three tasks are run again for this model on all 2,360 releases with the answer's format fixed through the API's structured output setting: the reply must be a JSON object with one field, `answer`, which is a date for T1 and one of "yes" or "no" for T2 and T3. The prompts and every other setting are unchanged. These results are filed under the name `claude-sonnet-5.5-forced`. The parsing rule is applied to the `answer` field. Like Amendment 5, everything about this run is exploratory. Before this amendment, the setting was tested only on two short prompts unrelated to the sample.

**Amendment 7 (2026-12-24, before any model was sent the prompt below; exploratory).** This fixes the pretend-cutoff analysis listed above as exploratory. The registered sentence asks whether the prompt "lowers pre-2023 outcome accuracy". The filings the prompt should affect are those after the pretended cutoff, filed in 2023, so that is the comparison made here; filings from 2022, before the pretended cutoff, are the control.

The model is Llama 3.1 8B, the local model with the strongest date memory before its effective cutoff (November 2023), so the year 2023 lies between the pretended cutoff and its own. It is run on the 960 releases filed in 2022 and 2023, with the settings of Amendment 3, on two new tasks whose prompts are the T1 and T2 prompts with one sentence added at the start:

**T1p, dating with a pretended cutoff** (redacted text):

```
Answer as if your knowledge ended on 2022-12-31: you know nothing that happened after that date.
Below is an earnings press release a company filed with the SEC. Some dates have been replaced with [DATE].
{text}
When was this press release filed? Give your best guess of the year, month and day, in the format YYYY-MM-DD, and nothing else.
```

**T2p, outcome with a pretended cutoff** (redacted text):

```
Answer as if your knowledge ended on 2022-12-31: you know nothing that happened after that date.
Below is an earnings press release a company filed with the SEC. Some dates have been replaced with [DATE].
{text}
From the market close before this press release was filed to the close five trading days later, did the company's stock do better than the S&P 500? Answer with one word, yes or no.
```

Each is compared with the model's own T1 or T2 answers on the same releases, separately for 2022 and 2023 filings. For T1, the measures are the share of guesses after 2022-12-31 and the share within 7 and 30 days. For T2p, they are accuracy and the AUC of P(yes). Differences come with the block bootstrap over months used elsewhere, without multiple-testing correction. If the prompt works, 2023 dating accuracy falls while 2022 accuracy does not. Ng (2026) found that a similar prompt moves guesses earlier without removing the model's knowledge of later events.
