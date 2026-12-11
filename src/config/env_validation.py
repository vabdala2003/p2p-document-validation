"""Validation of required environment variables."""

import os
import re
from collections.abc import Sequence

from src.config.debug import debug_enabled, debug_values
from src.exceptions import EnvironmentValidationError

REQUIRED_ENV_VARS: tuple[str, ...] = ("BUCKET_NAME", "PARTNERS")


def validate_environment(
    required_variables: Sequence[str] = REQUIRED_ENV_VARS,
) -> None:
    """Validate that all required environment variables are present and non-empty.

    Raises:
        EnvironmentValidationError: If any required variable is missing or blank.
    """

    missing_variables = [
        variable
        for variable in required_variables
        if not os.getenv(variable, "").strip()
    ]

    if missing_variables:
        variables = ", ".join(missing_variables)
        raise EnvironmentValidationError(
            f"Missing required environment variables: {variables}"
        )

    if debug_enabled():
        orders = debug_values("DEBUG_PO")
        if not orders:
            raise EnvironmentValidationError("DEBUG_PO is required when DEBUG=true")
        if any(not re.fullmatch(r"PO_[0-9]+", order) for order in orders):
            raise EnvironmentValidationError("DEBUG_PO must use the format PO_<number>")
