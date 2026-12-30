from pathlib import Path

MAPPED_EXTENSIONS = [
    ".txt",
    ".csv",
    ".json",
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".docx",
    ".xlsx",
]


def read_file(file_path: str | Path) -> str:
    """Reject unsupported extensions and return an empty string for supported files."""

    file_extension = Path(file_path).suffix.lower()

    if file_extension not in MAPPED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension: {file_extension}")

    return ""
