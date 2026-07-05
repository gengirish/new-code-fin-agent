from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    ANALYST = "analyst"
    VIEWER = "viewer"


class AlertType(StrEnum):
    THESIS_CHANGED = "thesis_changed"
