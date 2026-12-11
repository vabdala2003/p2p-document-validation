import logging
import shutil
from pathlib import Path

from src.exceptions import P2PBucketError

logger = logging.getLogger(__name__)


class ValidationWorkspace:
    """Manage the local files used during a validation run."""

    def __init__(self, path: Path | str = "validation_workspace"):
        self.path = Path(path)

    def reset(self) -> None:
        """Remove the previous run and recreate the workspace root."""

        try:
            if self.path.exists():
                if self.path.is_dir():
                    shutil.rmtree(self.path)
                else:
                    self.path.unlink()

            self.path.mkdir(parents=True)
        except OSError as error:
            raise P2PBucketError(
                f"Failed to reset the local validation workspace '{self.path}'"
            ) from error

        logger.info("Reset local validation workspace: %s", self.path)

    def file_path(self, key: str) -> Path:
        """Resolve an S3 key inside the workspace, rejecting unsafe paths."""
        parts = key.split("/")
        if any(
            part in ("", ".", "..") or "\\" in part or ":" in part for part in parts
        ):
            raise P2PBucketError(f"Unsafe workspace path: {key!r}")
        root = self.path.resolve()
        result = root.joinpath(*parts).resolve()
        if not result.is_relative_to(root):
            raise P2PBucketError(f"Unsafe workspace path: {key!r}")
        return result

    def prepare_order(self, order_prefix: str) -> None:
        directory = self.file_path(f"{order_prefix.rstrip('/')}/validation")
        directory.mkdir(parents=True, exist_ok=True)
