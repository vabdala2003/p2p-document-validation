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
    """
    Reads the content of a file and returns it as a string.

    Args:
        file_path (str | Path): The path to the file to be read.
    """

    file_extension = Path(file_path).suffix.lower()

    if file_extension not in MAPPED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension: {file_extension}")

    return ""
