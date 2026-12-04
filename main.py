import logging
import os
import sys

from dotenv import load_dotenv

from src.config.env_validation import validate_environment
from src.config.log_config import configure_logging
from src.exceptions import EnvironmentValidationError, IntegrationError
from src.integrations.aws_client import AWSClient
from src.services.p2p_bucket import P2PBucket

load_dotenv()
sys.dont_write_bytecode = True


logger = logging.getLogger(__name__)


def main() -> int:
    """Start the Novara Wholesale document validation service."""

    configure_logging()

    if os.getenv("DEBUG", "false").strip().lower() == "true":
        logger.info("Starting Novara's P2P validation automation in debug mode")

    logger.info("Starting Novara's P2P validation automation")

    # ---=== Beginning of workflow ===---

    try:
        validate_environment()
    except EnvironmentValidationError:
        logger.exception("Environment validation failed. Exiting the application.")
        return 1

    aws_client = AWSClient()

    try:
        aws_client.check_connection()
    except IntegrationError:
        logger.exception("Failed to connect to AWS. Exiting the application.")
        return 1

    bucket = P2PBucket(
        bucket_name=os.environ["BUCKET_NAME"], partners_names=os.environ["PARTNERS"]
    )

    try:
        bucket.check_create_expected_folders()
    except IntegrationError:
        logger.exception("Failed to prepare the P2P bucket. Exiting the application.")
        return 1

    valid_partners = bucket.find_partners_ready_for_validation()

    if not valid_partners:
        logger.info("No partners are ready for validation.")
        return 0

    # bucket.get_validation_files(valid_partners)

    # ---=== End of workflow ===---
    logger.info("Novara's P2P validation automation has run successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
