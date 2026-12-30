"""Debug filters shared by the download and processing stages."""

import os


def debug_enabled() -> bool:
    """Check whether DEBUG is set to true, ignoring case and surrounding spaces."""
    return os.getenv("DEBUG", "false").strip().lower() == "true"


def debug_values(name: str) -> list[str]:
    """Read nonempty semicolon-separated filters only when debug mode is active."""
    if not debug_enabled():
        return []
    return [value.strip() for value in os.getenv(name, "").split(";") if value.strip()]
