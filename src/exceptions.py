
class IntegrationError(Exception):
    """Base exception for errors communicating with external services."""


class AWSConnectionError(IntegrationError):
    """Raised when the application cannot connect to AWS."""


class EnvironmentValidationError(RuntimeError):
    """Raised when one or more required environment variables are missing."""
