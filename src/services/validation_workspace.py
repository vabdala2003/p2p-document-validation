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

    def prepare_directories(self, directory_names: tuple[str, ...]) -> Path:
        for directory_name in directory_names:
            directory_path = self.path / directory_name
            directory_path.mkdir(parents=True, exist_ok=True)
            logger.info("Prepared local validation folder: %s", directory_path)

        return self.path

    def file_path(self, directory_name: str, file_name: str) -> Path:
        return self.path / directory_name / file_name
