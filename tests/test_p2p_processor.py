from unittest.mock import patch

import pytest

from src.exceptions import ProcessorError
from src.services.p2p_processor import VALID_DOCUMENTS, P2PProcessor


@pytest.fixture(autouse=True)
def disable_debug_by_default(monkeypatch):
    """Disable debug filtering unless a processor test explicitly enables it."""
    monkeypatch.setenv("DEBUG", "false")


def test_debug_selects_only_configured_order_and_partner(tmp_path, monkeypatch):
    """Return only the local order matching both debug filters."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", "acme")
    monkeypatch.setenv("DEBUG_PO", "PO_2")
    for partner, po in [("acme", "PO_1"), ("acme", "PO_2"), ("beta", "PO_2")]:
        order = tmp_path / "partners" / partner / po
        order.mkdir(parents=True)
        for kind in VALID_DOCUMENTS:
            (order / f"{kind}.pdf").touch()
    assert P2PProcessor(tmp_path).get_orders_ready_for_validation() == [
        tmp_path / "partners" / "acme" / "PO_2"
    ]


def test_debug_requires_order(tmp_path, monkeypatch):
    """Reject local debug processing without a selected purchase order."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.delenv("DEBUG_PO", raising=False)
    with pytest.raises(ProcessorError, match="DEBUG_PO"):
        P2PProcessor(tmp_path).get_orders_ready_for_validation()


def test_debug_missing_values_warn_without_raising(tmp_path, monkeypatch, caplog):
    """Log warnings for absent debug selections without aborting discovery."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", "missing;other")
    monkeypatch.setenv("DEBUG_PO", "PO_1;PO_2")
    assert P2PProcessor(tmp_path).get_orders_ready_for_validation() == []
    assert "missing" in caplog.text
    assert "PO_2" in caplog.text


def test_processes_complete_orders_independently(tmp_path, monkeypatch):
    """Verify that each complete order receives its own validation call."""
    orders = [
        tmp_path / "partners" / "acme" / "PO_1",
        tmp_path / "partners" / "acme" / "PO_2",
    ]
    for order in orders:
        (order / "validation").mkdir(parents=True)
        for kind in VALID_DOCUMENTS:
            (order / f"{kind}.pdf").touch()
    (tmp_path / "partners" / "acme" / "PO_3" / "validation").mkdir(parents=True)
    processor = P2PProcessor(tmp_path)
    monkeypatch.setattr("builtins.breakpoint", lambda: None)

    with patch.object(processor, "validate_order") as validate_order:
        processor.process()

    assert validate_order.call_count == 2
    for order in orders:
        validate_order.assert_any_call(order)


def test_process_keeps_all_errors_when_report_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("DEBUG", "false")
    for name in ("PO_1", "PO_2"):
        order = tmp_path / "partners" / "acme" / name
        order.mkdir(parents=True)
        for kind in VALID_DOCUMENTS:
            (order / f"{kind}.pdf").touch()
    processor = P2PProcessor(tmp_path)
    with (
        patch.object(
            processor.document_extractor,
            "extract_document",
            side_effect=ValueError("OCR"),
        ),
        patch(
            "src.services.p2p_processor.write_report", side_effect=OSError("disk full")
        ),
        pytest.raises(ProcessorError, match="disk full"),
    ):
        processor.process()
    assert len(processor.audits) == 2
    for audit in processor.audits.values():
        assert sum("OCR" in issue for issue in audit.failures) == 3
        assert "disk full" in audit.failures[-1]


def test_debug_multiple_filters_skip_incomplete_and_warn_only_missing(
    tmp_path, monkeypatch, caplog
):
    """Distinguish missing debug selections from existing but incomplete orders."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", "acme;beta;missing")
    monkeypatch.setenv("DEBUG_PO", "PO_1;PO_2;PO_9")
    for partner, po in [("acme", "PO_1"), ("beta", "PO_2")]:
        order = tmp_path / "partners" / partner / po
        order.mkdir(parents=True)
        for kind in VALID_DOCUMENTS:
            (order / f"{kind}.pdf").touch()
    (tmp_path / "partners" / "acme" / "PO_2").mkdir()

    assert P2PProcessor(tmp_path).get_orders_ready_for_validation() == [
        tmp_path / "partners" / "acme" / "PO_1",
        tmp_path / "partners" / "beta" / "PO_2",
    ]
    assert "missing" in caplog.text
    assert "PO_9" in caplog.text
    assert "Debug order PO_2" not in caplog.text


def test_skips_processed_order_and_reports_empty_workspace(tmp_path):
    """Exclude orders with reports and signal when no ready orders remain."""
    order = tmp_path / "partners" / "acme" / "PO_1"
    (order / "validation").mkdir(parents=True)
    for kind in VALID_DOCUMENTS:
        (order / f"{kind}.pdf").touch()
    (order / "validation" / "p2p_validation_report_1.pdf").touch()
    with pytest.raises(ProcessorError, match="No orders"):
        P2PProcessor(tmp_path).get_orders_ready_for_validation()


def test_duplicate_documents_report_names(tmp_path):
    """Include both conflicting filenames in the duplicate document error."""
    order = tmp_path / "partners" / "acme" / "PO_1"
    order.mkdir(parents=True)
    for name in ("purchase_order_1.pdf", "purchase_order_2.pdf"):
        (order / name).touch()
    with pytest.raises(
        ProcessorError, match="purchase_order_1.pdf.*purchase_order_2.pdf"
    ):
        P2PProcessor(tmp_path)._get_document_path_of_partner("purchase_order", order)
