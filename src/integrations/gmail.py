import base64
from email.message import EmailMessage
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

TOKEN = Path(__file__).resolve().parents[1] / "config" / "token.json"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def send_email(recipient: str, subject: str, body: str) -> None:
    """Send through the authorized mailbox. Google refreshes expired access tokens."""
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    credentials = Credentials.from_authorized_user_file(str(TOKEN), [SEND_SCOPE])
    with build("gmail", "v1", credentials=credentials) as gmail:
        gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
