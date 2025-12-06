"""Gmail API client for email operations."""

import base64
import logging
import os
import pickle
import re
from datetime import datetime
from email.utils import parseaddr
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .models import EmailMessage

logger = logging.getLogger(__name__)


class GmailClient:
    """Client for interacting with Gmail API."""

    def __init__(
        self,
        credentials_path: str,
        token_path: str,
        scopes: Optional[list[str]] = None,
    ):
        """
        Initialize Gmail client.

        Args:
            credentials_path: Path to OAuth2 credentials.json from Google Cloud
            token_path: Path to store/load OAuth token
            scopes: Gmail API scopes required
        """
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.scopes = scopes or [
            'https://www.googleapis.com/auth/gmail.modify',
            'https://www.googleapis.com/auth/gmail.labels',
        ]
        self._service = None
        self._label_cache: dict[str, str] = {}  # name -> id mapping

    def authenticate(self) -> None:
        """
        Authenticate with Gmail API using OAuth2.

        On first run, this will open a browser for authorization.
        Subsequently, it will use the stored token.
        """
        creds = None

        # Load existing token
        if os.path.exists(self.token_path):
            with open(self.token_path, 'rb') as token:
                creds = pickle.load(token)

        # If no valid credentials, get new ones
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing expired credentials...")
                creds.refresh(Request())
            else:
                if not os.path.exists(self.credentials_path):
                    raise FileNotFoundError(
                        f"Credentials file not found: {self.credentials_path}\n"
                        "Please download credentials.json from Google Cloud Console.\n"
                        "See README.md for setup instructions."
                    )
                logger.info("Starting OAuth2 flow - browser will open for authorization...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_path, self.scopes
                )
                creds = flow.run_local_server(port=0)

            # Save credentials for next run
            os.makedirs(os.path.dirname(self.token_path), exist_ok=True)
            with open(self.token_path, 'wb') as token:
                pickle.dump(creds, token)
            logger.info("Credentials saved successfully")

        # Build service
        self._service = build('gmail', 'v1', credentials=creds)
        logger.info("Gmail API client authenticated successfully")

        # Cache labels
        self._refresh_label_cache()

    def _refresh_label_cache(self) -> None:
        """Refresh the label name to ID cache."""
        try:
            results = self._service.users().labels().list(userId='me').execute()
            labels = results.get('labels', [])
            self._label_cache = {label['name']: label['id'] for label in labels}
            logger.debug(f"Cached {len(self._label_cache)} labels")
        except HttpError as e:
            logger.error(f"Failed to refresh label cache: {e}")

    @property
    def service(self):
        """Get Gmail service, authenticating if needed."""
        if self._service is None:
            self.authenticate()
        return self._service

    def get_unread_emails(self, max_results: int = 20) -> list[EmailMessage]:
        """
        Fetch unread emails from inbox.

        Args:
            max_results: Maximum number of emails to fetch

        Returns:
            List of EmailMessage objects
        """
        try:
            # Query for unread emails in inbox
            results = self.service.users().messages().list(
                userId='me',
                q='is:unread in:inbox',
                maxResults=max_results
            ).execute()

            messages = results.get('messages', [])
            logger.info(f"Found {len(messages)} unread emails")

            emails = []
            for msg in messages:
                email = self._get_email_details(msg['id'])
                if email:
                    emails.append(email)

            return emails

        except HttpError as e:
            logger.error(f"Failed to fetch emails: {e}")
            return []

    def _get_email_details(self, message_id: str) -> Optional[EmailMessage]:
        """
        Get full details of an email.

        Args:
            message_id: Gmail message ID

        Returns:
            EmailMessage object or None if failed
        """
        try:
            msg = self.service.users().messages().get(
                userId='me',
                id=message_id,
                format='full'
            ).execute()

            headers = {h['name'].lower(): h['value'] for h in msg['payload'].get('headers', [])}

            # Parse sender
            sender_raw = headers.get('from', '')
            sender_name, sender_email = parseaddr(sender_raw)
            if not sender_name:
                sender_name = sender_email.split('@')[0] if sender_email else 'Unknown'

            # Parse date
            date_str = headers.get('date', '')
            received_at = self._parse_date(date_str)

            # Get body
            body_text = self._extract_body(msg['payload'])

            # Get labels
            label_ids = msg.get('labelIds', [])

            email = EmailMessage(
                id=message_id,
                thread_id=msg.get('threadId', ''),
                sender=sender_raw,
                sender_email=sender_email.lower() if sender_email else '',
                sender_name=sender_name,
                subject=headers.get('subject', '(No Subject)'),
                body_preview=body_text[:500] if body_text else '',
                body_text=body_text,
                received_at=received_at,
                labels=label_ids,
                is_read='UNREAD' not in label_ids,
                is_starred='STARRED' in label_ids,
                snippet=msg.get('snippet', ''),
            )

            return email

        except HttpError as e:
            logger.error(f"Failed to get email details for {message_id}: {e}")
            return None

    def _extract_body(self, payload: dict) -> str:
        """
        Extract text body from email payload.

        Args:
            payload: Gmail message payload

        Returns:
            Plain text body content
        """
        body = ''

        if 'body' in payload and payload['body'].get('data'):
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8', errors='ignore')
        elif 'parts' in payload:
            for part in payload['parts']:
                if part['mimeType'] == 'text/plain':
                    if 'data' in part.get('body', {}):
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        break
                elif part['mimeType'] == 'multipart/alternative':
                    body = self._extract_body(part)
                    if body:
                        break

        # If no plain text, try HTML and strip tags
        if not body and 'parts' in payload:
            for part in payload['parts']:
                if part['mimeType'] == 'text/html':
                    if 'data' in part.get('body', {}):
                        html = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        body = self._strip_html(html)
                        break

        return body.strip()

    def _strip_html(self, html: str) -> str:
        """Strip HTML tags from content."""
        # Remove style and script blocks
        html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL | re.IGNORECASE)
        html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
        # Remove HTML tags
        html = re.sub(r'<[^>]+>', ' ', html)
        # Normalize whitespace
        html = re.sub(r'\s+', ' ', html)
        return html.strip()

    def _parse_date(self, date_str: str) -> datetime:
        """Parse email date string to datetime."""
        from email.utils import parsedate_to_datetime
        try:
            return parsedate_to_datetime(date_str)
        except (TypeError, ValueError):
            return datetime.now()

    # ==================== Email Actions ====================

    def archive(self, message_id: str) -> bool:
        """
        Archive an email (remove from inbox).

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'removeLabelIds': ['INBOX']}
            ).execute()
            logger.info(f"Archived email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to archive email {message_id}: {e}")
            return False

    def delete(self, message_id: str) -> bool:
        """
        Move email to trash.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().trash(
                userId='me',
                id=message_id
            ).execute()
            logger.info(f"Deleted email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to delete email {message_id}: {e}")
            return False

    def add_label(self, message_id: str, label_name: str) -> bool:
        """
        Add a label to an email. Creates the label if it doesn't exist.

        Args:
            message_id: Gmail message ID
            label_name: Name of the label

        Returns:
            True if successful
        """
        try:
            label_id = self._get_or_create_label(label_name)
            if not label_id:
                return False

            self.service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'addLabelIds': [label_id]}
            ).execute()
            logger.info(f"Added label '{label_name}' to email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to add label to email {message_id}: {e}")
            return False

    def _get_or_create_label(self, label_name: str) -> Optional[str]:
        """
        Get label ID, creating the label if it doesn't exist.

        Args:
            label_name: Name of the label

        Returns:
            Label ID or None if failed
        """
        # Check cache first
        if label_name in self._label_cache:
            return self._label_cache[label_name]

        # Refresh cache and check again
        self._refresh_label_cache()
        if label_name in self._label_cache:
            return self._label_cache[label_name]

        # Create new label
        try:
            label = self.service.users().labels().create(
                userId='me',
                body={
                    'name': label_name,
                    'labelListVisibility': 'labelShow',
                    'messageListVisibility': 'show'
                }
            ).execute()
            label_id = label['id']
            self._label_cache[label_name] = label_id
            logger.info(f"Created new label: {label_name}")
            return label_id
        except HttpError as e:
            logger.error(f"Failed to create label '{label_name}': {e}")
            return None

    def star(self, message_id: str) -> bool:
        """
        Star an email.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'addLabelIds': ['STARRED']}
            ).execute()
            logger.info(f"Starred email {message_id}")
            return True
        except HttpError as e:
            logger.error(f"Failed to star email {message_id}: {e}")
            return False

    def mark_as_read(self, message_id: str) -> bool:
        """
        Mark an email as read.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'removeLabelIds': ['UNREAD']}
            ).execute()
            logger.info(f"Marked email {message_id} as read")
            return True
        except HttpError as e:
            logger.error(f"Failed to mark email {message_id} as read: {e}")
            return False

    def mark_as_unread(self, message_id: str) -> bool:
        """
        Mark an email as unread.

        Args:
            message_id: Gmail message ID

        Returns:
            True if successful
        """
        try:
            self.service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'addLabelIds': ['UNREAD']}
            ).execute()
            logger.info(f"Marked email {message_id} as unread")
            return True
        except HttpError as e:
            logger.error(f"Failed to mark email {message_id} as unread: {e}")
            return False

    def get_email_by_id(self, message_id: str) -> Optional[EmailMessage]:
        """
        Get a specific email by ID.

        Args:
            message_id: Gmail message ID

        Returns:
            EmailMessage or None
        """
        return self._get_email_details(message_id)

    def get_labels(self) -> list[dict]:
        """
        Get all labels.

        Returns:
            List of label dictionaries
        """
        try:
            results = self.service.users().labels().list(userId='me').execute()
            return results.get('labels', [])
        except HttpError as e:
            logger.error(f"Failed to get labels: {e}")
            return []
