"""Debug filters shared by the download and processing stages."""

import os


def debug_enabled() -> bool:
    return os.getenv("DEBUG", "false").strip().lower() == "true"


def debug_values(name: str) -> list[str]:
    if not debug_enabled():
        return []
    return [value.strip() for value in os.getenv(name, "").split(";") if value.strip()]
