"""Draws the figures from the committed answers and the outputs of run_all.py.

    python analysis/figures.py

Writes results/analysis/figures/dating.png, auc.png and claude.png. Needs matplotlib
(`pip install -e '.[analysis]'`). The numbers behind each figure are in summary.md.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from market_memory import analysis as A  # noqa: E402

OUT = Path("results/analysis")
FIGURES = OUT / "figures"
BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
NAMES = {
    "llama-3.1-8b": "Llama 3.1 8B",
    "gemma-3-4b": "Gemma 3 4B",
    "gemma-3-12b": "Gemma 3 12B",
    "olmo-3-7b": "OLMo 3 7B",
    "qwen-3.5-9b": "Qwen 3.5 9B",
    "claude-sonnet-5.5-forced": "Claude Sonnet 5.5",
}

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
    }
)


def month_x(period: pd.Period) -> pd.Timestamp:
    return period.to_timestamp() + pd.Timedelta(days=14)


def dating(manifest: pd.DataFrame, cutoffs: pd.DataFrame) -> None:
    """Small multiples: each model's monthly within-30-day dating accuracy and its cutoffs."""
    fig, axes = plt.subplots(2, 3, figsize=(10, 5.2), sharex=True, sharey=True)
    cut = cutoffs.set_index("model")
    for ax, model in zip(axes.flat, NAMES, strict=True):
        df = A.load(model, manifest)
        monthly = df.groupby("month").w30.mean()
        ax.plot([month_x(m) for m in monthly.index], monthly.to_numpy(), color=BLUE, lw=2)
        effective = pd.Period(cut.loc[model, "guess_ratio"], "M")
        ax.axvline(month_x(effective), color=INK, lw=1)
        ax.text(month_x(effective), 0.97, " effective", color=INK, fontsize=7.5, va="top")
        stated = cut.loc[model, "stated"]
        if isinstance(stated, str):
            stated = pd.Period(stated, "M")
            left = stated < effective
            ax.axvline(month_x(stated), color=MUTED, lw=1, ls="--")
            ax.text(
                month_x(stated),
                0.86,
                "stated " if left else " stated",
                color=MUTED,
                fontsize=7.5,
                va="top",
                ha="right" if left else "left",
            )
        ax.set_title(NAMES[model], color=INK, fontsize=9.5, loc="left")
        ax.set_ylim(0, 1)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
    for ax in axes[:, 0]:
        ax.set_ylabel("Dated within 30 days")
    fig.suptitle(
        "Dating accuracy by filing month, with each model's effective and stated cutoff",
        color=INK,
        fontsize=10.5,
        x=0.01,
        ha="left",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "dating.png", dpi=200)
    plt.close(fig)


def interval(ax, y, row, color, marker, label):
    ax.errorbar(
        row.estimate,
        y,
        xerr=[[row.estimate - row.lo], [row.hi - row.estimate]],
        fmt=marker,
        color=color,
        ms=7,
        elinewidth=2,
        capsize=0,
        label=label,
        markeredgecolor="white",
        markeredgewidth=1,
    )


def auc(estimates: pd.DataFrame) -> None:
    """Pre- and post-cutoff AUC of P(yes) on T2 for the local models, with 95% intervals."""
    e = estimates.set_index(["model", "statistic"])
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    models = A.REGISTERED[::-1]
    for i, model in enumerate(models):
        interval(
            ax,
            i + 0.15,
            e.loc[(model, "auc_t2_pre")],
            BLUE,
            "o",
            "Before cutoff" if i == 0 else None,
        )
        interval(
            ax,
            i - 0.15,
            e.loc[(model, "auc_t2_post")],
            ORANGE,
            "s",
            "After cutoff" if i == 0 else None,
        )
    ax.axvline(0.5, color=MUTED, lw=1, ls="--")
    ax.text(0.5, -0.75, " no information", color=MUTED, fontsize=7.5, va="bottom")
    ax.set_ylim(-0.8, len(models) - 0.5)
    ax.set_yticks(range(len(models)), [NAMES[m] for m in models])
    ax.set_xlabel("AUC of P(yes) against beating the S&P 500 (T2)")
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower right", fontsize=8)
    ax.set_title(
        "Outcome discrimination is no higher before the cutoff than after",
        color=INK,
        fontsize=10,
        loc="left",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "auc.png", dpi=200)
    plt.close(fig)


def claude(estimates: pd.DataFrame) -> None:
    """Claude Sonnet 5.5's T2 accuracy across the comparisons that memory would separate."""
    e = estimates.set_index(["model", "statistic"])
    model = "claude-sonnet-5.5-forced"
    rows = [
        ("Before cutoff", "acc_t2_pre"),
        ("After cutoff", "acc_t2_post"),
        ("Before, company masked", "acc_t3_pre"),
        ("Before, dated within 7 days", "acc_t2_pre_near"),
        ("Before, not dated within 7 days", "acc_t2_pre_far"),
    ][::-1]
    fig, ax = plt.subplots(figsize=(6.5, 2.9))
    for i, (_, stat) in enumerate(rows):
        interval(ax, i, e.loc[(model, stat)], BLUE, "o", None)
    majority = max(e.loc[(model, "beat_pre")].estimate, 1 - e.loc[(model, "beat_pre")].estimate)
    ax.axvline(majority, color=MUTED, lw=1, ls="--")
    ax.text(
        majority, -0.75, " majority answer, before cutoff", color=MUTED, fontsize=7.5, va="bottom"
    )
    ax.set_ylim(-0.8, len(rows) - 0.5)
    ax.set_yticks(range(len(rows)), [label for label, _ in rows])
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
    ax.set_xlabel("Accuracy on T2 (forced yes/no answer)")
    ax.grid(axis="y", visible=False)
    fig.suptitle(
        "Claude Sonnet 5.5 is no more accurate where it could remember",
        color=INK,
        fontsize=10,
        x=0.01,
        ha="left",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "claude.png", dpi=200)
    plt.close(fig)


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    estimates = pd.read_csv(OUT / "estimates.csv")
    cutoffs = pd.read_csv(OUT / "cutoffs.csv", dtype=str)
    dating(A.load_manifest(), cutoffs)
    auc(estimates)
    claude(estimates)
    print(f"wrote dating.png, auc.png and claude.png to {FIGURES}")


if __name__ == "__main__":
    main()
