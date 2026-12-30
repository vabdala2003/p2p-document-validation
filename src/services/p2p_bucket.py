import logging

from botocore.exceptions import BotoCoreError, ClientError

from src.config.debug import debug_enabled, debug_values
from src.exceptions import P2PBucketError
from src.integrations.s3_storage import Document, S3Storage
from src.services.validation_report import is_validation_report
from src.services.validation_workspace import ValidationWorkspace

logger = logging.getLogger(__name__)

REQUIRED_DOCUMENT_PREFIXES = (
    "goods_receipt_note",
    "purchase_order",
    "supplier_invoice",
)


def process_partners_names(partners_names: str) -> list[str]:
    """Split comma-separated partner names, removing spaces and empty entries."""
    return [
        name for part in partners_names.split(",") if (name := part.replace(" ", ""))
    ]


def _order_name(key: str, prefix: str) -> str | None:
    """Extract a numeric PO folder directly beneath the specified partner prefix."""
    if not key.startswith(prefix):
        return None
    parts = key[len(prefix) :].split("/")
    name = parts[0]
    if len(parts) > 1 and name.startswith("PO_") and name[3:].isdigit():
        return name
    return None


class P2PBucket:

    def __init__(self, bucket_name: str, partners_names: str):
        """Set up bucket access and a local workspace for the configured partners."""
        self.bucket_name = bucket_name
        self.partners_name = process_partners_names(partners_names)
        self.storage = S3Storage(bucket_name)
        self.workspace = ValidationWorkspace()

    def check_create_expected_folders(self) -> None:
        """Prepare partner and order folders, wrapping storage errors in
        P2PBucketError.
        """

        try:
            for partner_name in self.partners_name:
                self._prepare_partner_folders(partner_name)

        except (BotoCoreError, ClientError, OSError) as error:
            raise P2PBucketError(
                f"Failed to prepare expected folders in bucket " f"'{self.bucket_name}'"
            ) from error

    def _prepare_partner_folders(self, partner_name: str) -> None:
        """Create rejection folders and prepare validation paths for selected existing
        orders.
        """
        prefix = f"partners/{partner_name}/"
        self.storage.ensure_folder(prefix)
        self.storage.ensure_folder(f"{prefix}_processed/rejected/")
        self.workspace.file_path(f"{prefix}_processed/rejected").mkdir(
            parents=True, exist_ok=True
        )
        objects = self.storage.list_objects(prefix)
        orders = set()
        validations = set()
        for obj in objects:
            parts = obj["Key"][len(prefix) :].split("/")
            folder = _order_name(obj["Key"], prefix)
            if folder is not None:
                orders.add(folder)
                if len(parts) > 2 and parts[1] == "validation":
                    validations.add(folder)
        if not orders:
            logger.info("No purchase orders found under %s", prefix)
        selected_orders = set(debug_values("DEBUG_PO")) if debug_enabled() else None
        for folder in sorted(orders):
            if selected_orders is not None and folder not in selected_orders:
                continue
            if folder not in validations:
                self.storage.ensure_folder(f"{prefix}{folder}/validation/")
            self.workspace.prepare_order(f"{prefix}{folder}/")

    def find_orders_ready_for_validation(self) -> list[str]:
        """List S3 order prefixes with all required documents and no validation report."""
        ready_orders = []
        try:
            for partner_name in self.partners_name:
                prefix = f"partners/{partner_name}/"
                orders: dict[str, list[Document]] = {}
                for document in self.storage.list_objects(prefix):
                    order = _order_name(document["Key"], prefix)
                    if order is not None:
                        orders.setdefault(order, []).append(document)
                for order, documents in sorted(orders.items()):
                    order_prefix = f"{prefix}{order}/"
                    names = [doc["Key"][len(order_prefix) :] for doc in documents]
                    has_report = any(
                        name.startswith("validation/")
                        and is_validation_report(name.removeprefix("validation/"))
                        for name in names
                    )
                    if not has_report and all(
                        any(
                            "/" not in name and name.lower().startswith(doc_type)
                            for name in names
                        )
                        for doc_type in REQUIRED_DOCUMENT_PREFIXES
                    ):
                        ready_orders.append(order_prefix)
        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to find orders ready for validation in bucket '{self.bucket_name}'"
            ) from error
        return ready_orders

    def get_validation_files(self, order_prefixes: list[str]) -> None:
        """Mirror order files locally, skipping S3 folder markers and preserving
        subfolders.
        """
        try:
            for order_prefix in order_prefixes:
                for document in self.storage.list_objects(order_prefix):
                    key = document["Key"]
                    relative = key[len(order_prefix) :]
                    if not relative or relative.endswith("/"):
                        continue
                    local_path = self.workspace.file_path(key)
                    local_path.parent.mkdir(parents=True, exist_ok=True)
                    self.storage.download_file(key, local_path)
                self.workspace.prepare_order(order_prefix)
        except (BotoCoreError, ClientError, OSError) as error:
            raise P2PBucketError("Failed to download validation files") from error

    def reset_validation_workspace(self) -> None:
        """Remove the previous local run and recreate the workspace root."""
        self.workspace.reset()

    def upload_validation_results(self) -> None:
        """Raise NotImplementedError until validation result uploads are supported."""
        raise NotImplementedError("Uploading validation results is not implemented")
