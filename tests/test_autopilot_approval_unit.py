"""QA D9 (a): auto-approval labels, timing and permission rules. No database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from quorum.api.v1.analysis import _approval_fields
from quorum.domain.approval import (
    AUTOPILOT_AUTO_APPROVED,
    AUTOPILOT_SOURCE,
    STUB_AUTO_APPROVED,
    approval_label,
    auto_approve_due_at,
    autopilot_approval,
    check_auto_finalize_allowed,
    hours_waited,
    stub_approval,
)
from quorum.domain.errors import PermissionDeniedError
from quorum.domain.track_record import FINALIZATION_SOURCE as TRACK_RECORD_AUTO
from quorum.services.analysis_hitl import HumanResumeInput, build_human_final_decision
from quorum.services.report_service import _approval_banner
from quorum.services.research_record_pdf import _reviewer_label

NOW = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)


def test_due_time_is_window_after_review_request() -> None:
    requested = NOW - timedelta(hours=3)
    assert auto_approve_due_at(requested, 24) == requested + timedelta(hours=24)
    assert auto_approve_due_at(None, 24) is None
    assert auto_approve_due_at(requested, 0) is None


def test_hours_waited_rounds_to_one_decimal() -> None:
    assert hours_waited(NOW - timedelta(hours=25, minutes=20), NOW) == 25.3
    assert hours_waited(None, NOW) is None


def test_labels_never_claim_a_human_approved() -> None:
    auto = approval_label(autopilot_approval(hours=25.3, window_hours=24, now=NOW))
    assert auto is not None
    assert "after 25.3 h" in auto
    assert "no human" in auto
    stub = approval_label(stub_approval(NOW))
    assert stub is not None and "stub" in stub
    assert approval_label(None) is None
    assert approval_label({"kind": "something_else"}) is None


def test_stub_auto_resume_dissent_is_not_a_human_override() -> None:
    resume = HumanResumeInput(action="hold", conviction=0.5)
    decision = build_human_final_decision(resume, {"stub_mode": True}, auto_approved=True)
    assert "Human-in-the-loop" not in decision.dissent_summary
    assert "no human review" in decision.dissent_summary
    human = build_human_final_decision(resume, {"stub_mode": True})
    assert "Reviewer" in human.dissent_summary
    assert "no human review" not in human.dissent_summary


def _check(source: str, *, run_org=None, run_source=AUTOPILOT_SOURCE, tr_org=None, org=None):
    org = org or uuid4()
    check_auto_finalize_allowed(
        source,
        org_id=org,
        run_id=uuid4(),
        run_org_id=org if run_org is None else run_org,
        run_source=run_source,
        track_record_org_id=tr_org,
    )


def test_autopilot_approval_allowed_only_for_autopilot_runs() -> None:
    _check(AUTOPILOT_AUTO_APPROVED)
    for other in ("api", "track_record", None):
        with pytest.raises(PermissionDeniedError):
            _check(AUTOPILOT_AUTO_APPROVED, run_source=other)


def test_auto_finalize_rejects_other_orgs_and_unknown_sources() -> None:
    with pytest.raises(ValueError):
        _check(AUTOPILOT_AUTO_APPROVED, run_org=uuid4())
    with pytest.raises(ValueError):
        _check(STUB_AUTO_APPROVED)
    org = uuid4()
    _check(TRACK_RECORD_AUTO, org=org, tr_org=str(org), run_source="track_record")
    with pytest.raises(PermissionDeniedError):
        _check(TRACK_RECORD_AUTO, org=org, tr_org=str(uuid4()))


def test_research_record_reviewer_label() -> None:
    auto = _reviewer_label(
        {"approval": AUTOPILOT_AUTO_APPROVED, "hours_waited": 24.5, "auto_approved": True}
    )
    assert auto == "auto-approved after 24.5 h (no human review)"
    assert _reviewer_label({"auto_approved": True}) == "auto-approved (stub run)"
    assert _reviewer_label({"auto_approved": False, "reviewer_user_id": "u1"}) == "u1"


def test_report_banner_only_for_machine_approvals() -> None:
    run = SimpleNamespace(
        config={"approval": autopilot_approval(hours=26, window_hours=24, now=NOW)}
    )
    banner = _approval_banner(run)  # type: ignore[arg-type]
    assert "AUTO-APPROVED" in banner and "after 26 h" in banner
    assert _approval_banner(SimpleNamespace(config={})) == ""  # type: ignore[arg-type]


def test_run_response_exposes_due_time_and_approval() -> None:
    requested = NOW - timedelta(hours=2)
    waiting = SimpleNamespace(
        source=AUTOPILOT_SOURCE,
        status="awaiting_review",
        review_requested_at=requested,
        config={},
    )
    fields = _approval_fields(waiting)
    assert fields["auto_approve_at"] == requested + timedelta(hours=24)
    assert fields["approval"] is None

    manual = SimpleNamespace(
        source="api", status="awaiting_review", review_requested_at=requested, config={}
    )
    assert _approval_fields(manual)["auto_approve_at"] is None

    done = SimpleNamespace(
        source=AUTOPILOT_SOURCE,
        status="completed",
        review_requested_at=requested,
        config={"approval": autopilot_approval(hours=24.1, window_hours=24, now=NOW)},
    )
    fields = _approval_fields(done)
    assert fields["auto_approve_at"] is None
    assert fields["approval"].kind == AUTOPILOT_AUTO_APPROVED
    assert fields["approval"].hours_waited == 24.1
