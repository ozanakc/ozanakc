"""Main email processor orchestrator."""

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import (
    Email,
    ProcessedEmail,
    ActionType,
    AISuggestion,
    Rule,
    NotificationEvent,
    ImportanceLevel,
)
from .gmail_client import GmailClient
from .rule_engine import RuleEngine, TopicMatcher
from .ai_analyzer import AIAnalyzer
from .suggestion_manager import SuggestionManager
from .notification import NotificationService

logger = logging.getLogger(__name__)


class EmailProcessor:
    """Main orchestrator for email processing."""

    def __init__(
        self,
        gmail_client: GmailClient,
        rule_engine: RuleEngine,
        ai_analyzer: AIAnalyzer,
        suggestion_manager: SuggestionManager,
        notification_service: NotificationService,
        topic_matcher: TopicMatcher,
        processed_path: str = "data/processed.json",
    ):
        """Initialize email processor.

        Args:
            gmail_client: Gmail API client
            rule_engine: Rule matching engine
            ai_analyzer: AI email analyzer
            suggestion_manager: Suggestion manager
            notification_service: Notification service
            topic_matcher: Topic matcher for watch topics
            processed_path: Path to processed emails log
        """
        self.gmail = gmail_client
        self.rules = rule_engine
        self.ai = ai_analyzer
        self.suggestions = suggestion_manager
        self.notifications = notification_service
        self.topics = topic_matcher
        self.processed_path = Path(processed_path)

        self._processed_ids: set[str] = set()
        self._processed_log: list[ProcessedEmail] = []
        self._load_processed()

        self._running = False
        self._thread: Optional[threading.Thread] = None

    def _load_processed(self) -> None:
        """Load processed email IDs."""
        if self.processed_path.exists():
            try:
                with open(self.processed_path, "r") as f:
                    data = json.load(f)
                    self._processed_log = [ProcessedEmail.from_dict(p) for p in data]
                    self._processed_ids = {p.email_id for p in self._processed_log}
                logger.info(f"Loaded {len(self._processed_ids)} processed email IDs")
            except Exception as e:
                logger.error(f"Failed to load processed emails: {e}")

    def _save_processed(self) -> None:
        """Save processed emails log."""
        try:
            self.processed_path.parent.mkdir(parents=True, exist_ok=True)
            # Keep only last 1000 entries
            recent = self._processed_log[-1000:]
            with open(self.processed_path, "w") as f:
                json.dump([p.to_dict() for p in recent], f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save processed emails: {e}")

    def _mark_processed(
        self,
        email_id: str,
        rule_id: Optional[str] = None,
        suggestion_id: Optional[str] = None,
        actions: list[str] = None,
        matched_topics: list[str] = None,
    ) -> None:
        """Mark an email as processed.

        Args:
            email_id: Email ID
            rule_id: ID of matched rule (if any)
            suggestion_id: ID of applied suggestion (if any)
            actions: List of actions taken
            matched_topics: List of matched topics
        """
        self._processed_ids.add(email_id)
        self._processed_log.append(
            ProcessedEmail(
                email_id=email_id,
                rule_id=rule_id,
                suggestion_id=suggestion_id,
                actions_taken=actions or [],
                matched_topics=matched_topics or [],
            )
        )
        self._save_processed()

    def process_emails(self, max_emails: int = 20) -> dict:
        """Process unread emails.

        Args:
            max_emails: Maximum emails to process

        Returns:
            Processing statistics
        """
        logger.info("Starting email processing...")

        stats = {
            "total": 0,
            "processed": 0,
            "matched_rules": 0,
            "ai_suggestions": 0,
            "topic_matches": 0,
            "errors": 0,
        }

        try:
            emails = self.gmail.get_unread_emails(max_results=max_emails)
            stats["total"] = len(emails)

            for email in emails:
                if email.id in self._processed_ids:
                    logger.debug(f"Skipping already processed email {email.id}")
                    continue

                try:
                    result = self._process_single_email(email)
                    stats["processed"] += 1

                    if result.get("rule_matched"):
                        stats["matched_rules"] += 1
                    if result.get("ai_suggestion"):
                        stats["ai_suggestions"] += 1
                    if result.get("topics_matched"):
                        stats["topic_matches"] += 1

                except Exception as e:
                    logger.error(f"Error processing email {email.id}: {e}")
                    stats["errors"] += 1

        except Exception as e:
            logger.error(f"Error fetching emails: {e}")
            stats["errors"] += 1

        logger.info(
            f"Processing complete: {stats['processed']}/{stats['total']} emails, "
            f"{stats['matched_rules']} rules matched, "
            f"{stats['ai_suggestions']} AI suggestions"
        )

        return stats

    def _process_single_email(self, email: Email) -> dict:
        """Process a single email.

        Args:
            email: Email to process

        Returns:
            Processing result
        """
        result = {
            "email_id": email.id,
            "rule_matched": False,
            "ai_suggestion": False,
            "topics_matched": [],
            "actions_taken": [],
        }

        # Check for watch topics first
        matched_topics = self.topics.match(email)
        if matched_topics:
            result["topics_matched"] = matched_topics
            self.notifications.notify_new_email(email, matched_topics=matched_topics)
            logger.info(f"Email {email.id} matched topics: {matched_topics}")

        # Try to match a rule
        rule = self.rules.match(email)

        if rule:
            # Execute rule actions
            result["rule_matched"] = True
            actions_taken = self._execute_actions(email, rule.actions)
            result["actions_taken"] = actions_taken

            self._mark_processed(
                email.id,
                rule_id=rule.id,
                actions=actions_taken,
                matched_topics=matched_topics,
            )
            logger.info(f"Email {email.id} matched rule '{rule.name}'")

        else:
            # No rule matched, get AI suggestion
            logger.info(f"No rule matched for email {email.id}, getting AI suggestion")
            rules_summary = self.rules.get_rules_summary()
            suggestion = self.ai.analyze_email(email, rules_summary)

            if suggestion:
                result["ai_suggestion"] = True
                self.suggestions.add_suggestion(suggestion)

                # Don't mark as processed yet - waiting for user approval
                logger.info(
                    f"Created AI suggestion {suggestion.id} for email {email.id}: "
                    f"{suggestion.suggested_action.action_type.value}"
                )
            else:
                # AI failed, just mark as processed to avoid retrying
                self._mark_processed(
                    email.id,
                    actions=["ai_failed"],
                    matched_topics=matched_topics,
                )
                logger.warning(f"AI analysis failed for email {email.id}")

        return result

    def _execute_actions(
        self,
        email: Email,
        actions: list,
    ) -> list[str]:
        """Execute actions on an email.

        Args:
            email: Email to act on
            actions: List of RuleAction objects

        Returns:
            List of action names taken
        """
        taken = []

        for action in actions:
            try:
                if action.action_type == ActionType.ARCHIVE:
                    if self.gmail.archive(email.id):
                        taken.append("archive")

                elif action.action_type == ActionType.DELETE:
                    if self.gmail.delete(email.id):
                        taken.append("delete")

                elif action.action_type == ActionType.LABEL:
                    if action.label_name and self.gmail.add_label(email.id, action.label_name):
                        taken.append(f"label:{action.label_name}")

                elif action.action_type == ActionType.STAR:
                    if self.gmail.star(email.id):
                        taken.append("star")

                elif action.action_type == ActionType.MARK_READ:
                    if self.gmail.mark_as_read(email.id):
                        taken.append("mark_read")

                elif action.action_type == ActionType.SUMMARIZE:
                    summary = self.ai.generate_summary(email)
                    self.notifications.notify_new_email(email, summary=summary)
                    taken.append("summarize")

                elif action.action_type == ActionType.NOTIFY:
                    self.notifications.notify_new_email(email)
                    taken.append("notify")

            except Exception as e:
                logger.error(f"Failed to execute action {action.action_type}: {e}")

        return taken

    def approve_suggestion(self, suggestion_id: str) -> Optional[dict]:
        """Approve a pending suggestion.

        Args:
            suggestion_id: ID of suggestion to approve

        Returns:
            Result dict or None if failed
        """
        suggestion = self.suggestions.approve_suggestion(suggestion_id)
        if not suggestion:
            return None

        result = {
            "suggestion_id": suggestion_id,
            "actions_taken": [],
            "rule_created": False,
        }

        # Get the email (might not exist anymore)
        email = self.gmail.get_email_by_id(suggestion.email_id)

        if email:
            # Execute the suggested action
            actions = self._execute_actions(email, [suggestion.suggested_action])
            result["actions_taken"] = actions

        # Create the suggested rule if provided
        if suggestion.suggested_rule:
            self.rules.add_rule(suggestion.suggested_rule)
            result["rule_created"] = True
            result["rule_id"] = suggestion.suggested_rule.id

        # Mark email as processed
        self._mark_processed(
            suggestion.email_id,
            suggestion_id=suggestion_id,
            actions=result["actions_taken"],
        )

        logger.info(f"Approved suggestion {suggestion_id}")
        return result

    def reject_suggestion(
        self,
        suggestion_id: str,
        reason: Optional[str] = None
    ) -> bool:
        """Reject a pending suggestion.

        Args:
            suggestion_id: ID of suggestion to reject
            reason: Optional reason for rejection

        Returns:
            True if rejected
        """
        suggestion = self.suggestions.reject_suggestion(suggestion_id, reason)
        if suggestion:
            # Mark email as processed so we don't retry
            self._mark_processed(
                suggestion.email_id,
                suggestion_id=suggestion_id,
                actions=["rejected"],
            )
            return True
        return False

    def get_recent_processed(self, limit: int = 50) -> list[dict]:
        """Get recently processed emails.

        Args:
            limit: Maximum number to return

        Returns:
            List of processed email records
        """
        recent = self._processed_log[-limit:]
        recent.reverse()  # Most recent first
        return [p.to_dict() for p in recent]

    def start_polling(self, interval_seconds: int = 60) -> None:
        """Start background polling for emails.

        Args:
            interval_seconds: Seconds between polls
        """
        if self._running:
            logger.warning("Polling already running")
            return

        self._running = True
        self._thread = threading.Thread(
            target=self._poll_loop,
            args=(interval_seconds,),
            daemon=True,
        )
        self._thread.start()
        logger.info(f"Started email polling every {interval_seconds} seconds")

    def stop_polling(self) -> None:
        """Stop background polling."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Stopped email polling")

    def _poll_loop(self, interval: int) -> None:
        """Background polling loop.

        Args:
            interval: Seconds between polls
        """
        while self._running:
            try:
                self.process_emails()
            except Exception as e:
                logger.error(f"Error in poll loop: {e}")

            # Sleep in small increments to allow quick shutdown
            for _ in range(interval):
                if not self._running:
                    break
                time.sleep(1)

    def is_running(self) -> bool:
        """Check if polling is running.

        Returns:
            True if polling is active
        """
        return self._running

    def get_stats(self) -> dict:
        """Get processing statistics.

        Returns:
            Statistics dict
        """
        suggestion_stats = self.suggestions.get_stats()

        return {
            "processed_count": len(self._processed_ids),
            "rules_count": len(self.rules.get_all_rules()),
            "suggestions": suggestion_stats,
            "is_polling": self._running,
        }
