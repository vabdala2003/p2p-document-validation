from pathlib import Path
from unittest.mock import patch

from src.integrations.s3_storage import S3Storage


@patch("src.integrations.s3_storage.boto3.client")
def test_list_objects_follows_pagination(boto_client):
    """Follow continuation tokens and combine objects from each S3 response."""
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
def test_download_file_delegates_to_boto_client(boto_client):
    """Pass the configured bucket, key and destination filename to the S3 client."""
    storage = S3Storage("bucket")
    local_path = Path("validation_workspace/file.pdf")

    storage.download_file("documents/file.pdf", local_path)

    boto_client.return_value.download_file.assert_called_once_with(
        Bucket="bucket",
        Key="documents/file.pdf",
        Filename=str(local_path),
    )
