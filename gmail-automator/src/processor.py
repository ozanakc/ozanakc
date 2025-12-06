"""Main email processor orchestrator."""

import logging
import os
import threading
import time
from datetime import datetime
from typing import Optional

import yaml

from .ai_analyzer import AIAnalyzer
from .gmail_client import GmailClient
from .models import (
    ActionType,
    DataStore,
    EmailMessage,
    ProcessedEmail,
    Rule,
)
from .notification import NotificationService
from .rule_engine import RuleEngine
from .suggestion_manager import SuggestionManager

logger = logging.getLogger(__name__)


class EmailProcessor:
    """Main orchestrator for email processing."""

    def __init__(self, config_path: str = "config.yaml"):
        """
        Initialize email processor with configuration.

        Args:
            config_path: Path to configuration file
        """
        self.config = self._load_config(config_path)
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # Initialize components
        self._init_components()

    def _load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file."""
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)

        # Resolve environment variables
        config = self._resolve_env_vars(config)

        return config

    def _resolve_env_vars(self, config: dict) -> dict:
        """Recursively resolve ${VAR} patterns in config."""
        if isinstance(config, dict):
            return {k: self._resolve_env_vars(v) for k, v in config.items()}
        elif isinstance(config, list):
            return [self._resolve_env_vars(v) for v in config]
        elif isinstance(config, str) and config.startswith('${') and config.endswith('}'):
            var_name = config[2:-1]
            return os.environ.get(var_name, '')
        return config

    def _init_components(self) -> None:
        """Initialize all components."""
        # Data store
        storage_config = self.config.get('storage', {})
        self.data_store = DataStore(
            rules_path=storage_config.get('rules_path', 'data/rules.json'),
            suggestions_path=storage_config.get('suggestions_path', 'data/suggestions.json'),
            processed_path=storage_config.get('processed_path', 'data/processed.json'),
        )

        # Gmail client
        gmail_config = self.config.get('gmail', {})
        self.gmail_client = GmailClient(
            credentials_path=gmail_config.get('credentials_path', 'credentials.json'),
            token_path=gmail_config.get('token_path', 'data/token.pickle'),
            scopes=gmail_config.get('scopes'),
        )

        # Rule engine
        self.rule_engine = RuleEngine(self.data_store)

        # AI analyzer
        anthropic_config = self.config.get('anthropic', {})
        api_key = anthropic_config.get('api_key', '')
        if api_key:
            self.ai_analyzer = AIAnalyzer(
                api_key=api_key,
                model=anthropic_config.get('model', 'claude-sonnet-4-20250514'),
                max_tokens=anthropic_config.get('max_tokens', 1024),
            )
        else:
            self.ai_analyzer = None
            logger.warning("No Anthropic API key configured - AI analysis disabled")

        # Suggestion manager
        self.suggestion_manager = SuggestionManager(
            self.data_store,
            self.rule_engine,
            self.gmail_client,
        )

        # Notification service
        notif_config = self.config.get('notifications', {})
        self.notification_service = NotificationService(
            console_enabled=notif_config.get('console_enabled', True),
            webhook_url=notif_config.get('webhook_url'),
            telegram_bot_token=notif_config.get('telegram_bot_token'),
            telegram_chat_id=notif_config.get('telegram_chat_id'),
        )

        # Watch topics
        self.watch_topics = self.config.get('watch_topics', [])

        logger.info("Email processor initialized successfully")

    def authenticate(self) -> None:
        """Authenticate with Gmail API."""
        self.gmail_client.authenticate()

    def process_emails(self, max_emails: Optional[int] = None) -> dict:
        """
        Process unread emails.

        Args:
            max_emails: Maximum emails to process (uses config if not specified)

        Returns:
            Processing statistics
        """
        if max_emails is None:
            max_emails = self.config.get('gmail', {}).get('max_emails_per_poll', 20)

        stats = {
            'processed': 0,
            'matched_rules': 0,
            'ai_suggestions': 0,
            'topic_alerts': 0,
            'errors': 0,
        }

        try:
            # Fetch unread emails
            emails = self.gmail_client.get_unread_emails(max_results=max_emails)
            logger.info(f"Found {len(emails)} unread emails to process")

            for email in emails:
                try:
                    result = self._process_single_email(email)
                    stats['processed'] += 1

                    if result.get('matched_rule'):
                        stats['matched_rules'] += 1
                    if result.get('ai_suggestion'):
                        stats['ai_suggestions'] += 1
                    if result.get('topic_alert'):
                        stats['topic_alerts'] += 1

                except Exception as e:
                    logger.error(f"Error processing email '{email.subject}': {e}")
                    stats['errors'] += 1
                    self.notification_service.notify_processing_error(
                        str(e), email.subject
                    )

        except Exception as e:
            logger.error(f"Error fetching emails: {e}")
            stats['errors'] += 1

        logger.info(f"Processing complete: {stats}")
        return stats

    def _process_single_email(self, email: EmailMessage) -> dict:
        """
        Process a single email.

        Args:
            email: Email to process

        Returns:
            Processing result
        """
        result = {
            'matched_rule': None,
            'ai_suggestion': None,
            'topic_alert': False,
            'actions_taken': [],
        }

        # Check if already processed
        if self.data_store.is_processed(email.id):
            logger.debug(f"Skipping already processed email: {email.id}")
            return result

        logger.info(f"Processing email: {email.subject[:50]}...")

        # Check for watched topics first
        matched_topics = self.rule_engine.check_watch_topics(email, self.watch_topics)
        if matched_topics:
            result['topic_alert'] = True
            self.notification_service.notify_topic_match(
                email.subject,
                email.sender,
                matched_topics,
                email.body_preview,
            )

        # Try to match a rule
        matched_rule = self.rule_engine.match_email(email)

        if matched_rule:
            result['matched_rule'] = matched_rule.id
            actions_taken = self._execute_rule_actions(email, matched_rule)
            result['actions_taken'] = actions_taken
        elif self.ai_analyzer:
            # No rule matched - use AI to analyze
            suggestion = self._get_ai_suggestion(email)
            if suggestion:
                result['ai_suggestion'] = suggestion.id
                self.notification_service.notify_new_suggestion(
                    email.subject,
                    suggestion.suggested_action.value,
                    suggestion.summary,
                )

        # Record as processed
        processed = ProcessedEmail(
            email_id=email.id,
            subject=email.subject,
            sender=email.sender,
            processed_at=datetime.now(),
            matched_rule_id=result['matched_rule'],
            actions_taken=result['actions_taken'],
            ai_suggestion_id=result['ai_suggestion'],
            watch_topics_matched=matched_topics,
        )
        self.data_store.add_processed(processed)

        return result

    def _execute_rule_actions(self, email: EmailMessage, rule: Rule) -> list[str]:
        """
        Execute all actions from a matched rule.

        Args:
            email: Email to act on
            rule: Matched rule

        Returns:
            List of actions taken
        """
        actions_taken = []

        for action in rule.actions:
            try:
                action_type = action.action_type
                if isinstance(action_type, str):
                    action_type = ActionType(action_type)

                success = False

                if action_type == ActionType.ARCHIVE:
                    success = self.gmail_client.archive(email.id)

                elif action_type == ActionType.DELETE:
                    success = self.gmail_client.delete(email.id)

                elif action_type == ActionType.LABEL:
                    if action.label_name:
                        success = self.gmail_client.add_label(email.id, action.label_name)

                elif action_type == ActionType.STAR:
                    success = self.gmail_client.star(email.id)

                elif action_type == ActionType.MARK_READ:
                    success = self.gmail_client.mark_as_read(email.id)

                elif action_type == ActionType.SUMMARIZE:
                    if self.ai_analyzer:
                        summary = self.ai_analyzer.generate_email_summary(email)
                        self.notification_service.notify(
                            title=f"Email Summary: {email.subject[:40]}",
                            body=summary,
                        )
                        success = True

                elif action_type == ActionType.NOTIFY:
                    topic = action.notification_topic or "Email Alert"
                    self.notification_service.notify(
                        title=f"{topic}: {email.subject[:40]}",
                        body=f"From: {email.sender}\n\n{email.body_preview[:300]}",
                        topic=topic,
                    )
                    success = True

                elif action_type == ActionType.NONE:
                    success = True

                if success:
                    actions_taken.append(action_type.value)
                    logger.info(f"Executed action {action_type.value} on email {email.id}")

            except Exception as e:
                logger.error(f"Error executing action {action.action_type}: {e}")

        return actions_taken

    def _get_ai_suggestion(self, email: EmailMessage):
        """
        Get AI suggestion for an email.

        Args:
            email: Email to analyze

        Returns:
            AISuggestion or None
        """
        try:
            # Get existing rules summary for context
            rules_summary = self.rule_engine.get_rules_summary()

            # Analyze with AI
            suggestion = self.ai_analyzer.analyze_email(email, rules_summary)

            if suggestion:
                self.suggestion_manager.add_suggestion(suggestion)
                return suggestion

        except Exception as e:
            logger.error(f"Error getting AI suggestion: {e}")

        return None

    # ==================== Background Processing ====================

    def start_background_processing(self) -> None:
        """Start background email polling."""
        if self._running:
            logger.warning("Background processing already running")
            return

        self._running = True
        self._thread = threading.Thread(target=self._background_loop, daemon=True)
        self._thread.start()
        logger.info("Background email processing started")

    def stop_background_processing(self) -> None:
        """Stop background email polling."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Background email processing stopped")

    def _background_loop(self) -> None:
        """Background polling loop."""
        poll_interval = self.config.get('gmail', {}).get('poll_interval_seconds', 60)

        while self._running:
            try:
                self.process_emails()
            except Exception as e:
                logger.error(f"Error in background processing: {e}")

            # Wait for next poll
            for _ in range(poll_interval):
                if not self._running:
                    break
                time.sleep(1)

    @property
    def is_running(self) -> bool:
        """Check if background processing is running."""
        return self._running

    # ==================== Getters for Web UI ====================

    def get_recent_processed(self, limit: int = 50) -> list[ProcessedEmail]:
        """Get recently processed emails."""
        return self.data_store.get_recent_processed(limit)

    def get_pending_suggestions(self):
        """Get pending AI suggestions."""
        return self.suggestion_manager.get_pending_suggestions()

    def get_all_rules(self):
        """Get all rules."""
        return self.rule_engine.get_all_rules()

    def get_statistics(self) -> dict:
        """Get processing statistics."""
        processed = self.data_store.load_processed()
        rules = self.rule_engine.get_all_rules()
        suggestion_stats = self.suggestion_manager.get_statistics()

        return {
            'total_processed': len(processed),
            'total_rules': len(rules),
            'enabled_rules': len([r for r in rules if r.enabled]),
            'ai_created_rules': len([r for r in rules if r.created_by == 'ai']),
            'suggestions': suggestion_stats,
            'watch_topics': len(self.watch_topics),
        }
