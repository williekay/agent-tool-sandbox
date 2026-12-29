"""Typed errors. Blocked tool calls are data (ToolResult), not exceptions;
these cover configuration and caller mistakes at the service/API layer."""


class SandboxError(Exception):
    """Base error; ``status`` maps to an HTTP status in the API layer."""
    status = 500
    code = "sandbox_error"


class ValidationError(SandboxError):
    status = 400
    code = "validation_error"


class NotFoundError(SandboxError):
    status = 404
    code = "not_found"


class ConfigError(SandboxError):
    status = 500
    code = "config_error"
