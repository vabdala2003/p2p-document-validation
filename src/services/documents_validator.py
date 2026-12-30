import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal

from src.exceptions import DocumentsValidationError

_COMMA_GROUPED_AMOUNT = re.compile(r"[0-9]{1,3}(,[0-9]{3})+\.[0-9]{2}")
_DOT_GROUPED_AMOUNT = re.compile(r"[0-9]{1,3}(\.[0-9]{3})+,[0-9]{2}")
_UNGROUPED_AMOUNT = re.compile(r"[0-9]+([.,][0-9]{1,2})?")


def _parse_amount(value: str | None) -> Decimal | None:
    """Parse decimal amounts with optional thousands separators, returning None on
    invalid input.
    """
    amount = (value or "").strip()
    if _COMMA_GROUPED_AMOUNT.fullmatch(amount):
        amount = amount.replace(",", "")
    elif _DOT_GROUPED_AMOUNT.fullmatch(amount):
        amount = amount.replace(".", "")
    elif not _UNGROUPED_AMOUNT.fullmatch(amount):
        return None

    return Decimal(amount.replace(",", "."))


@dataclass
class Comparison:
    """Preserve the original document values alongside the validation outcome."""

    values: dict[str, object]
    reason: str = ""


@dataclass
class ValidationAudit:
    """Keep one order's checks isolated from concurrent validation runs."""

    order: str
    failures: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    summaries: dict[str, str] = field(default_factory=dict)
    references: dict[str, Comparison] = field(default_factory=dict)
    items: dict[str, dict[str, Comparison]] = field(default_factory=dict)

    def record(self, message: str) -> None:
        """Keep technical steps available for troubleshooting."""
        self.steps.append(message)
        logging.getLogger(__name__).info("[%s] %s", self.order, message)

    def fail(self, message: str) -> None:
        """Retain the failure for the final exception and report."""
        self.failures.append(message)
        logging.getLogger(__name__).warning("[%s] FAILED | %s", self.order, message)


def _check_match(
    audit: ValidationAudit,
    field: str,
    *,
    sku: str | None = None,
    monetary: bool = False,
    **values: object,
) -> None:
    """Record the named values when any is missing or the values disagree."""
    comparison = Comparison(values)
    if sku is None:
        audit.references[field] = comparison
    else:
        audit.items.setdefault(sku, {})[field] = comparison
        field = f"{sku} {field}"
    details = ", ".join(f"{name}={value!r}" for name, value in values.items())
    if monetary:
        values = {name: _parse_amount(str(value)) for name, value in values.items()}
    if any(value in (None, "") for value in values.values()):
        comparison.reason = "missing or invalid value"
    elif len(set(values.values())) != 1:
        comparison.reason = "values differ"
    if comparison.reason:
        message = f"{field}: {comparison.reason} | {details}"
        label = field.removeprefix(f"{sku} ") if sku is not None else field
        label = label.replace("_", " ").capitalize().replace(" id", " ID")
        prefix = f"{sku}  /  " if sku is not None else ""
        audit.summaries[message] = f"{prefix}{label}: {comparison.reason}."
        audit.fail(message)
    else:
        audit.record(f"Matched {field} | {details}")


def _index_items_by_sku(
    document_name: str, document: dict, audit: ValidationAudit
) -> dict[str, dict]:
    """Keep the first line per SKU and report missing items, blank codes and
    duplicates.
    """
    items = document.get("items")
    if not items:
        audit.fail(f"{document_name}: missing items")
        return {}

    items_by_sku = {}
    for line_number, item in enumerate(items, start=1):
        sku = (item.get("sku") or "").strip()
        if not sku:
            audit.fail(f"{document_name}: missing SKU on line {line_number}")
        elif sku in items_by_sku:
            audit.fail(f"{document_name}: duplicate SKU {sku}")
        else:
            items_by_sku[sku] = item
    audit.record(f"{document_name} | indexed SKUs: {list(items_by_sku)}")
    return items_by_sku


@dataclass
class DocumentsValidator:
    grn: dict
    po: dict
    si: dict

    def validate(self, audit: ValidationAudit | None = None) -> None:
        """Check all three documents and raise one error containing the collected
        mismatches.
        """
        if audit is None:
            audit = ValidationAudit(self.po.get("purchase_order_id") or "Unknown PO")
        audit.record("Checking order, supplier and invoice references")
        self._validate_references(audit)
        audit.record("Checking PO and SI currency and totals")
        self._validate_currency_and_total(audit)
        audit.record("Matching PO, GRN and SI items by SKU")
        self._validate_items(audit)

        if audit.failures:
            raise DocumentsValidationError(audit.failures)

    def _validate_references(self, audit: ValidationAudit) -> None:
        """Match order and supplier IDs across documents and verify the receipt's
        invoice ID.
        """
        for field_name in ("purchase_order_id", "supplier_id"):
            _check_match(
                audit,
                field_name,
                PO=(self.po.get(field_name) or "").strip(),
                GRN=(self.grn.get(field_name) or "").strip(),
                SI=(self.si.get(field_name) or "").strip(),
            )
        _check_match(
            audit,
            "invoice_id",
            GRN=self.grn.get("invoice_id"),
            SI=self.si.get("invoice_id"),
        )

    def _validate_currency_and_total(self, audit: ValidationAudit) -> None:
        """Compare the order currency and total with the invoice currency and amount
        due.
        """
        _check_match(
            audit, "currency", PO=self.po.get("currency"), SI=self.si.get("currency")
        )
        _check_match(
            audit,
            "total",
            monetary=True,
            PO=self.po.get("order_total"),
            SI=self.si.get("total_due"),
        )

    def _validate_items(self, audit: ValidationAudit) -> None:
        """Join lines by SKU and report missing documents before comparing shared
        items.
        """
        ordered = _index_items_by_sku("PO", self.po, audit)
        received = _index_items_by_sku("GRN", self.grn, audit)
        invoiced = _index_items_by_sku("SI", self.si, audit)
        documents = {"PO": ordered, "GRN": received, "SI": invoiced}
        all_skus = ordered.keys() | received.keys() | invoiced.keys()

        for sku in sorted(all_skus):
            missing = [name for name, items in documents.items() if sku not in items]
            if missing:
                audit.fail(f"{sku}: missing from {', '.join(missing)}")
                continue

            _validate_quantities(audit, sku, ordered[sku], received[sku], invoiced[sku])
            _validate_prices(audit, sku, ordered[sku], invoiced[sku])


def _validate_quantities(
    audit: ValidationAudit, sku: str, ordered: dict, received: dict, invoiced: dict
) -> None:
    """Require full receipt, acceptance and invoicing of the ordered quantity with zero
    rejects.
    """
    _check_match(
        audit,
        "quantity",
        sku=sku,
        PO_ordered=ordered.get("ordered_quantity"),
        GRN_ordered=received.get("ordered_quantity"),
        GRN_received=received.get("received_quantity"),
        GRN_accepted=received.get("accepted_quantity"),
        SI_invoiced=invoiced.get("invoiced_quantity"),
    )
    rejected = received.get("rejected_quantity")
    audit.items[sku]["rejected"] = Comparison(
        {"GRN": rejected}, "expected zero" if rejected != 0 else ""
    )
    if rejected != 0:
        audit.fail(f"{sku} rejected_quantity: GRN={rejected}, expected 0")
    else:
        audit.record(f"{sku} GRN rejected_quantity matches expected 0")


def _validate_prices(
    audit: ValidationAudit, sku: str, ordered: dict, invoiced: dict
) -> None:
    """Compare unit prices and line totals after normalizing decimal separators."""
    for field_name in ("unit_price", "line_total"):
        _check_match(
            audit,
            field_name,
            sku=sku,
            monetary=True,
            PO=ordered.get(field_name),
            SI=invoiced.get(field_name),
        )
