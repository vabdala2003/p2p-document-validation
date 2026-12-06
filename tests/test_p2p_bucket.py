from datetime import datetime
from unittest.mock import Mock

import pytest

from src.services import p2p_bucket


def test_get_processing_date_uses_debug_date(monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_FILE_DATE", "2026-12-05")

    result = p2p_bucket.get_processing_date()

    assert result.strftime("%Y-%m-%d") == "2026-12-05"


def test_get_processing_date_requires_debug_date(monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.delenv("DEBUG_FILE_DATE", raising=False)

    with pytest.raises(ValueError, match="DEBUG_FILE_DATE is required"):
        p2p_bucket.get_processing_date()


def test_get_processing_date_rejects_invalid_debug_date(monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_FILE_DATE", "invalid-date")

    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        p2p_bucket.get_processing_date()


def test_process_partners_names_removes_spaces():
    assert p2p_bucket.process_partners_names(" acme, beta ,gamma ") == [
        "acme",
        "beta",
        "gamma",
    ]


def test_find_ready_partners_skips_partners_with_existing_report(monkeypatch):
    storage = Mock(spec=p2p_bucket.S3Storage)
    storage.find_validation_report = lambda partner, date: {
        "ready": None,
        "already_processed": "report.pdf",
    }[partner]
    storage.find_latest_documents = lambda partner, date, document_names: {
        document_name: {"Key": f"{document_name}.pdf"}
        for document_name in document_names
    }

    monkeypatch.setattr(
        p2p_bucket,
        "get_processing_date",
        lambda: datetime(2026, 12, 5),
    )

    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.bucket_name = "bucket"
    bucket.partners_name = ["ready", "already_processed"]
    bucket.storage = storage

    assert bucket.find_partners_ready_for_validation() == ["ready"]
