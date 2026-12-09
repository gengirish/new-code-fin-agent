from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthContext:
    # None for an API key that has no creating user (the key itself is the actor).
    user_id: UUID | None
    org_id: UUID
    role: str
    email: str
    # None = unrestricted (Clerk users). A set = API-key auth, limited to these scopes.
    scopes: frozenset[str] | None = None
    api_key_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class OrgContext:
    org_id: UUID
    user_id: UUID | None
    role: str
    scopes: frozenset[str] | None = None
    api_key_id: UUID | None = None

    @property
    def is_api_key(self) -> bool:
        return self.api_key_id is not None
