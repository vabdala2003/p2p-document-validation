import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError

from src.exceptions import P2PBucketError
from src.integrations.s3_storage import Document, S3Storage
from src.services.validation_workspace import ValidationWorkspace

logger = logging.getLogger(__name__)

EXPECTED_FOLDER_PREFIXES = (
    "goods_receipt_note",
    "purchase_order",
    "supplier_invoice",
    "_processed",
)
REQUIRED_DOCUMENT_PREFIXES = tuple(
    prefix for prefix in EXPECTED_FOLDER_PREFIXES if prefix != "_processed"
)


def get_processing_date() -> datetime:
    """Return today's date or the configured date when debug mode is enabled."""

    debug_enabled = os.getenv("DEBUG", "false").strip().lower() == "true"
    if not debug_enabled:
        return datetime.now()

    debug_file_date = os.getenv("DEBUG_FILE_DATE", "").strip()
    if not debug_file_date:
        raise ValueError("DEBUG_FILE_DATE is required when DEBUG=true")

    try:
        return datetime.strptime(debug_file_date, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError("DEBUG_FILE_DATE must use the YYYY-MM-DD format") from error


def process_partners_names(partners_names: str):
    while " " in partners_names:
        partners_names = partners_names.replace(" ", "")
    return partners_names.split(",")


class P2PBucket:

    def __init__(self, bucket_name: str, partners_names: str):
        self.bucket_name = bucket_name
        self.partners_name = process_partners_names(partners_names)
        self.storage = S3Storage(bucket_name)
        self.workspace = ValidationWorkspace()

    def check_create_expected_folders(self) -> bool:
        """Ensure that all expected P2P folders exist for today's date."""

        try:
            date_path = get_processing_date().strftime("%Y/%m/%d")

            for partner_name in self.partners_name:
                self._prepare_partner_folders(partner_name, date_path)

        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to prepare expected folders in bucket " f"'{self.bucket_name}'"
            ) from error

        return True

    def _prepare_partner_folders(self, partner_name: str, date_path: str) -> None:
        for folder_prefix in EXPECTED_FOLDER_PREFIXES:
            folder_key = f"{folder_prefix}/{partner_name}/{date_path}/"
            self.storage.ensure_folder(folder_key)

    def find_partners_ready_for_validation(self) -> list[str]:
        """Return partners with all required documents for today's date."""

        ready_partners = []
        date_path = get_processing_date().strftime("%Y/%m/%d")

        try:
            for partner_name in self.partners_name:
                if self._is_partner_ready_for_validation(partner_name, date_path):
                    ready_partners.append(partner_name)

        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to find partners ready for validation in bucket "
                f"'{self.bucket_name}'"
            ) from error

        return ready_partners

    def _is_partner_ready_for_validation(
        self,
        partner_name: str,
        date_path: str,
    ) -> bool:
        validation_report_key = self.storage.find_validation_report(
            partner_name,
            date_path,
        )
        if validation_report_key:
            logger.info(
                "Partner %s: validation report already exists [%s]; "
                "skipping validation",
                partner_name,
                validation_report_key,
            )
            return False

        latest_documents = self.storage.find_latest_documents(
            partner_name,
            date_path,
            REQUIRED_DOCUMENT_PREFIXES,
        )
        found_documents = [
            document for document in latest_documents.values() if document is not None
        ]
        is_ready = len(found_documents) == len(REQUIRED_DOCUMENT_PREFIXES)

        logger.info(
            "Partner %s: %d/%d documents found; ready_for_validation=%s",
            partner_name,
            len(found_documents),
            len(REQUIRED_DOCUMENT_PREFIXES),
            is_ready,
        )
        return is_ready

    def get_validation_files(self, partners: list[str]) -> None:
        """Download the latest validation files for the given partners."""

        date = get_processing_date()
        date_path = date.strftime("%Y/%m/%d")
        date_label = date.strftime("%Y%m%d")
        self.workspace.prepare_directories(EXPECTED_FOLDER_PREFIXES)

        self._download_validation_files_for_partners(
            partners,
            date_path,
            date_label,
        )

    def _download_validation_files_for_partners(
        self,
        partners: list[str],
        date_path: str,
        date_label: str,
    ) -> None:
        max_workers = min(max(len(partners), 1), 5)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(
                    self._download_partner_validation_files,
                    partner_name,
                    date_path,
                    date_label,
                )
                for partner_name in partners
            ]

            for future in futures:
                future.result()

    def _download_partner_validation_files(
        self,
        partner_name: str,
        date_path: str,
        date_label: str,
    ) -> None:
        latest_documents = self.storage.find_latest_documents(
            partner_name,
            date_path,
            REQUIRED_DOCUMENT_PREFIXES,
        )

        for document_name in REQUIRED_DOCUMENT_PREFIXES:
            self._download_document_if_available(
                latest_documents[document_name],
                document_name,
                partner_name,
                date_label,
            )

    def _download_document_if_available(
        self,
        document: Document | None,
        document_name: str,
        partner_name: str,
        date_label: str,
    ) -> None:
        if document is None:
            logger.warning(
                "Partner %s: no %s document found; skipping download",
                partner_name,
                document_name,
            )
            return

        self._download_validation_file(
            document,
            document_name,
            partner_name,
            date_label,
        )

    def reset_validation_workspace(self) -> None:
        self.workspace.reset()

    def _download_validation_file(
        self,
        document: Document,
        document_name: str,
        partner_name: str,
        date_label: str,
    ) -> None:
        source_suffix = Path(document["Key"]).suffix
        file_name = f"{partner_name}_{document_name}_{date_label}{source_suffix}"
        local_file_path = self.workspace.file_path(document_name, file_name)

        try:
            self.storage.download_file(document["Key"], local_file_path)
            logger.info(
                "Downloaded %s for partner %s to %s",
                document_name,
                partner_name,
                local_file_path,
            )
        except (BotoCoreError, ClientError, OSError) as error:
            logger.error(
                "Failed to download %s for partner %s from S3: %s",
                document_name,
                partner_name,
                error,
            )
