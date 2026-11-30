"""Validation of required environment variables."""

import os
from collections.abc import Sequence

from src.exceptions import EnvironmentValidationError


REQUIRED_ENV_VARS: tuple[str, ...] = (
    "BUCKET_NAME",
)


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
