import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.config.debug import debug_enabled, debug_values
from src.exceptions import ProcessorError
from src.models.documents import DocumentKind, OrderDocuments
from src.services.document_extractor import DocumentExtractor

logger = logging.getLogger(__name__)
VALID_DOCUMENTS: tuple[DocumentKind, ...] = (
    "goods_receipt_note",
    "purchase_order",
    "supplier_invoice",
)


def _is_order_directory(path: Path) -> bool:
    return path.is_dir() and path.name.startswith("PO_") and path.name[3:].isdigit()


def _is_order_ready(order: Path) -> bool:
    documents = [path.name.lower() for path in order.iterdir() if path.is_file()]
    validation = order / "validation"
    if validation.is_dir() and any(
        path.is_file()
        and path.name.startswith("p2p_validation_report_")
        and path.suffix.lower() == ".pdf"
        for path in validation.iterdir()
    ):
        return False
    return all(
        any(name.startswith(kind) for name in documents) for kind in VALID_DOCUMENTS
    )


class P2PProcessor:
    def __init__(self, workspace: Path | str = "validation_workspace"):
        self.workspace = Path(workspace)
        self.document_extractor = DocumentExtractor()

    def process(self):
        orders = self.get_orders_ready_for_validation()

        if not orders:
            return

        with ThreadPoolExecutor(max_workers=min(len(orders), 5)) as executor:
            futures = [executor.submit(self.validate_order, order) for order in orders]
            for future in futures:
                future.result()

        breakpoint()

    def get_orders_ready_for_validation(self) -> list[Path]:
        """Find complete, unprocessed orders in the local workspace."""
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
        for name in sorted(partners):
            logger.warning("Debug partner %s was not found in the workspace", name)
        for name in sorted(orders):
            logger.warning("Debug order %s was not found in the workspace", name)

    def _get_document_path_of_partner(self, document_type: str, order: Path) -> Path:
        """Find a document by type within a single purchase order."""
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

    def validate_order(self, order: Path) -> list[dict]:
        """Process each document belonging to one purchase order."""

        logger.info("Processing order: %s", "/".join(order.parts[-2:]))

        # pego documentos já lidos e em formato json já validados e gerados por ia
        document_paths = self._get_all_documents_of_order(order)

        grn_structured_content = self.document_extractor.extract_document(
            "goods_receipt_note", document_paths["goods_receipt_note"]
        )
        po_structured_content = self.document_extractor.extract_document(
            "purchase_order", document_paths["purchase_order"]
        )
        si_structured_content = self.document_extractor.extract_document(
            "supplier_invoice", document_paths["supplier_invoice"]
        )

        # faço 3 way matching entre os documentos
        # gero o resultado da validação em pdf e salvo na pasta validation do pedido

        # return to bypass ruff
        return [grn_structured_content, po_structured_content, si_structured_content]

    def _get_all_documents_of_order(self, order: Path) -> OrderDocuments:
        """Get all documents of a purchase order."""
        return OrderDocuments(
            goods_receipt_note=self._get_document_path_of_partner(
                "goods_receipt_note", order
            ),
            purchase_order=self._get_document_path_of_partner("purchase_order", order),
            supplier_invoice=self._get_document_path_of_partner(
                "supplier_invoice", order
            ),
        )
