from unittest.mock import Mock

import pytest

from src.services import p2p_bucket
from src.services.validation_workspace import ValidationWorkspace


@pytest.fixture(autouse=True)
def disable_debug_by_default(monkeypatch):
    """Disable debug filtering unless a bucket test explicitly enables it."""
    monkeypatch.setenv("DEBUG", "false")


def test_process_partners_names_removes_spaces():
    """Verify that spaces are removed from configured partner names."""
    assert p2p_bucket.process_partners_names(" acme, beta ,gamma ") == [
        "acme",
        "beta",
        "gamma",
    ]
    assert p2p_bucket.process_partners_names(" acme, , beta, ") == ["acme", "beta"]


def test_creates_validation_only_for_existing_orders_without_it(tmp_path):
    """Add validation folders only to existing orders that lack them."""
    storage = Mock(spec=p2p_bucket.S3Storage)
    storage.list_objects.return_value = [
        {"Key": "partners/acme/PO_1/order.pdf"},
        {"Key": "partners/acme/PO_2/validation/report.pdf"},
        {"Key": "partners/acme/PO_3/"},
    ]
    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.bucket_name = "bucket"
    bucket.partners_name = ["acme"]
    bucket.storage = storage
    bucket.workspace = ValidationWorkspace(tmp_path / "validation_workspace")

    bucket.check_create_expected_folders()
    assert storage.ensure_folder.call_args_list == [
        (("partners/acme/",),),
        (("partners/acme/_processed/rejected/",),),
        (("partners/acme/PO_1/validation/",),),
        (("partners/acme/PO_3/validation/",),),
    ]
    for order in ("PO_1", "PO_2", "PO_3"):
        assert (
            bucket.workspace.path / "partners" / "acme" / order / "validation"
        ).is_dir()
    assert (bucket.workspace.path / "partners/acme/_processed/rejected").is_dir()


def test_creates_partner_folder_without_creating_a_purchase_order(tmp_path):
    """Ensure that preparing a new partner does not create a fictitious order."""
    storage = Mock(spec=p2p_bucket.S3Storage)
    storage.list_objects.return_value = []
    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.bucket_name = "bucket"
    bucket.partners_name = ["acme"]
    bucket.storage = storage
    bucket.workspace = ValidationWorkspace(tmp_path)

    bucket.check_create_expected_folders()
    assert storage.ensure_folder.call_args_list == [
        (("partners/acme/",),),
        (("partners/acme/_processed/rejected/",),),
    ]


def test_debug_prepares_only_selected_orders(tmp_path, monkeypatch):
    """Restrict folder preparation to orders selected by the debug filter."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DEBUG_PO", "PO_1")
    storage = Mock(spec=p2p_bucket.S3Storage)
    storage.list_objects.return_value = [
        {"Key": "partners/acme/PO_1/file.pdf"},
        {"Key": "partners/acme/PO_2/file.pdf"},
    ]
    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.bucket_name = "bucket"
    bucket.partners_name = ["acme"]
    bucket.storage = storage
    bucket.workspace = ValidationWorkspace(tmp_path / "validation_workspace")

    bucket.check_create_expected_folders()

    assert (bucket.workspace.path / "partners/acme/PO_1/validation").is_dir()
    assert not (bucket.workspace.path / "partners/acme/PO_2").exists()
    storage.ensure_folder.assert_any_call("partners/acme/PO_1/validation/")
    assert (
        ("partners/acme/PO_2/validation/",),
    ) not in storage.ensure_folder.call_args_list


def test_ready_orders_and_workspace_preserve_bucket_structure(tmp_path):
    """Verify that ready orders retain their bucket hierarchy after download."""
    storage = Mock(spec=p2p_bucket.S3Storage)
    keys = [
        "partners/acme/PO_1/purchase_order.pdf",
        "partners/acme/PO_1/goods_receipt_note.pdf",
        "partners/acme/PO_1/supplier_invoice.pdf",
        "partners/acme/PO_1/validation/",
        "partners/acme/PO_2/purchase_order.pdf",
    ]
    storage.list_objects.side_effect = lambda prefix: [
        {"Key": key} for key in keys if key.startswith(prefix)
    ]
    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.bucket_name = "bucket"
    bucket.partners_name = ["acme"]
    bucket.storage = storage
    bucket.workspace = ValidationWorkspace(tmp_path / "validation_workspace")

    bucket.reset_validation_workspace()
    ready = bucket.find_orders_ready_for_validation()
    assert ready == ["partners/acme/PO_1/"]
    bucket.get_validation_files(ready)
    assert storage.download_file.call_count == 3
    storage.download_file.assert_any_call(keys[0], bucket.workspace.path / keys[0])
    assert (bucket.workspace.path / "partners/acme/PO_1/validation").is_dir()


def test_download_rejects_unsafe_s3_key(tmp_path):
    """Reject unsafe object keys before downloading to the local workspace."""
    storage = Mock(spec=p2p_bucket.S3Storage)
    storage.list_objects.return_value = [
        {"Key": "partners/acme/PO_1/../../../../outside"}
    ]
    bucket = p2p_bucket.P2PBucket.__new__(p2p_bucket.P2PBucket)
    bucket.storage = storage
    bucket.workspace = ValidationWorkspace(tmp_path / "workspace")

    with pytest.raises(p2p_bucket.P2PBucketError):
        bucket.get_validation_files(["partners/acme/PO_1/"])
    storage.download_file.assert_not_called()
