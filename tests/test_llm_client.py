from unittest.mock import patch

import pytest

from src.integrations import llm_client


def test_lazy_client_without_api_key(monkeypatch):
    """Reject blank input before client creation and reuse the client for valid
    requests.
    """
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm_client._get_client.cache_clear()
    try:
        with patch.object(llm_client, "OpenAI") as factory:
            with pytest.raises(ValueError, match="Empty document"):
                llm_client.extract_document(" ", "purchase_order")
            factory.assert_not_called()

            parse = factory.return_value.responses.parse
            parse.return_value.status = "completed"
            parse.return_value.output_parsed.model_dump.return_value = {"items": []}
            for _ in range(2):
                assert llm_client.extract_document("PO", "purchase_order") == {
                    "items": []
                }
            factory.assert_called_once_with()
            assert parse.call_count == 2
    finally:
        llm_client._get_client.cache_clear()
