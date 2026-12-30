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


class DocumentsValidationError(Exception):
    """All mismatches found in a single purchase order."""

    def __init__(self, issues: list[str]):
        """Keep each mismatch for reporting and combine them into one error message."""
        self.issues = tuple(issues)
        super().__init__("; ".join(issues))
