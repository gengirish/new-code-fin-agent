"""Framework-free domain errors.

Services raise these instead of HTTP exceptions so they stay usable outside a
request (workers, scripts, tests). The API layer maps each class to a status
code in one place — see the exception handler registered in ``quorum.main``.
"""


class QuorumError(Exception):
    """Base for errors whose ``detail`` is safe to return to the client."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class AuthenticationError(QuorumError):
    """The caller could not be identified (missing, invalid, or expired credentials)."""


class PermissionDeniedError(QuorumError):
    """The caller is identified but not allowed to perform this action."""


class NotFoundError(QuorumError):
    """The requested resource does not exist in the caller's organization."""


class ConflictError(QuorumError):
    """The resource exists but is not in a state that allows this action."""


class ConfigurationError(QuorumError):
    """Required server-side configuration is missing or invalid."""


class ServiceUnavailableError(QuorumError):
    """A required integration is not enabled on this deployment."""


class InvalidInputError(QuorumError):
    """The request is well-formed but its content is not acceptable (e.g. empty file)."""


class PayloadTooLargeError(QuorumError):
    """An upload exceeds the configured size limit."""


class UnsupportedMediaTypeError(QuorumError):
    """An upload's file type is not on the allowlist."""


class BadRequestError(QuorumError):
    """The request is well-formed but cannot be accepted (e.g. a vendor rejected credentials)."""


class ValidationFailedError(QuorumError):
    """The request was well-formed but its values are not acceptable."""
