from unittest.mock import patch

import main
from src.exceptions import EnvironmentValidationError, IntegrationError


def test_main_returns_zero_when_validation_succeeds():
    with (
        patch("main.configure_logging") as configure_logging,
        patch("main.validate_environment") as validate_environment,
        patch("main._run_validation") as run_validation,
    ):
        result = main.main()

    assert result == 0
    configure_logging.assert_called_once_with()
    validate_environment.assert_called_once_with()
    run_validation.assert_called_once_with()


def test_main_returns_one_when_environment_is_invalid():
    with (
        patch("main.configure_logging"),
        patch(
            "main.validate_environment",
            side_effect=EnvironmentValidationError,
        ) as validate_environment,
        patch("main.logger.exception"),
    ):
        result = main.main()

    assert result == 1
    validate_environment.assert_called_once_with()


def test_main_returns_one_when_validation_fails():
    with (
        patch("main.configure_logging"),
        patch("main.validate_environment"),
        patch(
            "main._run_validation",
            side_effect=IntegrationError,
        ) as run_validation,
        patch("main.logger.exception"),
    ):
        result = main.main()

    assert result == 1
    run_validation.assert_called_once_with()
