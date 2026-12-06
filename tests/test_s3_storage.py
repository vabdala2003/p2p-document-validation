from pathlib import Path
from unittest.mock import patch

from src.integrations.s3_storage import S3Storage


@patch("src.integrations.s3_storage.boto3.client")
def test_list_objects_follows_pagination(boto_client):
    client = boto_client.return_value
    client.list_objects_v2.side_effect = [
        {
            "Contents": [{"Key": "page-1.pdf"}],
            "IsTruncated": True,
            "NextContinuationToken": "next-page",
        },
        {
            "Contents": [{"Key": "page-2.pdf"}],
            "IsTruncated": False,
        },
    ]
    storage = S3Storage("bucket")

    result = storage.list_objects("documents/")

    assert result == [{"Key": "page-1.pdf"}, {"Key": "page-2.pdf"}]
    assert client.list_objects_v2.call_count == 2
    assert (
        client.list_objects_v2.call_args_list[1].kwargs["ContinuationToken"]
        == "next-page"
    )


@patch("src.integrations.s3_storage.boto3.client")
def test_find_latest_documents_selects_latest_document(boto_client):
    storage = S3Storage("bucket")
    objects = [
        {
            "Key": "purchase_order/partner/purchase_order_old.pdf",
            "LastModified": 1,
        },
        {
            "Key": "purchase_order/partner/purchase_order_new.pdf",
            "LastModified": 2,
        },
    ]
    with patch.object(storage, "list_objects", return_value=objects):
        result = storage.find_latest_documents(
            "partner",
            "2026/12/05",
            ("purchase_order",),
        )

    latest_document = result["purchase_order"]
    assert latest_document is not None
    assert latest_document["Key"] == ("purchase_order/partner/purchase_order_new.pdf")


@patch("src.integrations.s3_storage.boto3.client")
def test_find_validation_report_returns_only_pdf_report(boto_client):
    storage = S3Storage("bucket")
    objects = [
        {"Key": "_processed/partner/2026/other.txt"},
        {"Key": "_processed/partner/2026/p2p_validation_report_1.pdf"},
    ]
    with patch.object(storage, "list_objects", return_value=objects):
        result = storage.find_validation_report("partner", "2026/12/05")

    assert result == "_processed/partner/2026/p2p_validation_report_1.pdf"


@patch("src.integrations.s3_storage.boto3.client")
def test_download_file_delegates_to_boto_client(boto_client):
    storage = S3Storage("bucket")
    local_path = Path("validation_workspace/file.pdf")

    storage.download_file("documents/file.pdf", local_path)

    boto_client.return_value.download_file.assert_called_once_with(
        Bucket="bucket",
        Key="documents/file.pdf",
        Filename=str(local_path),
    )
