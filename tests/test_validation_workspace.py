from src.services.validation_workspace import ValidationWorkspace


def test_reset_removes_previous_run_and_recreates_root(tmp_path):
    workspace_path = tmp_path / "validation_workspace"
    workspace_path.mkdir()
    (workspace_path / "old_file.txt").write_text("old")
    (workspace_path / "old_folder").mkdir()

    ValidationWorkspace(workspace_path).reset()

    assert workspace_path.is_dir()
    assert list(workspace_path.iterdir()) == []


def test_prepare_directories_creates_expected_subfolders(tmp_path):
    workspace = ValidationWorkspace(tmp_path / "validation_workspace")
    workspace.reset()

    workspace.prepare_directories(("purchase_order", "supplier_invoice"))

    assert (workspace.path / "purchase_order").is_dir()
    assert (workspace.path / "supplier_invoice").is_dir()


def test_file_path_uses_workspace_and_document_directory(tmp_path):
    workspace = ValidationWorkspace(tmp_path / "validation_workspace")

    result = workspace.file_path("purchase_order", "order.pdf")

    assert result == tmp_path / "validation_workspace" / "purchase_order" / "order.pdf"
