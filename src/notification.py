"""Notification system for email alerts."""

import json
import logging
from abc import ABC, abstractmethod
from typing import Optional

import requests

from .models import NotificationEvent, ImportanceLevel

logger = logging.getLogger(__name__)


class NotificationHandler(ABC):
    """Abstract base class for notification handlers."""

    @abstractmethod
    def send(self, event: NotificationEvent) -> bool:
        """Send a notification.

        Args:
            event: Notification event to send

        Returns:
            True if sent successfully
        """
        pass


class ConsoleNotificationHandler(NotificationHandler):
    """Notification handler that prints to console."""

    def __init__(self):
        """Initialize console handler."""
        self.importance_symbols = {
            ImportanceLevel.LOW: "📬",
            ImportanceLevel.MEDIUM: "📧",
            ImportanceLevel.HIGH: "📨",
            ImportanceLevel.CRITICAL: "🚨",
        }

    def send(self, event: NotificationEvent) -> bool:
        """Print notification to console.

        Args:
            event: Notification event

        Returns:
            Always True
        """
        symbol = self.importance_symbols.get(event.importance, "📧")
        print(f"\n{'='*60}")
        print(f"{symbol} {event.title}")
        print(f"{'='*60}")
        print(event.message)

        if event.email:
            print(f"\nFrom: {event.email.sender} <{event.email.sender_email}>")
            print(f"Subject: {event.email.subject}")

        if event.matched_topics:
            print(f"\nMatched topics: {', '.join(event.matched_topics)}")

        print(f"{'='*60}\n")
        return True


class WebhookNotificationHandler(NotificationHandler):
    """Notification handler that sends to a webhook URL."""

    def __init__(self, webhook_url: str):
        """Initialize webhook handler.

        Args:
            webhook_url: URL to send notifications to
        """
        self.webhook_url = webhook_url

    def send(self, event: NotificationEvent) -> bool:
        """Send notification to webhook.

        Args:
            event: Notification event

        Returns:
            True if sent successfully
        """
        try:
            payload = {
                "title": event.title,
                "message": event.message,
                "importance": event.importance.value,
                "matched_topics": event.matched_topics,
            }

            if event.email:
                payload["email"] = {
                    "from": event.email.sender,
                    "from_email": event.email.sender_email,
                    "subject": event.email.subject,
                    "preview": event.email.body_preview[:200],
                }

            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10,
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
            logger.info(f"Sent webhook notification: {event.title}")
            return True

        except requests.RequestException as e:
            logger.error(f"Failed to send webhook notification: {e}")
            return False


class SlackNotificationHandler(NotificationHandler):
    """Notification handler for Slack webhooks."""

    def __init__(self, webhook_url: str):
        """Initialize Slack handler.

        Args:
            webhook_url: Slack incoming webhook URL
        """
        self.webhook_url = webhook_url
        self.importance_emojis = {
            ImportanceLevel.LOW: ":email:",
            ImportanceLevel.MEDIUM: ":incoming_envelope:",
            ImportanceLevel.HIGH: ":mailbox_with_mail:",
            ImportanceLevel.CRITICAL: ":rotating_light:",
        }

    def send(self, event: NotificationEvent) -> bool:
        """Send notification to Slack.

        Args:
            event: Notification event

        Returns:
            True if sent successfully
        """
        try:
            emoji = self.importance_emojis.get(event.importance, ":email:")

            blocks = [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": f"{emoji} {event.title}",
                    },
                },
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": event.message,
                    },
                },
            ]

            if event.email:
                blocks.append({
                    "type": "section",
                    "fields": [
                        {
                            "type": "mrkdwn",
                            "text": f"*From:*\n{event.email.sender}",
                        },
                        {
                            "type": "mrkdwn",
                            "text": f"*Subject:*\n{event.email.subject}",
                        },
                    ],
                })

            if event.matched_topics:
                blocks.append({
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": f"Matched topics: {', '.join(event.matched_topics)}",
                        },
                    ],
                })

            payload = {"blocks": blocks}

            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10,
            )
            response.raise_for_status()
            logger.info(f"Sent Slack notification: {event.title}")
            return True

        except requests.RequestException as e:
            logger.error(f"Failed to send Slack notification: {e}")
            return False


class TelegramNotificationHandler(NotificationHandler):
    """Notification handler for Telegram bot."""

    def __init__(self, bot_token: str, chat_id: str):
        """Initialize Telegram handler.

        Args:
            bot_token: Telegram bot token
            chat_id: Chat ID to send messages to
        """
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self.importance_emojis = {
            ImportanceLevel.LOW: "📬",
            ImportanceLevel.MEDIUM: "📧",
            ImportanceLevel.HIGH: "📨",
            ImportanceLevel.CRITICAL: "🚨",
        }

    def send(self, event: NotificationEvent) -> bool:
        """Send notification to Telegram.

        Args:
            event: Notification event

        Returns:
            True if sent successfully
        """
        try:
            emoji = self.importance_emojis.get(event.importance, "📧")

            lines = [
                f"{emoji} *{self._escape_markdown(event.title)}*",
                "",
                self._escape_markdown(event.message),
            ]

            if event.email:
                lines.extend([
                    "",
                    f"*From:* {self._escape_markdown(event.email.sender)}",
                    f"*Subject:* {self._escape_markdown(event.email.subject)}",
                ])

            if event.matched_topics:
                topics = ", ".join(event.matched_topics)
                lines.append(f"\n_Matched topics: {self._escape_markdown(topics)}_")

            text = "\n".join(lines)

            response = requests.post(
                self.api_url,
                json={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": "Markdown",
                },
                timeout=10,
            )
            response.raise_for_status()
            logger.info(f"Sent Telegram notification: {event.title}")
            return True

        except requests.RequestException as e:
            logger.error(f"Failed to send Telegram notification: {e}")
            return False

    def _escape_markdown(self, text: str) -> str:
        """Escape special Markdown characters.

        Args:
            text: Text to escape

        Returns:
            Escaped text
        """
        special_chars = ["_", "*", "[", "]", "(", ")", "~", "`", ">", "#", "+", "-", "=", "|", "{", "}", ".", "!"]
        for char in special_chars:
            text = text.replace(char, f"\\{char}")
        return text


class NotificationService:
    """Service for managing and sending notifications."""

    def __init__(
        self,
        webhook_url: Optional[str] = None,
        telegram_bot_token: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
    ):
        """Initialize notification service.

        Args:
            webhook_url: Optional webhook URL
            telegram_bot_token: Optional Telegram bot token
            telegram_chat_id: Optional Telegram chat ID
        """
        self.handlers: list[NotificationHandler] = []

        # Always add console handler
        self.handlers.append(ConsoleNotificationHandler())

        # Add webhook handler if configured
        if webhook_url:
            # Detect Slack webhooks
            if "hooks.slack.com" in webhook_url:
                self.handlers.append(SlackNotificationHandler(webhook_url))
            else:
                self.handlers.append(WebhookNotificationHandler(webhook_url))
            logger.info("Webhook notifications enabled")

        # Add Telegram handler if configured
        if telegram_bot_token and telegram_chat_id:
            self.handlers.append(
                TelegramNotificationHandler(telegram_bot_token, telegram_chat_id)
            )
            logger.info("Telegram notifications enabled")

    def notify(self, event: NotificationEvent) -> bool:
        """Send notification through all handlers.

        Args:
            event: Notification event

        Returns:
            True if at least one handler succeeded
        """
        success = False
        for handler in self.handlers:
            try:
                if handler.send(event):
                    success = True
            except Exception as e:
                logger.error(f"Handler {handler.__class__.__name__} failed: {e}")

        return success

    def notify_new_email(
        self,
        email,
        matched_topics: list[str] = None,
        summary: Optional[str] = None,
    ) -> bool:
        """Send notification about a new email.

        Args:
            email: Email object
            matched_topics: List of matched watch topics
            summary: Optional AI summary

        Returns:
            True if notification sent
        """
        if matched_topics:
            title = f"Email matches: {', '.join(matched_topics)}"
            importance = ImportanceLevel.HIGH
        else:
            title = "New email notification"
            importance = ImportanceLevel.MEDIUM

        message = summary or email.body_preview[:200]

        event = NotificationEvent(
            title=title,
            message=message,
            email=email,
            matched_topics=matched_topics or [],
            importance=importance,
        )

        return self.notify(event)

    def notify_suggestion(self, suggestion) -> bool:
        """Send notification about a new AI suggestion.

        Args:
            suggestion: AISuggestion object

        Returns:
            True if notification sent
        """
        event = NotificationEvent(
            title="New AI suggestion pending",
            message=f"Action: {suggestion.suggested_action.action_type.value}\n"
                    f"Summary: {suggestion.summary}\n"
                    f"Category: {suggestion.category.value}",
            importance=ImportanceLevel.MEDIUM,
        )

        return self.notify(event)
