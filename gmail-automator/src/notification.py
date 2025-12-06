"""Notification system for alerts and updates."""

import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

import requests

from .models import ImportanceLevel, NotificationMessage

logger = logging.getLogger(__name__)


class NotificationHandler(ABC):
    """Abstract base class for notification handlers."""

    @abstractmethod
    def send(self, message: NotificationMessage) -> bool:
        """
        Send a notification.

        Args:
            message: Notification to send

        Returns:
            True if successful
        """
        pass


class ConsoleNotificationHandler(NotificationHandler):
    """Handler that prints notifications to console."""

    def __init__(self):
        self.enabled = True

    def send(self, message: NotificationMessage) -> bool:
        """Print notification to console."""
        if not self.enabled:
            return False

        priority_icons = {
            ImportanceLevel.LOW: "📋",
            ImportanceLevel.MEDIUM: "📧",
            ImportanceLevel.HIGH: "⚠️",
            ImportanceLevel.CRITICAL: "🚨",
        }

        priority = message.priority
        if isinstance(priority, str):
            priority = ImportanceLevel(priority)

        icon = priority_icons.get(priority, "📧")
        timestamp = message.timestamp.strftime("%H:%M:%S")

        print(f"\n{'='*60}")
        print(f"{icon} [{timestamp}] {message.title}")
        print(f"-" * 60)
        print(message.body)
        if message.topic:
            print(f"\n🏷️  Topic: {message.topic}")
        print(f"{'='*60}\n")

        return True


class WebhookNotificationHandler(NotificationHandler):
    """Handler that sends notifications via webhook (Slack/Teams compatible)."""

    def __init__(self, webhook_url: str):
        """
        Initialize webhook handler.

        Args:
            webhook_url: URL to POST notifications to
        """
        self.webhook_url = webhook_url

    def send(self, message: NotificationMessage) -> bool:
        """Send notification via webhook."""
        if not self.webhook_url:
            return False

        try:
            # Format for Slack-compatible webhook
            payload = {
                "text": f"*{message.title}*\n{message.body}",
                "attachments": [
                    {
                        "color": self._get_color(message.priority),
                        "fields": [
                            {
                                "title": "Priority",
                                "value": message.priority.value if hasattr(message.priority, 'value') else message.priority,
                                "short": True,
                            }
                        ],
                        "ts": int(message.timestamp.timestamp()),
                    }
                ],
            }

            if message.topic:
                payload["attachments"][0]["fields"].append({
                    "title": "Topic",
                    "value": message.topic,
                    "short": True,
                })

            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10,
            )
            response.raise_for_status()

            logger.debug(f"Webhook notification sent: {message.title}")
            return True

        except requests.RequestException as e:
            logger.error(f"Failed to send webhook notification: {e}")
            return False

    def _get_color(self, priority: ImportanceLevel) -> str:
        """Get color code for priority level."""
        if isinstance(priority, str):
            priority = ImportanceLevel(priority)

        colors = {
            ImportanceLevel.LOW: "#36a64f",  # Green
            ImportanceLevel.MEDIUM: "#2196F3",  # Blue
            ImportanceLevel.HIGH: "#ff9800",  # Orange
            ImportanceLevel.CRITICAL: "#f44336",  # Red
        }
        return colors.get(priority, "#808080")


class TelegramNotificationHandler(NotificationHandler):
    """Handler that sends notifications via Telegram bot."""

    def __init__(self, bot_token: str, chat_id: str):
        """
        Initialize Telegram handler.

        Args:
            bot_token: Telegram bot token from BotFather
            chat_id: Chat ID to send messages to
        """
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = f"https://api.telegram.org/bot{bot_token}"

    def send(self, message: NotificationMessage) -> bool:
        """Send notification via Telegram."""
        if not self.bot_token or not self.chat_id:
            return False

        try:
            priority_emoji = {
                ImportanceLevel.LOW: "📋",
                ImportanceLevel.MEDIUM: "📧",
                ImportanceLevel.HIGH: "⚠️",
                ImportanceLevel.CRITICAL: "🚨",
            }

            priority = message.priority
            if isinstance(priority, str):
                priority = ImportanceLevel(priority)

            emoji = priority_emoji.get(priority, "📧")

            # Format message for Telegram (supports Markdown)
            text = f"{emoji} *{self._escape_markdown(message.title)}*\n\n"
            text += self._escape_markdown(message.body)

            if message.topic:
                text += f"\n\n🏷️ Topic: _{self._escape_markdown(message.topic)}_"

            response = requests.post(
                f"{self.api_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": "Markdown",
                },
                timeout=10,
            )
            response.raise_for_status()

            logger.debug(f"Telegram notification sent: {message.title}")
            return True

        except requests.RequestException as e:
            logger.error(f"Failed to send Telegram notification: {e}")
            return False

    def _escape_markdown(self, text: str) -> str:
        """Escape special Markdown characters."""
        special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        for char in special_chars:
            text = text.replace(char, f'\\{char}')
        return text


class NotificationService:
    """Service for managing and sending notifications."""

    def __init__(
        self,
        console_enabled: bool = True,
        webhook_url: Optional[str] = None,
        telegram_bot_token: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
    ):
        """
        Initialize notification service with handlers.

        Args:
            console_enabled: Enable console notifications
            webhook_url: Optional webhook URL
            telegram_bot_token: Optional Telegram bot token
            telegram_chat_id: Optional Telegram chat ID
        """
        self.handlers: list[NotificationHandler] = []

        if console_enabled:
            self.handlers.append(ConsoleNotificationHandler())

        if webhook_url:
            self.handlers.append(WebhookNotificationHandler(webhook_url))

        if telegram_bot_token and telegram_chat_id:
            self.handlers.append(TelegramNotificationHandler(
                telegram_bot_token,
                telegram_chat_id,
            ))

        logger.info(f"Notification service initialized with {len(self.handlers)} handlers")

    def notify(
        self,
        title: str,
        body: str,
        priority: ImportanceLevel = ImportanceLevel.MEDIUM,
        email_id: Optional[str] = None,
        topic: Optional[str] = None,
    ) -> None:
        """
        Send a notification through all handlers.

        Args:
            title: Notification title
            body: Notification body
            priority: Importance level
            email_id: Optional related email ID
            topic: Optional topic that triggered the notification
        """
        message = NotificationMessage(
            title=title,
            body=body,
            email_id=email_id,
            priority=priority,
            topic=topic,
            timestamp=datetime.now(),
        )

        for handler in self.handlers:
            try:
                handler.send(message)
            except Exception as e:
                logger.error(f"Handler {type(handler).__name__} failed: {e}")

    def notify_new_suggestion(
        self,
        email_subject: str,
        suggested_action: str,
        summary: str,
    ) -> None:
        """
        Notify about a new AI suggestion pending review.

        Args:
            email_subject: Subject of the email
            suggested_action: What action was suggested
            summary: AI summary of the email
        """
        self.notify(
            title="New AI Suggestion Pending",
            body=f"Email: {email_subject}\nSuggested Action: {suggested_action}\nSummary: {summary}",
            priority=ImportanceLevel.MEDIUM,
        )

    def notify_topic_match(
        self,
        email_subject: str,
        sender: str,
        matched_topics: list[str],
        preview: str,
    ) -> None:
        """
        Notify about an email matching watched topics.

        Args:
            email_subject: Subject of the email
            sender: Email sender
            matched_topics: List of matched topics
            preview: Email body preview
        """
        topics_str = ", ".join(matched_topics)
        self.notify(
            title=f"🎯 Topic Alert: {topics_str}",
            body=f"From: {sender}\nSubject: {email_subject}\n\n{preview[:200]}...",
            priority=ImportanceLevel.HIGH,
            topic=topics_str,
        )

    def notify_processing_error(self, error: str, email_subject: Optional[str] = None) -> None:
        """
        Notify about a processing error.

        Args:
            error: Error message
            email_subject: Optional email subject that caused the error
        """
        body = f"Error: {error}"
        if email_subject:
            body = f"Email: {email_subject}\n{body}"

        self.notify(
            title="Email Processing Error",
            body=body,
            priority=ImportanceLevel.HIGH,
        )

    def notify_rule_created(self, rule_name: str, created_by: str) -> None:
        """
        Notify about a new rule being created.

        Args:
            rule_name: Name of the created rule
            created_by: Who created the rule (user/ai)
        """
        self.notify(
            title="New Rule Created",
            body=f"Rule '{rule_name}' was created by {created_by}",
            priority=ImportanceLevel.LOW,
        )
