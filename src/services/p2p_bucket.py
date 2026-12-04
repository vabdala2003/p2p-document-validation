import logging
import os
from datetime import datetime
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from src.exceptions import P2PBucketError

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
        self.s3_client = boto3.client("s3")

    def check_create_expected_folders(self) -> bool:
        """Ensure that all expected P2P folders exist for today's date."""

        try:
            date_path = get_processing_date().strftime("%Y/%m/%d")

            for partner_name in self.partners_name:
                for folder_prefix in EXPECTED_FOLDER_PREFIXES:
                    folder_key = f"{folder_prefix}/{partner_name}/{date_path}/"
                    self._ensure_folder_exists(folder_key)

        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to prepare expected folders in bucket " f"'{self.bucket_name}'"
            ) from error

        return True

    def _ensure_folder_exists(self, folder_key: str) -> None:
        response = self.s3_client.list_objects_v2(
            Bucket=self.bucket_name,
            Prefix=folder_key,
            MaxKeys=1,
        )

        if response.get("KeyCount", 0) == 0:
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=folder_key,
            )
            logger.info(
                "Created S3 folder marker: s3://%s/%s",
                self.bucket_name,
                folder_key,
            )
        else:
            logger.info(
                "S3 folder already exists: s3://%s/%s",
                self.bucket_name,
                folder_key,
            )

    def find_partners_ready_for_validation(self) -> list[str]:
        """Return partners with all required documents for today's date."""

        ready_partners = []
        date_path = get_processing_date().strftime("%Y/%m/%d")

        try:
            for partner_name in self.partners_name:
                validation_report_key = self._find_validation_report(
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
                    continue

                latest_documents = self._find_latest_documents(
                    partner_name,
                    date_path,
                )
                found_documents = [
                    document_name
                    for document_name, document in latest_documents.items()
                    if document is not None
                ]
                missing_documents = [
                    document_name
                    for document_name, document in latest_documents.items()
                    if document is None
                ]
                is_ready = not missing_documents

                logger.info(
                    "Partner %s: %d/%d documents found; ready_for_validation=%s",
                    partner_name,
                    len(found_documents),
                    len(REQUIRED_DOCUMENT_PREFIXES),
                    is_ready,
                )

                if is_ready:
                    ready_partners.append(partner_name)

        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to find partners ready for validation in bucket "
                f"'{self.bucket_name}'"
            ) from error

        return ready_partners

    def _find_validation_report(
        self,
        partner_name: str,
        date_path: str,
    ) -> str | None:
        objects = self._list_objects(f"_processed/{partner_name}/{date_path}/")

        for object_data in objects:
            file_name = object_data["Key"].rsplit("/", 1)[-1]
            if file_name.startswith(
                "p2p_validation_report_"
            ) and file_name.lower().endswith(".pdf"):
                return object_data["Key"]

        return None

    def _list_objects(self, prefix: str) -> list[dict]:
        objects = []
        request = {
            "Bucket": self.bucket_name,
            "Prefix": prefix,
        }

        while True:
            response = self.s3_client.list_objects_v2(**request)
            objects.extend(response.get("Contents", []))

            if not response.get("IsTruncated"):
                return objects

            request["ContinuationToken"] = response["NextContinuationToken"]

    def _find_latest_documents(
        self,
        partner_name: str,
        date_path: str,
    ) -> dict[str, dict | None]:
        latest_documents = {}
        for document_name in REQUIRED_DOCUMENT_PREFIXES:
            objects = self._list_objects(f"{document_name}/{partner_name}/{date_path}/")
            matching_documents = [
                document
                for document in objects
                if document["Key"].rsplit("/", 1)[-1].startswith(document_name)
            ]
            latest_documents[document_name] = (
                max(matching_documents, key=lambda document: document["LastModified"])
                if matching_documents
                else None
            )

        return latest_documents

    def get_validation_files(self, partners: list[str]) -> None:
        """Download the latest validation files for the given partners."""

        date = get_processing_date()
        date_path = date.strftime("%Y/%m/%d")
        date_label = date.strftime("%Y%m%d")
        input_files_path = self._prepare_input_directories(date_label)

        for partner_name in partners:
            latest_documents = self._find_latest_documents(
                partner_name,
                date_path,
            )

            for document_name in REQUIRED_DOCUMENT_PREFIXES:
                document = latest_documents[document_name]
                if document is None:
                    logger.warning(
                        "Partner %s: no %s document found; skipping download",
                        partner_name,
                        document_name,
                    )
                    continue

                self._download_validation_file(
                    document,
                    document_name,
                    partner_name,
                    date_label,
                    input_files_path,
                )

    def _prepare_input_directories(self, date_label: str) -> Path:
        input_files_path = Path("src/input_files") / date_label

        for folder_prefix in EXPECTED_FOLDER_PREFIXES:
            folder_path = input_files_path / folder_prefix
            folder_path.mkdir(parents=True, exist_ok=True)
            logger.info("Prepared local validation folder: %s", folder_path)

        return input_files_path

    def _download_validation_file(
        self,
        document: dict,
        document_name: str,
        partner_name: str,
        date_label: str,
        input_files_path: Path,
    ) -> None:
        source_suffix = Path(document["Key"]).suffix
        local_file_path = (
            input_files_path
            / document_name
            / f"{partner_name}_{document_name}_{date_label}{source_suffix}"
        )

        try:
            self.s3_client.download_file(
                Bucket=self.bucket_name,
                Key=document["Key"],
                Filename=str(local_file_path),
            )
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
