import boto3
import logging

from src.exceptions import AWSConnectionError
from src.config.log_config import (
    file_handler_is_configured,
    from_now_filehandler,
)

logger = logging.getLogger(__name__)


class AWSClient:
    """
    AWSClient is a wrapper around the boto3 library to provide a simplified interface for interacting with AWS services.
    """

    def check_connection(self) -> bool:
        """
        Check the connection to AWS by listing S3 buckets.

        Raises:
            AWSConnectionError: If the connection check fails.
        """
        try:
            s3 = boto3.client("s3")
            s3.list_buckets()
            logger.info("Successfully connected to AWS.")
            return True
        
        except Exception as error:
            if not file_handler_is_configured():
                from_now_filehandler()

            raise AWSConnectionError("Failed to connect to AWS") from error
