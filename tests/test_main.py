from unittest.mock import patch

import main
from src.exceptions import EnvironmentValidationError, IntegrationError


def test_main_returns_zero_when_validation_succeeds():
    """Check that a successful validation run returns exit code zero."""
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
    """Check that invalid configuration produces exit code one."""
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
    """Check that an integration failure produces exit code one."""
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


def test_run_validation_downloads_ready_orders(monkeypatch):
    """Verify that the workflow downloads orders identified as ready."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme")
    monkeypatch.setenv("DEBUG", "false")
    with (
        patch("main.P2PBucket") as bucket_class,
        patch("main.AWSClient"),
        patch("main.P2PProcessor"),
    ):
        bucket = bucket_class.return_value
        bucket.find_orders_ready_for_validation.return_value = ["partners/acme/PO_1/"]

        main._run_validation()

    bucket.get_validation_files.assert_called_once_with(["partners/acme/PO_1/"])


def test_run_validation_skips_download_when_no_orders_are_ready(monkeypatch):
    """Skip file downloads when the bucket has no ready orders."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme")
    with patch("main.P2PBucket") as bucket_class, patch("main.AWSClient"):
        bucket = bucket_class.return_value
        bucket.find_orders_ready_for_validation.return_value = []

        main._run_validation()

    bucket.get_validation_files.assert_not_called()


def test_debug_filters_partner_and_order(monkeypatch):
    """Limit the workflow to the partner and order selected for debugging."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme,beta")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", "acme")
    monkeypatch.setenv("DEBUG_PO", "PO_2")
    with (
        patch("main.P2PBucket") as bucket_class,
        patch("main.AWSClient"),
        patch("main.P2PProcessor"),
    ):
        bucket = bucket_class.return_value
        bucket.storage.list_objects.return_value = [
            {"Key": "partners/acme/PO_1/file.pdf"},
            {"Key": "partners/acme/PO_2/file.pdf"},
        ]
        bucket.find_orders_ready_for_validation.return_value = [
            "partners/acme/PO_1/",
            "partners/acme/PO_2/",
        ]
        main._run_validation()
    bucket_class.assert_called_once_with(bucket_name="bucket", partners_names="acme")
    bucket.get_validation_files.assert_called_once_with(["partners/acme/PO_2/"])


def test_debug_filters_ignored_when_disabled(monkeypatch):
    """Ignore configured debug filters during a normal run."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme,beta")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("DEBUG_PARTNER", "acme")
    monkeypatch.setenv("DEBUG_PO", "PO_2")
    with (
        patch("main.P2PBucket") as bucket_class,
        patch("main.AWSClient"),
        patch("main.P2PProcessor"),
    ):
        bucket = bucket_class.return_value
        bucket.find_orders_ready_for_validation.return_value = ["partners/acme/PO_1/"]
        main._run_validation()
    bucket_class.assert_called_once_with(
        bucket_name="bucket", partners_names="acme,beta"
    )
    bucket.get_validation_files.assert_called_once_with(["partners/acme/PO_1/"])


def test_multiple_debug_filters_warn_for_missing_values(monkeypatch, caplog):
    """Warn about missing debug selections while processing available matches."""
    monkeypatch.setenv("BUCKET_NAME", "bucket")
    monkeypatch.setenv("PARTNERS", "acme,beta")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PARTNER", "acme;beta;missing")
    monkeypatch.setenv("DEBUG_PO", "PO_1;PO_2;PO_9")
    with (
        patch("main.P2PBucket") as bucket_class,
        patch("main.AWSClient"),
        patch("main.P2PProcessor"),
    ):
        bucket = bucket_class.return_value
        bucket.storage.list_objects.side_effect = lambda prefix: (
            [{"Key": f"{prefix}PO_1/file.pdf"}, {"Key": f"{prefix}PO_2/file.pdf"}]
            if "acme" in prefix
            else []
        )
        bucket.find_orders_ready_for_validation.return_value = [
            "partners/acme/PO_1/",
            "partners/acme/PO_2/",
            "partners/acme/PO_3/",
        ]
        main._run_validation()
    bucket.get_validation_files.assert_called_once_with(
        ["partners/acme/PO_1/", "partners/acme/PO_2/"]
    )
    assert "missing" in caplog.text
    assert "beta" in caplog.text
    assert "PO_9" in caplog.text
