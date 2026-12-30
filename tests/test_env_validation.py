import pytest

from src.config.env_validation import validate_environment
from src.exceptions import EnvironmentValidationError


def test_requires_partners(monkeypatch):
    """Reject an environment without configured partners."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.delenv("PARTNERS", raising=False)
    with pytest.raises(EnvironmentValidationError, match="PARTNERS"):
        validate_environment()


def test_debug_requires_order(monkeypatch):
    """Require an order filter when debug mode is active."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.delenv("DEBUG_PARTNER", raising=False)
    monkeypatch.delenv("DEBUG_PO", raising=False)
    with pytest.raises(EnvironmentValidationError, match="DEBUG_PO"):
        validate_environment()


@pytest.mark.parametrize(
    "partner,order,message",
    [
        ("acme", "../PO_1", "DEBUG_PO"),
    ],
)
def test_rejects_invalid_debug_filters(monkeypatch, partner, order, message):
    """Reject debug order filters that do not follow the PO naming convention."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme,beta")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", partner)
    monkeypatch.setenv("DEBUG_PO", order)
    with pytest.raises(EnvironmentValidationError, match=message):
        validate_environment()
