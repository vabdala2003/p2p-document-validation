import base64
from email import message_from_bytes, policy
from unittest.mock import patch

from src.integrations.gmail import send_email


def test_gmail_message():
    with (
        patch("src.integrations.gmail.Credentials"),
        patch("src.integrations.gmail.build") as build,
    ):
        send_email("test@example.com", "Validação", "Falha de preço")
    send = build.return_value.__enter__.return_value.users().messages().send
    send.return_value.execute.assert_called_once_with()
    raw = send.call_args.kwargs["body"]["raw"]
    message = message_from_bytes(base64.urlsafe_b64decode(raw), policy=policy.default)
    assert message["To"] == "test@example.com"
    assert message["Subject"] == "Validação"
    assert message.get_content().strip() == "Falha de preço"
