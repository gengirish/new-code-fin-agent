from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    ANALYST = "analyst"
    VIEWER = "viewer"


class AlertType(StrEnum):
    THESIS_CHANGED = "thesis_changed"


class AuditAction(StrEnum):
    """Append-only audit log action types."""

    ANALYSIS_RUN_CREATED = "analysis_run_created"
    DECISION_FINALIZED = "decision_finalized"
    HITL_REVIEW_SUBMITTED = "hitl_review_submitted"
    RESEARCH_RECORD_EXPORTED = "research_record_exported"
    REPORT_GENERATED = "report_generated"
    REPORT_SHARED = "report_shared"
    API_KEY_CREATED = "api_key_created"
    API_KEY_REVOKED = "api_key_revoked"
    DATA_EXPORT = "data_export"
    DATA_DELETION_REQUESTED = "data_deletion_requested"
    MEMBER_ROLE_CHANGED = "member_role_changed"
    OUTCOMES_RECOMPUTED = "outcomes_recomputed"
    DOCUMENT_UPLOADED = "document_uploaded"
    DOCUMENT_DELETED = "document_deleted"
    DATA_CONNECTION_CONNECTED = "data_connection_connected"
    DATA_CONNECTION_DISCONNECTED = "data_connection_disconnected"
    DATA_CONNECTION_TESTED = "data_connection_tested"
    MCP_TOOL_CALLED = "mcp_tool_called"


class AuditResourceType(StrEnum):
    ANALYSIS_RUN = "analysis_run"
    DECISION = "decision"
    REPORT = "report"
    API_KEY = "api_key"
    ORGANIZATION = "organization"
    MEMBERSHIP = "membership"
    DOCUMENT = "document"
    DATA_CONNECTION = "data_connection"
