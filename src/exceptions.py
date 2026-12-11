class EnvironmentValidationError(RuntimeError):
    """Raised when one or more required environment variables are missing."""


class IntegrationError(Exception):
    """Base exception for errors communicating with external services."""


class AWSConnectionError(IntegrationError):
    """Raised when the application cannot connect to AWS."""


class P2PBucketError(IntegrationError):
    """Raised when the P2P bucket cannot be prepared or inspected."""


class ProcessorError(Exception):
    """Raised when document processing cannot proceed."""
