import logging
from pathlib import Path
from typing import Any

import boto3

logger = logging.getLogger(__name__)

Document = dict[str, Any]


class S3Storage:
    """Low-level operations used to read and write P2P files in S3."""

    def __init__(self, bucket_name: str):
        """Bind an S3 client to the bucket used for all subsequent operations."""
        self.bucket_name = bucket_name
        self.client = boto3.client("s3")

    def ensure_folder(self, folder_key: str) -> None:
        """Create a folder marker only when no objects exist under the prefix."""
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

    def list_objects(self, prefix: str) -> list[Document]:
        """Collect object metadata across all pages returned for an S3 prefix."""
        objects = []
        request = {"Bucket": self.bucket_name, "Prefix": prefix}

        while True:
            response = self.client.list_objects_v2(**request)
            objects.extend(response.get("Contents", []))

            if not response.get("IsTruncated"):
                return objects

            request["ContinuationToken"] = response["NextContinuationToken"]

    def download_file(self, document_key: str, local_file_path: Path) -> None:
        """Download one object to the caller's local path using the configured bucket."""
        self.client.download_file(
            Bucket=self.bucket_name,
            Key=document_key,
            Filename=str(local_file_path),
        )
