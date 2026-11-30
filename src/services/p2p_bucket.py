import logging
from datetime import datetime

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from src.exceptions import P2PBucketError

logger = logging.getLogger(__name__)

EXPECTED_FOLDER_PREFIXES = (
    "goods_receipt_note",
    "purchase_orders",
    "supplier_invoice",
    "_processed",
)


class P2PBucket:

    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name
        self.s3_client = boto3.client("s3")

    def check_create_expected_folders(self) -> bool:
        """Ensure that all expected P2P folders exist for today's date."""

        try:
            date_path = datetime.now().strftime("%Y/%m/%d")

            for folder_prefix in EXPECTED_FOLDER_PREFIXES:
                folder_key = f"{folder_prefix}/{date_path}/"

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

        except (BotoCoreError, ClientError) as error:
            raise P2PBucketError(
                f"Failed to prepare expected folders in bucket " f"'{self.bucket_name}'"
            ) from error

        return True

    def check_expected_files(self):
        # Implementation for checking expected files
        pass
