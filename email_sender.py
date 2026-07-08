"""Gmail API email composition and sending."""

import base64
import logging
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)


def build_gmail_service(creds: Credentials):
    """Build and return an authenticated Gmail API service."""
    return build("gmail", "v1", credentials=creds)


def send_photo_email(
    service,
    sender: str,
    recipient: "str | list[str]",
    subject: str,
    image_bytes: bytes,
    image_filename: str = "photo.jpg",
) -> str:
    """Compose and send an inline photo email via Gmail API.

    recipient can be a single address string or a list of addresses.
    Returns the sent message ID.
    Raises HttpError on failure.
    """
    if isinstance(recipient, list):
        recipient = ", ".join(recipient)

    msg = MIMEMultipart("related")
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject

    html_body = (
        '<html><body style="margin:0;padding:0;background:#000;">'
        '<img src="cid:photo1" style="max-width:100%;display:block;margin:auto;" '
        f'alt="{subject}">'
        "</body></html>"
    )
    msg.attach(MIMEText(html_body, "html"))

    image_part = MIMEImage(image_bytes)
    image_part.add_header("Content-ID", "<photo1>")
    image_part.add_header("Content-Disposition", "inline", filename=image_filename)
    msg.attach(image_part)

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    try:
        result = service.users().messages().send(userId="me", body={"raw": raw}).execute()
        message_id = result.get("id", "unknown")
        logger.info("Email sent successfully. Message ID: %s", message_id)
        return message_id
    except HttpError as exc:
        logger.error("Gmail API error sending email: %s", exc)
        raise
