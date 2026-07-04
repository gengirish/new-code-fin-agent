from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthContext:
    user_id: UUID
    org_id: UUID
    role: str
    email: str


@dataclass(frozen=True, slots=True)
class OrgContext:
    org_id: UUID
    user_id: UUID
    role: str
