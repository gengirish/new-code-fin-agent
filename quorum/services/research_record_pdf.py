"""Render a research record envelope as a printable PDF for a CCO or IC file.

The PDF is a view of the hashed JSON record, not a second source of truth: it prints the
envelope's ``content_sha256`` on every page, and the JSON export of the same run carries the
same hash. Everything in the record is user or model text, so every value is escaped.
"""

from __future__ import annotations

import html
from datetime import UTC, datetime
from typing import Any

from quorum.domain.approval import AUTOPILOT_AUTO_APPROVED
from quorum.infra.storage import DISCLAIMER_WATERMARK
from quorum.services.report_pdf import html_to_pdf

# Evidence content longer than this is cut in the PDF; the JSON record keeps the full text.
EVIDENCE_EXCERPT_CHARS = 1200

_STYLE = """
@page {
  size: letter;
  margin: 1.8cm 1.8cm 2.8cm 1.8cm;
  @frame footer {
    -pdf-frame-content: footer;
    left: 1.8cm; width: 18cm; top: 25.4cm; height: 1.8cm;
  }
}
body { font-family: Helvetica; font-size: 9.5pt; line-height: 1.35; color: #1a1a1a; }
h1 { font-size: 17pt; margin: 0 0 4pt 0; }
h2 { font-size: 12pt; margin: 14pt 0 4pt 0; border-bottom: 0.5pt solid #999; }
h3 { font-size: 10pt; margin: 8pt 0 2pt 0; }
table { width: 100%; border-collapse: collapse; margin: 2pt 0 6pt 0; }
th, td { border: 0.5pt solid #bbb; padding: 3pt; vertical-align: top; text-align: left; }
th { background-color: #eee; }
td.k { width: 28%; background-color: #f6f6f6; }
.warn { background-color: #f8d7da; border: 1pt solid #c0392b; color: #58151c; padding: 6pt; }
.muted { color: #666; }
.mono { font-family: Courier; font-size: 8.5pt; }
td.id { font-family: Courier; font-size: 7pt; }
.ev { margin: 0 0 6pt 0; padding: 3pt 0 3pt 6pt; border-left: 2pt solid #bbb; }
#footer { font-size: 7.5pt; color: #555; }
"""


def _e(value: Any) -> str:
    if value is None or value == "":
        return '<span class="muted">—</span>'
    return html.escape(str(value))


def _when(value: Any) -> str | None:
    """ISO timestamp as ``YYYY-MM-DD HH:MM UTC``; anything unparseable is shown as stored."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC)
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


def _head(*cols: tuple[str, int]) -> str:
    cells = "".join(f'<th width="{width}%">{_e(name)}</th>' for name, width in cols)
    return f"<tr>{cells}</tr>"


def _kv_table(rows: list[tuple[str, Any]]) -> str:
    body = "".join(f'<tr><td class="k">{_e(k)}</td><td>{_e(v)}</td></tr>' for k, v in rows)
    return f"<table>{body}</table>"


def _evidence_labels(evidence: list[dict[str, Any]]) -> dict[str, str]:
    return {str(item["id"]): f"E{i}" for i, item in enumerate(evidence, start=1)}


def _summary(run: dict[str, Any], decision: dict[str, Any] | None) -> str:
    cost = run.get("cost_usd")
    rows: list[tuple[str, Any]] = [
        ("Ticker", run.get("ticker")),
        ("Run ID", run.get("id")),
        ("Mode", run.get("mode")),
        ("Prompt version", run.get("prompt_version")),
        ("Started", _when(run.get("started_at"))),
        ("Completed", _when(run.get("completed_at"))),
        ("Model cost (USD)", f"{cost:.4f}" if isinstance(cost, int | float) else None),
    ]
    if decision:
        rows[1:1] = [
            ("Decision", decision.get("action")),
            ("Conviction", decision.get("conviction")),
            ("Decided at", _when(decision.get("decided_at"))),
        ]
    return _kv_table(rows)


def _decision(decision: dict[str, Any] | None) -> str:
    if not decision:
        return '<p class="muted">No decision was recorded for this run.</p>'
    return (
        f"<h3>Thesis</h3><p>{_e(decision.get('thesis_summary'))}</p>"
        f"<h3>Recorded dissent</h3><p>{_e(decision.get('dissent_summary'))}</p>"
    )


def _reviewer_label(review: dict[str, Any]) -> Any:
    if review.get("approval") == AUTOPILOT_AUTO_APPROVED:
        hours = review.get("hours_waited")
        after = f" after {hours:g} h" if isinstance(hours, (int, float)) else ""
        return f"auto-approved{after} (no human review)"
    if review.get("auto_approved"):
        return "auto-approved (stub run)"
    return review.get("reviewer_user_id")


def _reviews(reviews: list[dict[str, Any]]) -> str:
    if not reviews:
        return (
            '<p class="muted">No human review was recorded. Runs before this release did not '
            "log reviews.</p>"
        )
    head = _head(
        ("Reviewed at", 18), ("Reviewer", 34), ("Action", 9), ("Conviction", 11), ("Notes", 28)
    )
    rows = []
    for r in reviews:
        reviewer = _reviewer_label(r)
        notes = " / ".join(str(x) for x in (r.get("notes"), r.get("thesis_override")) if x)
        rows.append(
            f"<tr><td>{_e(_when(r.get('reviewed_at')))}</td><td class='id'>{_e(reviewer)}</td>"
            f"<td>{_e(r.get('action'))}</td><td>{_e(r.get('conviction'))}</td>"
            f"<td>{_e(notes)}</td></tr>"
        )
    return f'<table repeat="1">{head}{"".join(rows)}</table>'


def _claims(claims: list[dict[str, Any]], labels: dict[str, str]) -> str:
    if not claims:
        return '<p class="muted">No claims were recorded.</p>'
    head = _head(("Agent", 20), ("Stance", 10), ("Conf.", 8), ("Claim", 50), ("Evidence", 12))
    rows = []
    for c in claims:
        refs = ", ".join(labels.get(str(eid), "missing") for eid in c.get("evidence_ids") or [])
        rows.append(
            f"<tr><td>{_e(c.get('agent'))}</td><td>{_e(c.get('stance'))}</td>"
            f"<td>{_e(c.get('confidence'))}</td><td>{_e(c.get('text'))}</td>"
            f"<td>{_e(refs or 'none')}</td></tr>"
        )
    return f'<table repeat="1">{head}{"".join(rows)}</table>'


def _debate(debate: list[dict[str, Any]]) -> str:
    if not debate:
        return '<p class="muted">No debate transcript was recorded.</p>'
    parts = []
    for d in debate:
        parts.append(
            f"<h3>{_e(d.get('debate_type'))} · round {_e(d.get('round'))} · "
            f"{_e(d.get('speaker'))}</h3><p>{_e(d.get('content'))}</p>"
        )
    return "".join(parts)


def _routes(routes: dict[str, str] | None) -> str:
    if not routes:
        return (
            '<p class="muted">Model routes were not recorded for this run (runs before this '
            "release did not store them).</p>"
        )
    return _kv_table(sorted(routes.items()))


def _evidence(evidence: list[dict[str, Any]], labels: dict[str, str]) -> str:
    if not evidence:
        return '<p class="muted">No evidence is cited by this run.</p>'
    parts = []
    for item in evidence:
        content = str(item.get("content") or "")
        cut = len(content) > EVIDENCE_EXCERPT_CHARS
        excerpt = content[:EVIDENCE_EXCERPT_CHARS]
        if cut:
            excerpt += " … [cut; full text in JSON record]"
        stub = ' <strong class="muted">[STUB DATA]</strong>' if item.get("stub") else ""
        published = _e(_when(item.get("published_at")))
        retrieved = _e(_when(item.get("retrieved_at")))
        parts.append(
            f'<div class="ev"><strong>{_e(labels[str(item["id"])])}</strong> '
            f"{_e(item.get('source_type'))} · {_e(item.get('source_ref'))}{stub}<br/>"
            f'<span class="muted">URL: {_e(item.get("source_url"))} · published '
            f"{published} · retrieved {retrieved}</span><br/>"
            f"<em>Span:</em> {_e(item.get('span'))}<br/>{_e(excerpt)}</div>"
        )
    return "".join(parts)


def _integrity(envelope: dict[str, Any]) -> str:
    return _kv_table(
        [
            ("Content SHA-256", envelope.get("content_sha256")),
            ("Hash covers", "the record (claims, evidence, debate, decision, review, run)"),
            ("Schema version", envelope.get("schema_version")),
            ("Exported at", _when(envelope.get("exported_at"))),
            ("Exported by (user id)", envelope.get("exported_by")),
        ]
    ) + (
        "<p>To check this document, export the same run as JSON "
        '(<span class="mono">GET /api/v1/compliance/runs/{run_id}/research-record</span>). '
        'Its <span class="mono">content_sha256</span> matches the value above if the '
        "recorded research has not changed. Export time and exporter are outside the hash.</p>"
    )


def render_research_record_html(envelope: dict[str, Any]) -> str:
    record = envelope["record"]
    run = record.get("run") or {}
    decision = record.get("decision")
    evidence = record.get("evidence") or []
    labels = _evidence_labels(evidence)
    sha = str(envelope.get("content_sha256") or "")

    warning = run.get("mode_warning")
    banner = f'<div class="warn"><strong>{_e(warning)}</strong></div>' if warning else ""

    sections = [
        ("Summary", _summary(run, decision)),
        ("Decision and dissent", _decision(decision)),
        ("Human review", _reviews(record.get("human_review") or [])),
        ("Claims", _claims(record.get("claims") or [], labels)),
        ("Debate (counter-case)", _debate(record.get("debate") or [])),
        ("Models used, per agent", _routes(run.get("llm_routes"))),
        ("Evidence", _evidence(evidence, labels)),
        ("Record integrity", _integrity(envelope)),
        ("Disclaimer", f"<p>{_e(record.get('disclaimer'))}</p>"),
    ]
    body = "".join(f"<h2>{_e(title)}</h2>{content}" for title, content in sections)

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>Research record — {_e(run.get("ticker"))}</title>
<style>{_STYLE}</style></head>
<body>
<div id="footer">{html.escape(DISCLAIMER_WATERMARK)}. Research tooling for human review.
 Record SHA-256 <span class="mono">{html.escape(sha)}</span>
 · Page <pdf:pagenumber/> of <pdf:pagecount/></div>
<h1>Research record — {_e(run.get("ticker"))}</h1>
<p class="muted">Quorum analysis run {_e(run.get("id"))}</p>
{banner}
{body}
</body></html>"""


async def render_research_record_pdf(envelope: dict[str, Any]) -> bytes:
    return await html_to_pdf(render_research_record_html(envelope))
