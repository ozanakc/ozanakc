"""Gmail API client for email operations."""

import base64
import logging
import pickle
import re
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .models import Email

logger = logging.getLogger(__name__)

# Gmail API scopes
SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.labels",
]


class GmailClient:
    """Client for Gmail API operations."""

    def __init__(self, credentials_path: str, token_path: str):
        """Initialize Gmail client.

        Args:
            credentials_path: Path to OAuth credentials JSON file
            token_path: Path to store/load OAuth token
        """
        self.credentials_path = Path(credentials_path)
        self.token_path = Path(token_path)
        self.service = None
        self._labels_cache: dict[str, str] = {}  # name -> id mapping

    def authenticate(self) -> None:
        """Authenticate with Gmail API using OAuth2."""
        creds = None

        # Load existing token if available
        if self.token_path.exists():
            try:
                with open(self.token_path, "rb") as token:
                    creds = pickle.load(token)
            except Exception as e:
                logger.warning(f"Failed to load token: {e}")

        # Refresh or obtain new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    logger.warning(f"Failed to refresh token: {e}")
                    creds = None

            if not creds:
                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Credentials file not found: {self.credentials_path}\n"
                        "Please download credentials.json from Google Cloud Console."
                    )

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path), SCOPES
                )
                creds = flow.run_local_server(port=0)

            # Save token for future use
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.token_path, "wb") as token:
                pickle.dump(creds, token)

        self.service = build("gmail", "v1", credentials=creds)
        logger.info("Gmail API authenticated successfully")

        # Cache labels
        self._refresh_labels_cache()

    def _refresh_labels_cache(self) -> None:
        """Refresh the labels cache."""
        try:
            results = self.service.users().labels().list(userId="me").execute()
            labels = results.get("labels", [])
            self._labels_cache = {label["name"]: label["id"] for label in labels}
        except HttpError as e:
            logger.error(f"Failed to fetch labels: {e}")

    def get_unread_emails(self, max_results: int = 20) -> list[Email]:
        """Fetch unread emails from inbox.

        Args:
            max_results: Maximum number of emails to fetch

        Returns:
            List of Email objects
        """
        if not self.service:
            raise RuntimeError("Gmail client not authenticated")

        try:
            # Search for unread emails in inbox
            results = (
                self.service.users()
                .messages()
                .list(userId="me", q="is:unread in:inbox", maxResults=max_results)
                .execute()
            )

            messages = results.get("messages", [])
            emails = []

            for msg in messages:
                email = self._get_email_details(msg["id"])
                if email:
                    emails.append(email)

            logger.info(f"Fetched {len(emails)} unread emails")
            return emails

        except HttpError as e:
            logger.error(f"Failed to fetch emails: {e}")
            return []

    def _get_email_details(self, message_id: str) -> Optional[Email]:
        """Get full details of an email.

        Args:
            message_id: Gmail message ID

        Returns:
            Email object or None if failed
        """
        try:
            msg = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )

            headers = {h["name"]: h["value"] for h in msg["payload"].get("headers", [])}

            # Parse sender
            from_header = headers.get("From", "")
            sender_name, sender_email = parseaddr(from_header)
            if not sender_name:
                sender_name = sender_email

            # Get body
            body = self._extract_body(msg["payload"])
            body_preview = body[:500] if body else ""

            # Parse date
            date_str = headers.get("Date", "")
            try:
                # Try to parse the date
                received_at = self._parse_email_date(date_str)
            except Exception:
                received_at = datetime.now()

            # Get labels
            label_ids = msg.get("labelIds", [])
            labels = [
                name for name, lid in self._labels_cache.items() if lid in label_ids
            ]

            return Email(
                id=message_id,
                thread_id=msg["threadId"],
                sender=sender_name,
                sender_email=sender_email.lower(),
                subject=headers.get("Subject", "(no subject)"),
                body=body,
                body_preview=body_preview,
                received_at=received_at,
                labels=labels,
                is_read="UNREAD" not in label_ids,
                is_starred="STARRED" in label_ids,
            )

        except HttpError as e:
            logger.error(f"Failed to get email {message_id}: {e}")
            return None

    def _extract_body(self, payload: dict) -> str:
        """Extract plain text body from email payload.

        Args:
            payload: Gmail message payload

        Returns:
            Plain text body content
        """
        body = ""

        if "body" in payload and payload["body"].get("data"):
            body = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8")
        elif "parts" in payload:
            for part in payload["parts"]:
                if part["mimeType"] == "text/plain" and part["body"].get("data"):
                    body = base64.urlsafe_b64decode(part["body"]["data"]).decode(
                        "utf-8"
                    )
                    break
                elif part["mimeType"].startswith("multipart/"):
                    body = self._extract_body(part)
                    if body:
                        break

        # Clean up body
        body = body.strip()
        # Remove excessive whitespace
        body = re.sub(r"\n{3,}", "\n\n", body)

        return body

    def _parse_email_date(self, date_str: str) -> datetime:
        """Parse email date string to datetime.

        Args:
            date_str: Date string from email header

        Returns:
            Parsed datetime
        """
        from email.utils import parsedate_to_datetime

        try:
            return parsedate_to_datetime(date_str)
        except Exception:
            return datetime.now()

    def archive(self, message_id: str) -> bool:
        """Archive an email (remove from inbox).

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId="me", id=message_id, body={"removeLabelIds": ["INBOX"]}
            ).execute()
            logger.info(f"Archived email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to archive email {message_id}: {e}")
            return False

    def delete(self, message_id: str) -> bool:
        """Move email to trash.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().trash(userId="me", id=message_id).execute()
            logger.info(f"Deleted email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to delete email {message_id}: {e}")
            return False

    def add_label(self, message_id: str, label_name: str) -> bool:
        """Add a label to an email.

        Args:
            message_id: Gmail message ID
            label_name: Name of label to add

        Returns:
            True if successful
        """
        try:
            label_id = self._get_or_create_label(label_name)
            if not label_id:
                return False

            self.service.users().messages().modify(
                userId="me", id=message_id, body={"addLabelIds": [label_id]}
            ).execute()
            logger.info(f"Added label '{label_name}' to email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to add label to email {message_id}: {e}")
            return False

    def _get_or_create_label(self, label_name: str) -> Optional[str]:
        """Get label ID, creating it if it doesn't exist.

        Args:
            label_name: Name of label

        Returns:
            Label ID or None if failed
        """
        # Check cache first
        if label_name in self._labels_cache:
            return self._labels_cache[label_name]

        # Refresh cache and check again
        self._refresh_labels_cache()
        if label_name in self._labels_cache:
            return self._labels_cache[label_name]

        # Create new label
        try:
            label = (
                self.service.users()
                .labels()
                .create(
                    userId="me",
                    body={
                        "name": label_name,
                        "labelListVisibility": "labelShow",
                        "messageListVisibility": "show",
                    },
                )
                .execute()
            )
            self._labels_cache[label_name] = label["id"]
            logger.info(f"Created new label: {label_name}")
            return label["id"]
        except HttpError as e:
            logger.error(f"Failed to create label {label_name}: {e}")
            return None

    def star(self, message_id: str) -> bool:
        """Star an email.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId="me", id=message_id, body={"addLabelIds": ["STARRED"]}
            ).execute()
            logger.info(f"Starred email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to star email {message_id}: {e}")
            return False

    def mark_as_read(self, message_id: str) -> bool:
        """Mark email as read.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]}
            ).execute()
            logger.info(f"Marked email {message_id} as read")
            return True
        except HttpError as e:
            logger.error(f"Failed to mark email {message_id} as read: {e}")
            return False

    def get_email_by_id(self, message_id: str) -> Optional[Email]:
        """Get an email by its ID.

        Args:
            message_id: Gmail message ID

        Returns:
            Email object or None if not found
        """
        return self._get_email_details(message_id)
