import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.config.debug import debug_enabled, debug_values
from src.exceptions import DocumentsValidationError, ProcessorError
from src.models.documents import DocumentKind
from src.services.document_extractor import DocumentExtractor
from src.services.documents_validator import DocumentsValidator, ValidationAudit
from src.services.validation_report import is_validation_report, write_report

logger = logging.getLogger(__name__)
VALID_DOCUMENTS: tuple[DocumentKind, ...] = (
    "goods_receipt_note",
    "purchase_order",
    "supplier_invoice",
)


def _is_order_directory(path: Path) -> bool:
    """Recognize local order directories named PO_ followed by digits."""
    return path.is_dir() and path.name.startswith("PO_") and path.name[3:].isdigit()


def _is_order_ready(order: Path) -> bool:
    """Require all three document prefixes and exclude orders with a PDF report."""
    documents = [path.name.lower() for path in order.iterdir() if path.is_file()]
    validation = order / "validation"
    if validation.is_dir() and any(
        path.is_file() and is_validation_report(path.name)
        for path in validation.iterdir()
    ):
        return False
    return all(
        any(name.startswith(kind) for name in documents) for kind in VALID_DOCUMENTS
    )


class P2PProcessor:
    def __init__(self, workspace: Path | str = "validation_workspace"):
        """Set the workspace root and share one document extractor across orders."""
        self.workspace = Path(workspace)
        self.document_extractor = DocumentExtractor()
        self.audits: dict[Path, ValidationAudit] = {}

    def process(self):
        """Process up to five orders concurrently and propagate worker exceptions."""
        orders = self.get_orders_ready_for_validation()

        self.audits = {
            order: ValidationAudit("/".join(order.parts[-2:])) for order in orders
        }
        if not orders:
            return

        with ThreadPoolExecutor(max_workers=min(len(orders), 5)) as executor:
            futures = [executor.submit(self.validate_order, order) for order in orders]
            first_error = None
            for order, future in zip(orders, futures, strict=True):
                try:
                    future.result()
                except Exception as error:
                    self.audits[order].fail(f"{type(error).__name__}: {error}")
                    if first_error is None:
                        first_error = error
            if first_error is not None:
                raise first_error

    def get_orders_ready_for_validation(self) -> list[Path]:
        """Apply debug filters and report an empty queue as an error outside debug
        mode.
        """
        debug = debug_enabled()
        debug_partners = set(debug_values("DEBUG_PARTNER"))
        debug_orders = set(debug_values("DEBUG_PO"))
        if debug and not debug_orders:
            raise ProcessorError("DEBUG_PO is required when DEBUG=true")

        orders, found_partners, found_orders = self._find_orders(
            debug_partners, debug_orders
        )
        if debug:
            self._warn_missing_debug_values(
                debug_partners - found_partners, debug_orders - found_orders
            )
        if not orders and not debug:
            raise ProcessorError("No orders are ready for validation")
        logger.info("Found %d order(s) ready for validation", len(orders))
        return orders

    def _find_orders(
        self, selected_partners: set[str], selected_orders: set[str]
    ) -> tuple[list[Path], set[str], set[str]]:
        """Collect ready paths and track which selected partners and orders exist
        locally.
        """
        partners = self.workspace / "partners"
        orders = []
        found_partners = set()
        found_orders = set()
        if partners.is_dir():
            for partner in sorted(partners.iterdir()):
                if not partner.is_dir():
                    continue
                if selected_partners and partner.name not in selected_partners:
                    continue
                found_partners.add(partner.name)
                for order in sorted(partner.iterdir()):
                    if not _is_order_directory(order):
                        continue
                    if selected_orders and order.name not in selected_orders:
                        continue
                    found_orders.add(order.name)
                    if _is_order_ready(order):
                        orders.append(order)
        return orders, found_partners, found_orders

    @staticmethod
    def _warn_missing_debug_values(partners: set[str], orders: set[str]) -> None:
        """Log each requested partner or order absent from the local workspace."""
        for name in sorted(partners):
            logger.warning("Debug partner %s was not found in the workspace", name)
        for name in sorted(orders):
            logger.warning("Debug order %s was not found in the workspace", name)

    def _get_document_path_of_partner(self, document_type: str, order: Path) -> Path:
        """Resolve a unique document by filename prefix and report missing or duplicate
        files.
        """
        matches = (
            sorted(
                path
                for path in order.iterdir()
                if path.is_file()
                and path.name.lower().startswith(document_type.lower())
            )
            if order.is_dir()
            else []
        )
        if not matches:
            raise ProcessorError(f"No {document_type} document found in {order}")
        if len(matches) > 1:
            names = ", ".join(path.name for path in matches)
            raise ProcessorError(
                f"Multiple {document_type} documents found in {order}: {names}"
            )
        return matches[0]

    def validate_order(self, order: Path) -> bool:
        """Record each document failure and publish one report for this order."""
        audit = self.audits.get(order) or ValidationAudit("/".join(order.parts[-2:]))
        audit.record("Locating required documents")
        paths = {}
        contents = {}
        for kind in VALID_DOCUMENTS:
            try:
                paths[kind] = self._get_document_path_of_partner(kind, order)
                audit.files[kind] = paths[kind].name
                audit.record(f"{kind}: {paths[kind].name}")
            except Exception as error:
                audit.fail(f"Locating {kind}: {type(error).__name__}: {error}")

        if not audit.failures:
            for kind, path in paths.items():
                audit.record(f"Extracting {kind} from {path.name}")
                try:
                    contents[kind] = self.document_extractor.extract_document(
                        kind, path
                    )
                except Exception as error:
                    logger.exception("[%s] Extraction failed: %s", audit.order, path)
                    audit.fail(
                        f"Extracting {kind} ({path.name}): {type(error).__name__}: {error}"
                    )

        if audit.failures:
            audit.record(
                "Three-way match skipped because required inputs are unavailable"
            )
        else:
            try:
                DocumentsValidator(
                    contents["goods_receipt_note"],
                    contents["purchase_order"],
                    contents["supplier_invoice"],
                ).validate(audit)
            except DocumentsValidationError as error:
                for issue in error.issues:
                    if issue not in audit.failures:
                        audit.fail(issue)
            except Exception as error:
                logger.exception("[%s] Three-way match failed", audit.order)
                audit.fail(f"Three-way match: {type(error).__name__}: {error}")

        try:
            report = write_report(order, audit)
        except Exception as error:
            logger.exception("[%s] Could not write report", audit.order)
            raise ProcessorError(
                f"Cannot write validation report for {audit.order}: {error}"
            ) from error
        logger.info("[%s] Report saved to %s", audit.order, report)
        return not audit.failures
