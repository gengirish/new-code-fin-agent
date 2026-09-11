#!/usr/bin/env python
"""Generate the Phase III data figures from experiment records.

Reads ``docs/phase3/evidence/runs.jsonl`` and aggregates it through
``scripts.phase3_harness.scoring`` — the same code path that produces the LaTeX tables —
so a plotted number can never disagree with a tabulated one. Writes vector PDFs into
``docs/phase3/figures/``.

    python scripts/phase3_figures.py

Figures produced:
  fig_latency_cost.pgf     cost and claim volume per arm (the debate's price)
  fig_conviction.pgf       conviction distribution and confidence bands per arm

Deliberately NOT produced: a reliability diagram. The evaluated system emits a
near-constant action, so a predicted-vs-realised plot would look like a calibration
result while measuring only the HOLD-band rate. See Section 4.2 of the report.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

# PGF, not PNG/PDF: the plots are emitted as LaTeX drawing commands and \input into the
# report, so every figure in the document is vector, uses the document's own fonts, and
# is a diffable text file. No binary figure assets in the repository.
matplotlib.use("pgf")
import matplotlib.pyplot as plt  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.phase3_harness import arms as arms_mod  # noqa: E402
from scripts.phase3_harness import scoring  # noqa: E402

DEFAULT_RUNS = REPO_ROOT / "docs" / "phase3" / "evidence" / "runs.jsonl"
DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "figures"

ARM_ORDER = ["full", "no_trust", "no_debate", "no_trust_no_debate"]
ARM_LABEL = {
    "full": "Full\nsystem",
    "no_trust": "No trust\nlayer",
    "no_debate": "No\ndebate",
    "no_trust_no_debate": "Single\npass",
}
BAND_COLOR = {"high": "#4C9F70", "medium": "#E0A458", "low": "#C1666B"}

plt.rcParams.update(
    {
        "pgf.texsystem": "pdflatex",
        # Let the report's own font stack render every label, so the plots match the
        # surrounding text instead of shipping their own embedded fonts.
        "pgf.rcfonts": False,
        "font.family": "serif",
        "font.size": 8,
        "axes.titlesize": 9,
        "axes.labelsize": 8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
    }
)


def _load(runs_path: Path) -> list[dict[str, Any]]:
    if not runs_path.is_file():
        print(f"No run records at {runs_path}", file=sys.stderr)
        return []
    lines = runs_path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    return [r for r in rows if not r.get("error")]


def _present_arms(rows: list[dict[str, Any]]) -> list[str]:
    seen = {r["arm"] for r in rows}
    return [a for a in ARM_ORDER if a in seen]


def figure_latency_cost(rows: list[dict[str, Any]], out_dir: Path) -> Path:
    """Metered cost and claim volume per arm — what the debate actually buys."""
    arms = _present_arms(rows)
    aggs = {a: scoring.aggregate(rows, arms_mod.ARMS[a]) for a in arms}

    fig, (ax_cost, ax_claims) = plt.subplots(1, 2, figsize=(6.4, 2.5))
    x = range(len(arms))
    labels = [ARM_LABEL[a] for a in arms]

    costs = [aggs[a]["mean_cost_usd"] for a in arms]
    ax_cost.bar(x, costs, color="#5B7DB1", width=0.6)
    ax_cost.set_xticks(list(x), labels)
    ax_cost.set_ylabel("USD per analysis")
    ax_cost.set_title("Metered LLM cost")
    # Value labels are offset above the bar top (a bare va="bottom" sits on it) and the
    # axis gets headroom so they clear the title.
    for i, v in enumerate(costs):
        ax_cost.annotate(f"{v:.4f}", (i, v), xytext=(0, 2), textcoords="offset points",
                         ha="center", va="bottom", fontsize=7)
    ax_cost.margins(y=0.15)

    per_run_claims = [
        aggs[a]["total_claims"] / aggs[a]["runs"] if aggs[a]["runs"] else 0 for a in arms
    ]
    ax_claims.bar(x, per_run_claims, color="#7FA98B", width=0.6)
    ax_claims.set_xticks(list(x), labels)
    ax_claims.set_ylabel("Evidence-bound claims per run")
    ax_claims.set_title("Analytical output")
    for i, v in enumerate(per_run_claims):
        ax_claims.annotate(f"{v:.1f}", (i, v), xytext=(0, 2), textcoords="offset points",
                           ha="center", va="bottom", fontsize=7)
    ax_claims.margins(y=0.15)

    fig.tight_layout()
    path = out_dir / "fig_latency_cost.pgf"
    fig.savefig(path)
    plt.close(fig)
    return path


def figure_conviction(rows: list[dict[str, Any]], out_dir: Path) -> Path:
    """Conviction spread per arm plus the confidence band that produced it.

    This replaces a reliability diagram: it shows the effect the trust layer actually
    had (conviction collapse and band pinning) without implying calibration was measured.
    """
    arms = _present_arms(rows)
    fig, (ax_conv, ax_band) = plt.subplots(1, 2, figsize=(6.4, 2.6))

    data = [
        [r["conviction"] for r in rows if r["arm"] == a and r["conviction"] is not None]
        for a in arms
    ]
    labels = [ARM_LABEL[a] for a in arms]
    parts = ax_conv.boxplot(data, widths=0.5, showfliers=False, patch_artist=True)
    for box in parts["boxes"]:
        box.set(facecolor="#DCE6F2", edgecolor="#3A5A85")
    for median in parts["medians"]:
        median.set(color="#3A5A85", linewidth=1.4)
    for i, series in enumerate(data, start=1):
        ax_conv.scatter(
            [i + (j % 5 - 2) * 0.03 for j in range(len(series))],
            series,
            s=6, color="#3A5A85", alpha=0.55, zorder=3, linewidths=0,
        )
    ax_conv.set_xticks(range(1, len(arms) + 1), labels)
    ax_conv.set_ylabel(r"portfolio-manager conviction $\kappa'$")
    ax_conv.set_ylim(0, 1)
    ax_conv.set_title("Conviction by arm")

    bottoms = [0.0] * len(arms)
    for band in ("high", "medium", "low"):
        share = []
        for a in arms:
            counts = Counter(r.get("confidence_band") for r in rows if r["arm"] == a)
            total = sum(counts.values()) or 1
            share.append(100.0 * counts.get(band, 0) / total)
        ax_band.bar(
            range(len(arms)), share, bottom=bottoms, width=0.6,
            color=BAND_COLOR[band], label=band,
        )
        bottoms = [b + s for b, s in zip(bottoms, share, strict=True)]
    ax_band.set_xticks(range(len(arms)), labels)
    ax_band.set_ylabel("% of runs")
    ax_band.set_ylim(0, 100)
    ax_band.set_title("Confidence band assigned")
    ax_band.legend(frameon=False, fontsize=7, loc="lower right", ncol=3,
                   bbox_to_anchor=(1.02, -0.42))

    fig.tight_layout()
    path = out_dir / "fig_conviction.pgf"
    fig.savefig(path)
    plt.close(fig)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    rows = _load(args.runs)
    if not rows:
        return 1
    args.out.mkdir(parents=True, exist_ok=True)

    written = [figure_latency_cost(rows, args.out), figure_conviction(rows, args.out)]
    arms = _present_arms(rows)
    print(f"{len(rows)} run records across arms: {', '.join(arms)}")
    for path in written:
        print(f"  wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
