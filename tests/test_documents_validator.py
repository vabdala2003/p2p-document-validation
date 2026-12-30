import logging
from unittest.mock import patch

import pytest
from pypdf import PdfReader

from src.exceptions import DocumentsValidationError
from src.services.documents_validator import DocumentsValidator
from src.services.p2p_processor import VALID_DOCUMENTS, P2PProcessor, _is_order_ready


@pytest.fixture
def validator():
    """Build matching documents with different decimal conventions for the same total."""
    header = dict(purchase_order_id="PO1", supplier_id="SUP1")
    price = dict(unit_price="500.00", line_total="1,000.00")
    po = dict(
        **header,
        currency="USD",
        order_total="1,000.00",
        items=[dict(sku="A", ordered_quantity=2, **price)],
    )
    si = dict(
        **header,
        invoice_id="I1",
        currency="USD",
        total_due="1.000,00",
        items=[dict(sku="A", invoiced_quantity=2, **price)],
    )
    grn = dict(
        **header,
        invoice_id="I1",
        items=[
            dict(
                sku="A",
                ordered_quantity=2,
                received_quantity=2,
                accepted_quantity=2,
                rejected_quantity=0,
            )
        ],
    )
    return DocumentsValidator(grn, po, si)


def test_matching_documents(validator):
    """Verify that equivalent monetary formats pass the three-way match."""
    validator.validate()


@pytest.mark.parametrize("case", ["successful", "mismatch", "extraction"])
def test_order_report(tmp_path, validator, case, caplog):
    """Verify the published PDF, per-order logs and completed-order detection."""
    order = tmp_path / "partners" / "aarons" / "PO_1"
    order.mkdir(parents=True)
    for kind in VALID_DOCUMENTS:
        (order / f"{kind}.pdf").touch()
    processor = P2PProcessor(tmp_path)
    inputs = [validator.grn, validator.po, validator.si]
    if case == "mismatch":
        validator.si.update(currency="EUR", total_due="950.00")
    if case == "extraction":
        inputs[0] = RuntimeError("OCR <failed> & stopped")
    caplog.set_level(logging.INFO)
    with patch.object(
        processor.document_extractor, "extract_document", side_effect=inputs
    ):
        assert processor.validate_order(order) is (case == "successful")
    status = "successful" if case == "successful" else "failed"
    report = order / "validation" / f"validation_{status}.pdf"
    text = " ".join(page.extract_text() for page in PdfReader(report).pages)
    assert not _is_order_ready(order)
    for output in (text, caplog.text):
        assert "aarons/PO_1" in output
        assert "goods_receipt_note.pdf" in output
        if case == "extraction":
            assert "OCR <failed> & stopped" in output
        elif case == "mismatch":
            assert "values differ" in output
            assert "SI='EUR'" in caplog.text
            assert "EUR" in text
            assert "950.00" in output
        else:
            assert "Matched A unit_price" in caplog.text
            assert "Unit price" in text
            assert "500.00" in text
            assert "Extracting" not in text


def test_reports_all_mismatches(validator):
    """Check that one error includes supplier, quantity, rejection and price issues."""
    validator.grn["items"][0].update(accepted_quantity=1, rejected_quantity=1)
    validator.si["items"][0]["unit_price"] = "501"
    validator.si["supplier_id"] = None
    with pytest.raises(DocumentsValidationError) as error:
        validator.validate()
    assert len(error.value.issues) == 4
    for field in ("supplier_id", "A quantity", "A rejected_quantity", "A unit_price"):
        assert field in str(error.value)


def test_missing_and_duplicate_items(validator):
    """Report a duplicate invoice SKU even when receipt items are missing."""
    validator.si["items"] *= 2
    validator.grn["items"] = None
    with pytest.raises(DocumentsValidationError) as error:
        validator.validate()
    assert "SI: duplicate SKU A" in error.value.issues
    assert "A: missing from GRN" in error.value.issues


def test_matches_items_by_sku_in_any_order(validator):
    """Match quantities by SKU when invoice lines appear in reverse order."""
    for document in (validator.po, validator.grn, validator.si):
        items = document["items"]
        items.append({**items[0], "sku": "B"})
    validator.po["items"][1]["ordered_quantity"] = 3
    validator.grn["items"][1].update(
        ordered_quantity=3, received_quantity=3, accepted_quantity=3
    )
    validator.si["items"][1]["invoiced_quantity"] = 3
    validator.si["items"].reverse()
    validator.validate()


@pytest.mark.parametrize("amount", [None, "", "1,00.00", "1000.001"])
def test_invalid_totals_cannot_match_even_when_identical(validator, amount):
    """Reject malformed or missing amounts even when both documents agree."""
    validator.po["order_total"] = validator.si["total_due"] = amount
    with pytest.raises(DocumentsValidationError, match="total"):
        validator.validate()


def test_revalidation_discards_previous_issues(validator):
    """Verify that correcting the currency clears the previous validation failure."""
    validator.si["currency"] = "EUR"
    with pytest.raises(DocumentsValidationError, match="currency"):
        validator.validate()
    validator.si["currency"] = "USD"
    validator.validate()
