import logging
from pathlib import Path
from typing import Any

import boto3

logger = logging.getLogger(__name__)

Document = dict[str, Any]


class S3Storage:
    """Low-level operations used to read and write P2P files in S3."""

    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name
        self.client = boto3.client("s3")

    def ensure_folder(self, folder_key: str) -> None:
        response = self.client.list_objects_v2(
            Bucket=self.bucket_name,
            Prefix=folder_key,
            MaxKeys=1,
        )

        if response.get("KeyCount", 0) == 0:
            self.client.put_object(Bucket=self.bucket_name, Key=folder_key)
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

    def find_validation_report(
        self,
        partner_name: str,
        date_path: str,
    ) -> str | None:
        objects = self.list_objects(f"_processed/{partner_name}/{date_path}/")

        for object_data in objects:
            file_name = object_data["Key"].rsplit("/", 1)[-1]
            if file_name.startswith(
                "p2p_validation_report_"
            ) and file_name.lower().endswith(".pdf"):
                return object_data["Key"]

        return None

    def find_latest_documents(
        self,
        partner_name: str,
        date_path: str,
        document_names: tuple[str, ...],
    ) -> dict[str, Document | None]:
        latest_documents = {}

        for document_name in document_names:
            objects = self.list_objects(f"{document_name}/{partner_name}/{date_path}/")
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

    def list_objects(self, prefix: str) -> list[Document]:
        objects = []
        request = {"Bucket": self.bucket_name, "Prefix": prefix}

        while True:
            response = self.client.list_objects_v2(**request)
            objects.extend(response.get("Contents", []))

            if not response.get("IsTruncated"):
                return objects

            request["ContinuationToken"] = response["NextContinuationToken"]

    def download_file(self, document_key: str, local_file_path: Path) -> None:
        self.client.download_file(
            Bucket=self.bucket_name,
            Key=document_key,
            Filename=str(local_file_path),
        )
