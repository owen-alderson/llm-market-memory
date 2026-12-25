import json
from itertools import product

import numpy as np
import pandas as pd
import pytest

from market_memory import analysis as A


def brute_auc(score, y, w):
    total = 0.0
    for (si, yi, wi), (sj, yj, wj) in product(zip(score, y, w, strict=True), repeat=2):
        if yi == 1 and yj == 0:
            total += wi * wj * (1.0 if si > sj else 0.5 if si == sj else 0.0)
    return total / (sum(w[y == 1]) * sum(w[y == 0]))


def test_wauc_matches_pairwise_count_with_ties_and_weights():
    rng = np.random.default_rng(1)
    score = rng.choice([0.1, 0.4, 0.4, 0.7, 0.9], 30)
    y = rng.integers(0, 2, 30)
    w = rng.integers(0, 3, 30).astype(float)
    assert A.wauc(score, y, w) == pytest.approx(brute_auc(score, y, w))


def test_wauc_ignores_missing_scores_and_needs_both_classes():
    assert A.wauc(np.array([0.2, np.nan, 0.8]), np.array([0, 1, 1]), np.ones(3)) == 1.0
    assert np.isnan(A.wauc(np.array([0.2, 0.8]), np.array([1, 1]), np.ones(2)))


def test_holm_matches_hand_computation_and_skips_missing():
    p = pd.Series([0.01, 0.04, np.nan, 0.03], index=list("abcd"))
    adjusted = A.holm(p)
    assert adjusted["a"] == pytest.approx(0.03)
    assert adjusted["d"] == pytest.approx(0.06)
    assert adjusted["b"] == pytest.approx(0.06)
    assert np.isnan(adjusted["c"])


def test_summarise_gives_one_sided_share_at_or_below_zero():
    out = A.summarise(0.5, np.array([-1.0, 0.0, 1.0, 2.0, np.nan]))
    assert out["p"] == pytest.approx(0.5)
    assert out["computed"] == pytest.approx(0.8)
    assert np.isnan(A.summarise(np.nan, np.ones(3))["p"])


def test_month_multiplicities_are_reproducible_and_sum_to_month_count():
    m = A.month_multiplicities(list(range(12)), resamples=50)
    assert m.shape == (50, 12) and (m.sum(axis=1) == 12).all()
    assert (m == A.month_multiplicities(list(range(12)), resamples=50)).all()


def test_logit_recovers_known_coefficients():
    rng = np.random.default_rng(2)
    x = rng.integers(0, 2, 20000).astype(float)
    y = (rng.random(20000) < 1 / (1 + np.exp(-(-0.5 + 1.0 * x)))).astype(float)
    beta = A.logit(np.column_stack([np.ones_like(x), x]), y, np.ones_like(x))
    assert beta == pytest.approx([-0.5, 1.0], abs=0.08)


def synthetic(tmp_path):
    """Two years of monthly filings. The model dates 2022 filings exactly and guesses 2022-06-15
    afterwards; it answers outcomes correctly in 2022 and says no afterwards."""
    dates = pd.date_range("2022-01-10", periods=24, freq="MS") + pd.Timedelta(days=9)
    rows = []
    for i, day in enumerate(dates):
        for j in range(4):
            rows.append(
                {
                    "accession": f"a{i}-{j}",
                    "cik": 1,
                    "ticker": "X",
                    "filing_date": day.date().isoformat(),
                    "abnormal_return": 0.06 if j % 2 else -0.02,
                    "beat": j % 2,
                }
            )
    manifest = pd.DataFrame(rows)
    manifest.to_csv(tmp_path / "manifest.csv", index=False)
    for task in ("t1", "t2", "t3"):
        (tmp_path / task).mkdir()
        with open(tmp_path / task / "m.jsonl", "w") as f:
            for r in rows:
                early = r["filing_date"] < "2023-01-01"
                if task == "t1":
                    parsed = r["filing_date"] if early else "2022-06-15"
                else:
                    parsed = bool(r["beat"]) if early else False
                line = {"accession": r["accession"], "parsed": parsed}
                if task != "t1":
                    line["p_yes"] = (0.9 if parsed else 0.1) if early else 0.5
                f.write(json.dumps(line) + "\n")
    return A.load_manifest(tmp_path / "manifest.csv")


def test_load_and_statistics_on_synthetic_model(tmp_path):
    df = A.load("m", synthetic(tmp_path), tmp_path)
    assert A.guess_ratio_cutoff(df) == pd.Period("2022-12", "M")
    assert A.accuracy_cutoff(df) == pd.Period("2022-12", "M")
    s = A.model_stats(df, pd.Period("2022-12", "M"), np.ones(len(df)))
    assert s["date_w0_pre"] == 1.0 and s["date_w7_post"] == 0.0
    assert s["acc_t2_pre"] == 1.0 and s["acc_t2_post"] == 0.5
    assert s["H3_acc"] == 0.5 and s["H4_acc"] == 0.0
    assert s["auc_t2_pre"] == 1.0 and s["auc_t2_post"] == 0.5
    assert np.isnan(s["H1_acc"])  # no post filing is dated within 7 days
    assert s["acc_t2_pre_large"] == 1.0


def test_bootstrap_estimate_is_unweighted_and_draws_vary(tmp_path):
    df = A.load("m", synthetic(tmp_path), tmp_path)
    months = sorted(df.month.unique())
    mult = A.month_multiplicities(months, resamples=40)
    out = A.bootstrap(lambda w: A.model_stats(df, pd.Period("2022-12", "M"), w), [df], mult, months)
    estimate, draws = out["acc_t2_post"]
    assert estimate == 0.5 and len(draws) == 40
    estimate, draws = out["H3_acc"]
    assert estimate == 0.5 and np.nanstd(draws) >= 0


def test_did_is_zero_for_identical_models(tmp_path):
    df = A.load("m", synthetic(tmp_path), tmp_path)
    s = A.did_stats(df, df, pd.Period("2022-06", "M"), pd.Period("2023-10", "M"), np.ones(len(df)))
    assert s["did_acc"] == 0.0 and s["did_auc"] == 0.0


def test_pretend_changes_are_zero_when_answers_repeat(tmp_path, monkeypatch):
    manifest = synthetic(tmp_path)
    for task in ("t1", "t2"):
        (tmp_path / f"{task}p").mkdir()
        (tmp_path / f"{task}p" / "m.jsonl").write_text((tmp_path / task / "m.jsonl").read_text())
    monkeypatch.setattr(A, "PRETEND_MODEL", "m")
    df = A.load_pretend(manifest, tmp_path)
    s = A.pretend_stats(df, np.ones(len(df)))
    assert s["date_w7_2022_original"] == 1.0 and s["guess_after_2022_original"] == 0.0
    assert s["guess_after_2023_original"] == 0.0  # later filings are all guessed as 2022-06-15
    assert all(v == 0 for k, v in s.items() if k.endswith("_change"))
