import pytest

from src.exceptions import P2PBucketError
from src.services.validation_workspace import ValidationWorkspace


def test_reset_removes_previous_run_and_recreates_root(tmp_path):
    """Verify that reset clears old files and leaves an empty workspace directory."""
    workspace_path = tmp_path / "validation_workspace"
    workspace_path.mkdir()
    (workspace_path / "old_file.txt").write_text("old")
    (workspace_path / "old_folder").mkdir()

    ValidationWorkspace(workspace_path).reset()

    assert workspace_path.is_dir()
    assert list(workspace_path.iterdir()) == []


@pytest.mark.parametrize(
    "key",
    [
        "../outside",
        "partners/../../outside",
        "/absolute",
        "C:/outside",
        "partners/..\\outside",
    ],
)
def test_rejects_paths_outside_workspace(tmp_path, key):
    """Reject keys that could resolve outside the local workspace."""
    with pytest.raises(P2PBucketError):
        ValidationWorkspace(tmp_path).file_path(key)
