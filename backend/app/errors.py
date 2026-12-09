"""Typed domain errors raised by service adapters.

Adapters translate driver failures into these exceptions; one exception handler
(``app.main``) maps them to the v2 error envelope. Messages are safe to show to
clients: they never contain driver text, connection details or secrets.
"""


class ServiceError(Exception):
    """Base class: ``status_code`` and ``code`` drive the HTTP mapping."""

    status_code = 502
    code = "upstream_failure"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ServiceInputError(ServiceError):
    """The request is well-formed but not acceptable for this service (422)."""

    status_code = 422
    code = "invalid_input"


class ResourceNotFoundError(ServiceError):
    """The named resource does not exist (404)."""

    status_code = 404
    code = "not_found"


class ResourceConflictError(ServiceError):
    """Already exists, not empty or in use (409)."""

    status_code = 409
    code = "conflict"


class ProtectedResourceError(ServiceError):
    """A system or Infra Hub resource that must never be modified (403)."""

    status_code = 403
    code = "protected_resource"


class ConfirmationRequiredError(ServiceError):
    """A destructive operation needs an explicit ``confirm: true`` (409)."""

    status_code = 409
    code = "confirmation_required"


class UpstreamTimeoutError(ServiceError):
    """The managed service did not answer in time (504)."""

    status_code = 504
    code = "operation_timeout"


class UpstreamError(ServiceError):
    """The managed service failed or is unreachable (502)."""

    status_code = 502
    code = "upstream_failure"
