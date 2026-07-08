"""OAuth 2.0 token management for Google Photos and Gmail APIs."""

import json
import logging
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
]


def get_credentials() -> Credentials:
    """Load, refresh, or obtain fresh OAuth 2.0 credentials.

    Returns valid Credentials or raises SystemExit on unrecoverable errors.
    """
    if not CREDENTIALS_FILE.exists():
        logger.critical(
            "credentials.json not found at %s. "
            "Download OAuth 2.0 Desktop credentials from Google Cloud Console "
            "and place them at this path.",
            CREDENTIALS_FILE,
        )
        raise SystemExit(1)

    creds = None

    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        except Exception as exc:
            logger.warning("Could not load token.json (%s); will re-authenticate.", exc)
            creds = None

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
            logger.debug("Token refreshed successfully.")
            return creds
        except Exception as exc:
            logger.critical(
                "Failed to refresh OAuth token: %s. "
                "Delete token.json and re-run interactively to re-authenticate.",
                exc,
            )
            raise SystemExit(1)

    # No valid token — start browser flow (requires interactive session)
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        creds = flow.run_local_server(port=0)
        _save_token(creds)
        logger.info("Authentication successful. token.json saved.")
        return creds
    except Exception as exc:
        logger.critical("OAuth browser flow failed: %s", exc)
        raise SystemExit(1)


def _save_token(creds: Credentials) -> None:
    """Persist credentials to token.json."""
    TOKEN_FILE.write_text(creds.to_json())
