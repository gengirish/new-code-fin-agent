"""Emit LaTeX table fragments from experiment records.

Each writer produces a standalone ``table`` environment that the report pulls in
with ``\\input{evidence/tab_*.tex}``, so numbers in the report are never typed by
hand and never drift from the runs that produced them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from quorum.agents.llm_tiers import MODEL_COSTS, TIER_NODE_DEFAULTS, TIER_ROUTES

CALIBRATION_BINS: list[tuple[float, float]] = [
    (0.0, 0.4),
    (0.4, 0.5),
    (0.5, 0.6),
    (0.6, 0.7),
    (0.7, 1.01),
]


def _esc(text: Any) -> str:
    out = str(text)
    for char, repl in (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
    ):
        out = out.replace(char, repl)
    return out


def _table(caption: str, label: str, colspec: str, header: list[str], rows: list[list[str]]) -> str:
    lines = [
        r"\begin{table}[h!]",
        r"    \centering",
        f"    \\caption{{{caption}}}",
        f"    \\label{{{label}}}",
        r"    \small",
        f"    \\begin{{tabular}}{{{colspec}}}",
        r"        \toprule",
        "        " + " & ".join(f"\\textbf{{{h}}}" for h in header) + r" \\",
        r"        \midrule",
    ]
    lines += ["        " + " & ".join(row) + r" \\" for row in rows]
    lines += [r"        \bottomrule", r"    \end{tabular}", r"\end{table}", ""]
    return "\n".join(lines)


def _write(out_dir: Path, name: str, content: str) -> Path:
    path = out_dir / name
    path.write_text(content, encoding="utf-8")
    return path


def _pct(value: float | None) -> str:
    return "---" if value is None else f"{100.0 * value:.1f}"


def _num(value: float | None, places: int = 3) -> str:
    return "---" if value is None else f"{value:.{places}f}"


def write_provenance_table(out_dir: Path, per_arm: dict[str, dict[str, Any]]) -> Path:
    rows = []
    for agg in per_arm.values():
        rows.append(
            [
                _esc(agg["label"]),
                str(agg["runs"]),
                str(agg["total_claims"]),
                _pct(agg["claims_with_evidence_rate"]),
                _num(agg["mean_evidence_per_claim"], 2),
                _pct(agg["stance_valid_rate"]),
                _pct(agg["dissent_recorded_rate"]),
            ]
        )
    return _write(
        out_dir,
        "tab_provenance.tex",
        _table(
            "Provenance integrity by arm. Every claim is required by schema to cite at "
            "least one evidence span; the rate is measured, not assumed.",
            "tab:provenance",
            "lcccccc",
            [
                "Arm",
                "Runs",
                "Claims",
                "Cited (\\%)",
                "Ev./claim",
                "Stance ok (\\%)",
                "Dissent (\\%)",
            ],
            rows,
        ),
    )


def write_ablation_table(out_dir: Path, per_arm: dict[str, dict[str, Any]]) -> Path:
    rows = []
    for agg in per_arm.values():
        rows.append(
            [
                _esc(agg["label"]),
                _num(agg["mean_conviction"]),
                _num(agg["conviction_sd"]),
                _num(agg["mean_contradictions"], 2),
                _pct(agg["decision_accuracy_5d"]),
                _num(agg["brier_score"]),
                _num(agg["expected_calibration_error"]),
            ]
        )
    return _write(
        out_dir,
        "tab_ablation.tex",
        _table(
            "Ablation results. Accuracy is the 5-day forward-return criterion; Brier "
            "score and ECE measure how well conviction tracks realized correctness "
            "(lower is better for both).",
            "tab:ablation",
            "lcccccc",
            [
                "Arm",
                "Mean $\\kappa$",
                "SD $\\kappa$",
                "Contra./run",
                "Accuracy (\\%)",
                "Brier",
                "ECE",
            ],
            rows,
        ),
    )


def write_calibration_table(out_dir: Path, bins: list[dict[str, Any]]) -> Path:
    rows = [
        [
            # Braced: a cell starting with "[" directly after \midrule would otherwise
            # be scanned as booktabs' optional argument and run away to end of file.
            f"{{[{row['lower']:.1f}, {row['upper']:.1f})}}",
            str(row["count"]),
            _num(row["mean_conviction"]),
            _pct(row["accuracy"]),
            _num(row["gap"]),
        ]
        for row in bins
    ]
    return _write(
        out_dir,
        "tab_calibration.tex",
        _table(
            "Reliability of the full system: realized 5-day hit rate within each "
            "conviction bucket. A perfectly calibrated system has gap $\\approx 0$.",
            "tab:calibration",
            "lcccc",
            ["Conviction bucket", "$n$", "Mean $\\kappa$", "Hit rate (\\%)", "Gap"],
            rows,
        ),
    )


def write_latency_cost_table(out_dir: Path, per_arm: dict[str, dict[str, Any]]) -> Path:
    rows = []
    for agg in per_arm.values():
        rows.append(
            [
                _esc(agg["label"]),
                str(agg["mean_node_executions"]),
                _num(agg["latency_p50_s"], 2),
                _num(agg["latency_p95_s"], 2),
                f"{agg['mean_cost_usd']:.5f}",
            ]
        )
    return _write(
        out_dir,
        "tab_latency_cost.tex",
        _table(
            "End-to-end run latency and metered LLM cost per analysis by arm.",
            "tab:latency_cost",
            "lcccc",
            ["Arm", "Nodes", "p50 (s)", "p95 (s)", "Cost (USD/run)"],
            rows,
        ),
    )


def write_llm_tier_table(out_dir: Path) -> Path:
    """Cost-tier routing table, read straight from the shipped configuration."""
    rows = []
    for tier in ("fast", "standard", "premium"):
        nodes = [n for n, t in TIER_NODE_DEFAULTS.items() if t == tier]
        primary_provider, primary_model = TIER_ROUTES[tier][0]
        # Escape the provider names, then join with a math arrow that must NOT be escaped.
        fallbacks = " $\\rightarrow$ ".join(_esc(p) for p, _ in TIER_ROUTES[tier][1:])
        in_rate, out_rate = MODEL_COSTS.get(primary_model, MODEL_COSTS["default"])
        rows.append(
            [
                _esc(tier),
                str(len(nodes)),
                _esc(f"{primary_provider}/{primary_model}"),
                fallbacks,
                f"{in_rate:.3f}/{out_rate:.3f}",
            ]
        )
    return _write(
        out_dir,
        "tab_llm_tiers.tex",
        _table(
            "LLM cost-tier routing. Each tier falls back down an ordered provider list "
            "when an API key is absent; rates are USD per 1M input/output tokens.",
            "tab:llm_tiers",
            "lclcc",
            ["Tier", "Nodes", "Primary route", "Fallbacks", "USD/1M in/out"],
            rows,
        ),
    )


def write_experiment_config_table(out_dir: Path, meta: dict[str, Any]) -> Path:
    rows = [
        ["Panel size", f"{meta['panel_size']} tickers"],
        ["Sectors covered", str(meta["sectors"])],
        ["Trade date", _esc(meta["trade_date"])],
        ["Arms", _esc(", ".join(meta["arms"]))],
        ["LLM mode", _esc(meta["llm_mode"])],
        ["Evidence source", _esc(meta["evidence_source"])],
        ["Price source", _esc(meta["price_source"])],
        ["Forward horizon", "5 trading days"],
        ["HOLD band", f"{meta['hold_band_pct']:.1f}\\%"],
        ["Debate rounds (max)", str(meta["max_debate_rounds"])],
        ["Risk rounds (max)", str(meta["max_risk_rounds"])],
        ["Runs executed", str(meta["total_runs"])],
        ["Harness commit", _esc(meta.get("git_commit", "n/a"))],
        ["Executed at (UTC)", _esc(meta["generated_at"])],
    ]
    return _write(
        out_dir,
        "tab_experiment_config.tex",
        _table(
            "Experimental configuration. Stub-mode and synthetic-source runs exercise "
            "the pipeline contract, not model quality --- see Section~\\ref{sec:limitations}.",
            "tab:experiment_config",
            "ll",
            ["Parameter", "Value"],
            rows,
        ),
    )


def write_all(
    out_dir: Path,
    per_arm: dict[str, dict[str, Any]],
    bins: list[dict[str, Any]],
    meta: dict[str, Any],
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return [
        write_experiment_config_table(out_dir, meta),
        write_provenance_table(out_dir, per_arm),
        write_calibration_table(out_dir, bins),
        write_ablation_table(out_dir, per_arm),
        write_latency_cost_table(out_dir, per_arm),
        write_llm_tier_table(out_dir),
    ]
