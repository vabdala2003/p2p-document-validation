import logging
import os
import sys

from dotenv import load_dotenv

from src.config.debug import debug_enabled, debug_values
from src.config.env_validation import validate_environment
from src.config.log_config import configure_logging, from_now_filehandler
from src.exceptions import EnvironmentValidationError, IntegrationError
from src.integrations.aws_client import AWSClient
from src.services.p2p_bucket import P2PBucket
from src.services.p2p_processor import P2PProcessor

load_dotenv()
sys.dont_write_bytecode = True


logger = logging.getLogger(__name__)


def main() -> int:
    """Run validation and return 1 for configuration or integration failures, 0 on
    success.
    """

    configure_logging()

    try:
        if os.getenv("DEBUG", "false").strip().lower() == "true":
            logger.info("Starting Novara's P2P validation automation in debug mode")
        logger.info("Starting Novara's P2P validation automation")

        validate_environment()
        _run_validation()

    except EnvironmentValidationError:
        logger.exception("Environment validation failed. Exiting the application.")
        return 1
    except IntegrationError:
        logger.exception("Validation workflow failed. Exiting the application.")
        return 1

    logger.info("Novara's P2P validation automation has run successfully.")
    return 0


def _run_validation() -> None:
    """Reset the workspace, apply debug filters and process ready orders from S3."""
    debug_partners = debug_values("DEBUG_PARTNER")
    debug_orders = debug_values("DEBUG_PO")
    configured_partners = [
        name.replace(" ", "")
        for name in os.environ["PARTNERS"].split(",")
        if name.strip()
    ]
    for partner in debug_partners:
        if partner not in configured_partners:
            logger.warning("Debug partner %s is not configured; skipping", partner)
    selected_partners = [
        partner
        for partner in configured_partners
        if not debug_partners or partner in debug_partners
    ]
    if not selected_partners:
        logger.warning("No configured debug partners found")
        return
    bucket = P2PBucket(
        bucket_name=os.environ["BUCKET_NAME"],
        partners_names=",".join(selected_partners),
    )
    bucket.reset_validation_workspace()

    AWSClient().check_connection()
    if debug_enabled():
        found_orders: set[str] = set()
        existing_partners = []
        for partner in selected_partners:
            prefix = f"partners/{partner}/"
            objects = bucket.storage.list_objects(prefix)
            if not objects:
                logger.warning("Debug partner %s does not exist in the bucket", partner)
                continue
            existing_partners.append(partner)
            found_orders.update(
                obj["Key"][len(prefix) :].split("/", 1)[0] for obj in objects
            )
        bucket.partners_name = existing_partners
        for order in debug_orders:
            if order not in found_orders:
                logger.warning(
                    "Debug order %s does not exist for the selected partners", order
                )
        if not existing_partners:
            return
    bucket.check_create_expected_folders()

    ready_orders = bucket.find_orders_ready_for_validation()
    if debug_orders:
        ready_orders = [
            prefix
            for prefix in ready_orders
            if prefix.rstrip("/").rsplit("/", 1)[-1] in debug_orders
        ]
    if not ready_orders:
        logger.info("No orders are ready for validation.")
        return

    from_now_filehandler()

    bucket.get_validation_files(ready_orders)

    P2PProcessor().process()

    # bucket.upload_validation_results()


if __name__ == "__main__":
    sys.exit(main())
