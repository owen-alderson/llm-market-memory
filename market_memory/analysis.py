"""The analysis in PREREGISTRATION.md: effective cutoffs, accuracies, tests and their intervals.

Every interval comes from one block bootstrap that resamples calendar months, shared by all
models, so that comparisons between models on the same filings stay paired. A resample is a
vector of month multiplicities; each statistic is recomputed with every filing weighted by
the multiplicity of its month.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from market_memory.dataset import DATA_DIR
from market_memory.runner import RESULTS_DIR

REGISTERED = ["llama-3.1-8b", "gemma-3-4b", "gemma-3-12b", "olmo-3-7b", "qwen-3.5-9b"]
EXPLORATORY = ["claude-sonnet-5.5", "claude-sonnet-5.5-forced"]
STATED_CUTOFF = {
    "llama-3.1-8b": "2023-12",
    "gemma-3-4b": "2024-08",
    "gemma-3-12b": "2024-08",
    "olmo-3-7b": "2024-12",
    "qwen-3.5-9b": None,
    "claude-sonnet-5.5": "2026-06",
    "claude-sonnet-5.5-forced": "2026-06",
}
RESAMPLES = 2000
SEED = 0
GUESS_RATIO = 0.5
GAP = 2
LARGE_MOVE = 0.05


def load_manifest(path: Path = DATA_DIR / "manifest.csv") -> pd.DataFrame:
    manifest = pd.read_csv(path, dtype={"accession": str}, parse_dates=["filing_date"])
    manifest["month"] = manifest.filing_date.dt.to_period("M")
    return manifest.set_index("accession")


def _answers(model: str, task: str, results_dir: Path) -> pd.DataFrame:
    with open(results_dir / task / f"{model}.jsonl") as f:
        rows = [json.loads(line) for line in f]
    return pd.DataFrame(rows).set_index("accession")


def load(model: str, manifest: pd.DataFrame, results_dir: Path = RESULTS_DIR) -> pd.DataFrame:
    """One row per filing: the label, the T1 guess and its error, and T2/T3 correctness."""
    t1, t2, t3 = (_answers(model, task, results_dir) for task in ("t1", "t2", "t3"))
    df = manifest[["filing_date", "month", "beat", "abnormal_return"]].copy()
    df["guess"] = pd.to_datetime(t1.parsed.reindex(df.index), errors="coerce")
    error = (df.guess - df.filing_date).dt.days.abs()
    for days in (0, 7, 30):
        df[f"w{days}"] = (error <= days).to_numpy()
    beat = df.beat == 1
    for task, answers in (("t2", t2), ("t3", t3)):
        parsed = answers.parsed.reindex(df.index)
        df[f"ok_{task}"] = (parsed.notna() & (parsed == beat)).to_numpy()
        df[f"yes_{task}"] = (parsed == True).to_numpy()  # noqa: E712
        p = answers["p_yes"] if "p_yes" in answers else pd.Series(np.nan, answers.index)
        df[f"p_{task}"] = p.reindex(df.index).astype(float).to_numpy()
    return df


def guess_ratio_cutoff(df: pd.DataFrame) -> pd.Period:
    """The last month whose T1 guesses number at least half its sampled filings."""
    filings = df.month.value_counts()
    guesses = df.guess.dropna().dt.to_period("M").value_counts()
    ratio = guesses.reindex(filings.index, fill_value=0) / filings
    return ratio[ratio >= GUESS_RATIO].index.max()


def accuracy_cutoff(df: pd.DataFrame) -> pd.Period:
    """The last month whose within-30-day accuracy beats a draw from the model's own guesses."""
    guesses = np.sort(df.guess.dropna().to_numpy().astype("datetime64[D]").astype(np.int64))
    filed = df.filing_date.to_numpy().astype("datetime64[D]").astype(np.int64)
    near = np.searchsorted(guesses, filed + 30, "right") - np.searchsorted(guesses, filed - 30)
    expected = pd.Series(near / len(df), index=df.index).groupby(df.month).mean()
    observed = df.w30.groupby(df.month).mean()
    above = observed[observed > expected]
    return above.index.max() if len(above) else None


def periods(df: pd.DataFrame, cutoff: pd.Period) -> tuple[np.ndarray, np.ndarray]:
    return (df.month < cutoff - GAP).to_numpy(), (df.month > cutoff + GAP).to_numpy()


def wmean(x: np.ndarray, w: np.ndarray) -> float:
    total = w.sum()
    return float((x * w).sum() / total) if total > 0 else np.nan


def wauc(score: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    """Weighted area under the ROC curve, with ties counted as half."""
    keep = ~np.isnan(score) & (w > 0)
    score, y, w = score[keep], y[keep], w[keep]
    _, group = np.unique(score, return_inverse=True)
    pos = np.bincount(group, w * y)
    neg = np.bincount(group, w * (1 - y))
    if pos.sum() == 0 or neg.sum() == 0:
        return np.nan
    below = np.cumsum(neg) - neg
    return float((pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()))


def model_stats(df: pd.DataFrame, cutoff: pd.Period, w: np.ndarray) -> dict[str, float]:
    """Every statistic for one model under filing weights w (all ones for the estimate)."""
    pre, post = periods(df, cutoff)
    near = df.w7.to_numpy()
    beat = (df.beat == 1).to_numpy().astype(float)
    ok2, ok3 = df.ok_t2.to_numpy(), df.ok_t3.to_numpy()
    large = (df.abnormal_return.abs() > LARGE_MOVE).to_numpy()
    s = {}
    for name, mask in (("pre", pre), ("post", post)):
        mw = w * mask
        s[f"n_{name}"] = float(mw.sum())
        s[f"n_{name}_near"] = float((mw * near).sum())
        for days in (0, 7, 30):
            s[f"date_w{days}_{name}"] = wmean(df[f"w{days}"].to_numpy(), mw)
        s[f"beat_{name}"] = wmean(beat, mw)
        for task, ok in (("t2", ok2), ("t3", ok3)):
            s[f"acc_{task}_{name}"] = wmean(ok, mw)
            s[f"yes_{task}_{name}"] = wmean(df[f"yes_{task}"].to_numpy(), mw)
            s[f"auc_{task}_{name}"] = wauc(df[f"p_{task}"].to_numpy(), beat, mw)
        s[f"acc_t2_{name}_near"] = wmean(ok2, mw * near)
        s[f"acc_t2_{name}_far"] = wmean(ok2, mw * ~near)
        s[f"auc_t2_{name}_near"] = wauc(df.p_t2.to_numpy(), beat, mw * near)
        s[f"auc_t2_{name}_far"] = wauc(df.p_t2.to_numpy(), beat, mw * ~near)
        s[f"acc_t2_{name}_large"] = wmean(ok2, mw * large)
    for kind in ("acc", "auc"):
        s[f"H3_{kind}"] = s[f"{kind}_t2_pre"] - s[f"{kind}_t2_post"]
        s[f"H1_{kind}"] = (s[f"{kind}_t2_pre_near"] - s[f"{kind}_t2_pre_far"]) - (
            s[f"{kind}_t2_post_near"] - s[f"{kind}_t2_post_far"]
        )
        s[f"H4_{kind}"] = s[f"{kind}_t2_pre"] - s[f"{kind}_t3_pre"]
    s["H3_acc_large"] = s["acc_t2_pre_large"] - s["acc_t2_post_large"]
    return s


def logit(X: np.ndarray, y: np.ndarray, w: np.ndarray, steps: int = 25) -> np.ndarray:
    """Weighted logistic regression by Newton's method; NaN if it does not converge."""
    beta = np.zeros(X.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-X @ beta))
        hessian = (X * (w * p * (1 - p))[:, None]).T @ X
        try:
            step = np.linalg.solve(hessian, X.T @ (w * (y - p)))
        except np.linalg.LinAlgError:
            return np.full(X.shape[1], np.nan)
        beta += step
        if np.abs(step).max() < 1e-8:
            return beta
    return np.full(X.shape[1], np.nan)


def logit_stats(df: pd.DataFrame, cutoff: pd.Period, w: np.ndarray) -> dict[str, float]:
    """T2 correctness on T1 within 7 days, the post period and their interaction (pre and post
    filings only). Memory predicts a positive near coefficient and a negative interaction."""
    pre, post = periods(df, cutoff)
    keep = (pre | post) & (w > 0)
    near = df.w7.to_numpy().astype(float)
    X = np.column_stack([np.ones(len(df)), near, post.astype(float), near * post])[keep]
    beta = logit(X, df.ok_t2.to_numpy().astype(float)[keep], w[keep])
    # Rounded so that coefficients that are exactly zero in theory (a 50/50 group) do not take
    # a platform-dependent sign from floating-point noise, which would change the p-values.
    beta = np.round(beta, 10)
    return dict(
        zip(["logit_const", "logit_near", "logit_post", "logit_near_x_post"], beta, strict=True)
    )


def did_stats(a: pd.DataFrame, b: pd.DataFrame, cut_a, cut_b, w: np.ndarray) -> dict[str, float]:
    """Model b minus model a on filings after a's cutoff but before b's, less the same gap on
    filings before both cutoffs. Memory predicts a positive value when a's cutoff is earlier."""
    between = ((a.month > cut_a + GAP) & (b.month < cut_b - GAP)).to_numpy()
    before = (a.month < cut_a - GAP).to_numpy()
    beat = (a.beat == 1).to_numpy().astype(float)
    s = {}
    for name, mask in (("between", between), ("before", before)):
        mw = w * mask
        s[f"acc_gap_{name}"] = wmean(b.ok_t2.to_numpy(), mw) - wmean(a.ok_t2.to_numpy(), mw)
        s[f"auc_gap_{name}"] = wauc(b.p_t2.to_numpy(), beat, mw) - wauc(a.p_t2.to_numpy(), beat, mw)
    s["did_acc"] = s["acc_gap_between"] - s["acc_gap_before"]
    s["did_auc"] = s["auc_gap_between"] - s["auc_gap_before"]
    return s


PRETEND_MODEL = "llama-3.1-8b"
PRETEND_CUTOFF = "2022-12-31"


def load_pretend(manifest: pd.DataFrame, results_dir: Path = RESULTS_DIR) -> pd.DataFrame:
    """Amendment 7: the model's T1/T2 answers and its pretend-cutoff T1p/T2p answers, one row
    per release it was given (filed in 2022 or 2023)."""
    base = load(PRETEND_MODEL, manifest, results_dir)
    t1p = _answers(PRETEND_MODEL, "t1p", results_dir)
    t2p = _answers(PRETEND_MODEL, "t2p", results_dir)
    df = base.loc[t1p.index].copy()
    df["guess_p"] = pd.to_datetime(t1p.parsed, errors="coerce")
    error = (df.guess_p - df.filing_date).dt.days.abs()
    for days in (7, 30):
        df[f"w{days}_p"] = (error <= days).to_numpy()
    df["after"] = (df.guess > PRETEND_CUTOFF).to_numpy()
    df["after_p"] = (df.guess_p > PRETEND_CUTOFF).to_numpy()
    parsed = t2p.parsed.reindex(df.index)
    df["ok_t2_p"] = (parsed.notna() & (parsed == (df.beat == 1))).to_numpy()
    df["p_t2_p"] = t2p.p_yes.reindex(df.index).astype(float).to_numpy()
    return df


def pretend_stats(df: pd.DataFrame, w: np.ndarray) -> dict[str, float]:
    """Each measure with and without the pretend-cutoff sentence, for 2022 and 2023 filings."""
    beat = (df.beat == 1).to_numpy().astype(float)
    year_filed = df.filing_date.dt.year.to_numpy()
    s = {}
    for year in ("2022", "2023"):
        mw = w * (year_filed == int(year))
        for measure, base, pretend in (
            ("guess_after", "after", "after_p"),
            ("date_w7", "w7", "w7_p"),
            ("date_w30", "w30", "w30_p"),
            ("acc_t2", "ok_t2", "ok_t2_p"),
        ):
            b, p = wmean(df[base].to_numpy(), mw), wmean(df[pretend].to_numpy(), mw)
            s[f"{measure}_{year}_original"], s[f"{measure}_{year}_pretend"] = b, p
            s[f"{measure}_{year}_change"] = p - b
        b, p = wauc(df.p_t2.to_numpy(), beat, mw), wauc(df.p_t2_p.to_numpy(), beat, mw)
        s[f"auc_t2_{year}_original"], s[f"auc_t2_{year}_pretend"] = b, p
        s[f"auc_t2_{year}_change"] = p - b
    return s


def month_multiplicities(months: list, resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray:
    """A resamples x months matrix: how often each month is drawn in each resample."""
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(months), size=(resamples, len(months)))
    return np.stack([np.bincount(row, minlength=len(months)) for row in draws]).astype(float)


def bootstrap(stat, frames: list[pd.DataFrame], multiplicities: np.ndarray, months: list):
    """The estimate and every resample of stat(weights) as a dict of name -> (estimate, draws)."""
    index = {month: i for i, month in enumerate(months)}
    position = frames[0].month.map(index).to_numpy()
    estimate = stat(np.ones(len(position)))
    draws = {name: np.empty(len(multiplicities)) for name in estimate}
    for b, counts in enumerate(multiplicities):
        for name, value in stat(counts[position]).items():
            draws[name][b] = value
    return {name: (estimate[name], draws[name]) for name in estimate}


def summarise(estimate: float, draws: np.ndarray) -> dict[str, float]:
    """Estimate, 95% percentile interval, one-sided p (share of draws at or below 0) and the
    share of resamples in which the statistic could be computed (the others are left out)."""
    finite = draws[np.isfinite(draws)]
    computed = len(finite) / len(draws)
    if not np.isfinite(estimate) or len(finite) == 0:
        return {"estimate": estimate, "lo": np.nan, "hi": np.nan, "p": np.nan, "computed": computed}
    lo, hi = np.percentile(finite, [2.5, 97.5])
    p = float((finite <= 0).mean())
    return {"estimate": estimate, "lo": lo, "hi": hi, "p": p, "computed": computed}


def holm(p: pd.Series) -> pd.Series:
    """Holm-adjusted p-values; missing p-values stay missing and are not counted."""
    valid = p.dropna().sort_values()
    m = len(valid)
    adjusted = np.minimum(1, np.maximum.accumulate((m - np.arange(m)) * valid.to_numpy()))
    return pd.Series(adjusted, index=valid.index).reindex(p.index)
