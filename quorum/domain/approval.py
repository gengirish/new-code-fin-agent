"""How a run's portfolio-manager decision was approved (QA D9, option a).

Autopilot runs pause for human review like every other run. If nobody reviews one within
the configured window (``AUTOPILOT_AUTO_APPROVE_HOURS``, default 24 h), an hourly sweep lets
the real PM node decide and stamps the decision as machine-approved. Nothing here claims a
human approved it: the decision, the audit row, the run page, reports and the research
record all say "auto-approved".
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from quorum.domain.errors import PermissionDeniedError
from quorum.domain.track_record import FINALIZATION_SOURCE as TRACK_RECORD_AUTO

# analysis_runs.source for runs the nightly watchlist cron starts.
AUTOPILOT_SOURCE = "watchlist_autopilot"

# decisions.finalization_source values for decisions no human approved.
AUTOPILOT_AUTO_APPROVED = "autopilot_auto_approved"
STUB_AUTO_APPROVED = "stub_auto_approved"

# Kept out of the org's calibration and reported as their own cohort. The track-record
# org's "track_record_auto" decisions are deliberately not here: that org exists to
# measure unreviewed PM output, so they are its calibration.
MACHINE_APPROVED_SOURCES = frozenset({AUTOPILOT_AUTO_APPROVED, STUB_AUTO_APPROVED})

DEFAULT_AUTO_APPROVE_HOURS = 24.0

STUB_AUTO_APPROVED_DISSENT = "Auto-approved in stub mode; no human review."


def auto_approve_due_at(review_requested_at: datetime | None, hours: float) -> datetime | None:
    """When an autopilot run waiting since ``review_requested_at`` becomes due; None if never."""
    if review_requested_at is None or hours <= 0:
        return None
    return review_requested_at + timedelta(hours=hours)


def hours_waited(review_requested_at: datetime | None, now: datetime) -> float | None:
    if review_requested_at is None:
        return None
    return round((now - review_requested_at).total_seconds() / 3600, 1)


def autopilot_approval(*, hours: float | None, window_hours: float, now: datetime) -> dict:
    """The ``approval`` block merged into ``analysis_runs.config`` on auto-approval."""
    return {
        "kind": AUTOPILOT_AUTO_APPROVED,
        "hours_waited": hours,
        "window_hours": window_hours,
        "approved_at": now.isoformat(),
    }


def stub_approval(now: datetime) -> dict:
    return {"kind": STUB_AUTO_APPROVED, "approved_at": now.isoformat()}


def approval_label(approval: dict[str, Any] | None) -> str | None:
    """One-line label for reports and the research record; None when a human approved."""
    if not approval:
        return None
    kind = approval.get("kind")
    if kind == AUTOPILOT_AUTO_APPROVED:
        hours = approval.get("hours_waited")
        after = f" after {hours:g} h" if isinstance(hours, (int, float)) else ""
        return f"Auto-approved{after} — no human reviewed this decision"
    if kind == STUB_AUTO_APPROVED:
        return "Auto-approved (stub run) — no human reviewed this decision"
    return None


def check_auto_finalize_allowed(
    finalization_source: str,
    *,
    org_id: UUID,
    run_id: UUID,
    run_org_id: UUID | None,
    run_source: str | None,
    track_record_org_id: str | None,
) -> None:
    """Who may finalise a run without a human. Raises; returns None when allowed."""
    if finalization_source == TRACK_RECORD_AUTO:
        if not track_record_org_id or str(org_id) != track_record_org_id.strip():
            msg = "Auto-finalize is only permitted in the track-record organization"
            raise PermissionDeniedError(msg)
    elif finalization_source != AUTOPILOT_AUTO_APPROVED:
        msg = f"Unknown auto-finalization source {finalization_source!r}"
        raise ValueError(msg)
    if run_org_id is None or run_org_id != org_id:
        msg = f"Analysis run {run_id} not found for org {org_id}"
        raise ValueError(msg)
    if finalization_source == AUTOPILOT_AUTO_APPROVED and run_source != AUTOPILOT_SOURCE:
        msg = "Auto-approval is only permitted for watchlist autopilot runs"
        raise PermissionDeniedError(msg)
