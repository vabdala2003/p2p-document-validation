from functools import cache

from openai import OpenAI

from src.models.validation import get_schema
from src.prompts.extraction import EXTRACTION_PROMPT


@cache
def _get_client() -> OpenAI:
    """Create the OpenAI client on first use and reuse it across extractions."""
    return OpenAI()


def extract_document(document_text: str, document_type: str) -> dict:
    """Parse text against the document schema and reject incomplete or empty responses."""
    if not document_text.strip():
        raise ValueError("Empty document")

    schema = get_schema(document_type)

    if schema is None:
        raise ValueError(f"Unsupported document type: {document_type}")

    response = _get_client().responses.parse(
        model="gpt-5.4-mini",
        instructions=(
            f"{EXTRACTION_PROMPT}\n" f"Expected document type: {document_type}"
        ),
        input=document_text,
        text_format=schema,
        store=False,
    )

    if response.status != "completed":
        raise RuntimeError("Incomplete extraction")

    if response.output_parsed is None:
        raise RuntimeError("Extraction failed")

    return response.output_parsed.model_dump()
