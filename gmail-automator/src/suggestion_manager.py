"""Manager for AI suggestions and approval workflow."""

import logging
from datetime import datetime
from typing import Optional

from .gmail_client import GmailClient
from .models import (
    ActionType,
    AISuggestion,
    DataStore,
    Rule,
    RuleAction,
    RuleCondition,
    SuggestionStatus,
)
from .rule_engine import RuleEngine

logger = logging.getLogger(__name__)


class SuggestionManager:
    """Manages AI suggestions and the approval workflow."""

    def __init__(
        self,
        data_store: DataStore,
        rule_engine: RuleEngine,
        gmail_client: GmailClient,
    ):
        """
        Initialize suggestion manager.

        Args:
            data_store: DataStore for persistence
            rule_engine: RuleEngine for rule management
            gmail_client: GmailClient for executing actions
        """
        self.data_store = data_store
        self.rule_engine = rule_engine
        self.gmail_client = gmail_client

    def add_suggestion(self, suggestion: AISuggestion) -> None:
        """
        Add a new suggestion.

        Args:
            suggestion: Suggestion to add
        """
        self.data_store.add_suggestion(suggestion)
        logger.info(f"Added suggestion {suggestion.id} for email: {suggestion.email_subject[:50]}")

    def get_pending_suggestions(self) -> list[AISuggestion]:
        """Get all pending suggestions."""
        return self.data_store.get_pending_suggestions()

    def get_all_suggestions(self, limit: int = 100) -> list[AISuggestion]:
        """Get all suggestions, sorted by creation date."""
        suggestions = self.data_store.load_suggestions()
        return sorted(suggestions, key=lambda s: s.created_at, reverse=True)[:limit]

    def get_suggestion(self, suggestion_id: str) -> Optional[AISuggestion]:
        """Get a suggestion by ID."""
        return self.data_store.get_suggestion(suggestion_id)

    def approve_suggestion(
        self,
        suggestion_id: str,
        create_rule: bool = True,
    ) -> tuple[bool, str]:
        """
        Approve a suggestion.

        This will:
        1. Execute the suggested action on the email
        2. Create the suggested rule (if specified)
        3. Mark the suggestion as approved

        Args:
            suggestion_id: ID of suggestion to approve
            create_rule: Whether to create the suggested rule

        Returns:
            Tuple of (success, message)
        """
        suggestion = self.data_store.get_suggestion(suggestion_id)
        if not suggestion:
            return False, f"Suggestion {suggestion_id} not found"

        if suggestion.status != SuggestionStatus.PENDING:
            return False, f"Suggestion is already {suggestion.status.value}"

        try:
            # Execute the action on the email
            success = self._execute_action(
                suggestion.email_id,
                suggestion.suggested_action,
                suggestion.suggested_label,
            )

            if not success:
                return False, "Failed to execute action on email"

            # Create the rule if requested and suggested
            rule_created = False
            if create_rule and suggestion.suggested_rule:
                rule = self._create_rule_from_suggestion(suggestion)
                if rule:
                    rule_created = True
                    logger.info(f"Created rule '{rule.name}' from suggestion")

            # Update suggestion status
            suggestion.status = SuggestionStatus.APPROVED
            suggestion.reviewed_at = datetime.now()
            suggestion.reviewed_action = "approved"
            self.data_store.update_suggestion(suggestion)

            msg = f"Approved suggestion. Action: {suggestion.suggested_action.value}"
            if rule_created:
                msg += ". Rule created for future emails."

            logger.info(f"Approved suggestion {suggestion_id}")
            return True, msg

        except Exception as e:
            logger.error(f"Error approving suggestion: {e}")
            return False, str(e)

    def reject_suggestion(
        self,
        suggestion_id: str,
        reason: Optional[str] = None,
    ) -> tuple[bool, str]:
        """
        Reject a suggestion.

        Args:
            suggestion_id: ID of suggestion to reject
            reason: Optional reason for rejection

        Returns:
            Tuple of (success, message)
        """
        suggestion = self.data_store.get_suggestion(suggestion_id)
        if not suggestion:
            return False, f"Suggestion {suggestion_id} not found"

        if suggestion.status != SuggestionStatus.PENDING:
            return False, f"Suggestion is already {suggestion.status.value}"

        # Update suggestion status
        suggestion.status = SuggestionStatus.REJECTED
        suggestion.reviewed_at = datetime.now()
        suggestion.reviewed_action = f"rejected: {reason}" if reason else "rejected"
        self.data_store.update_suggestion(suggestion)

        logger.info(f"Rejected suggestion {suggestion_id}: {reason or 'no reason given'}")
        return True, "Suggestion rejected"

    def approve_action_only(self, suggestion_id: str) -> tuple[bool, str]:
        """
        Approve only the action, without creating a rule.

        Args:
            suggestion_id: ID of suggestion

        Returns:
            Tuple of (success, message)
        """
        return self.approve_suggestion(suggestion_id, create_rule=False)

    def _execute_action(
        self,
        email_id: str,
        action: ActionType,
        label_name: Optional[str] = None,
    ) -> bool:
        """
        Execute an action on an email.

        Args:
            email_id: Gmail message ID
            action: Action to execute
            label_name: Label name (for label action)

        Returns:
            True if successful
        """
        try:
            if action == ActionType.ARCHIVE:
                return self.gmail_client.archive(email_id)

            elif action == ActionType.DELETE:
                return self.gmail_client.delete(email_id)

            elif action == ActionType.LABEL:
                if label_name:
                    return self.gmail_client.add_label(email_id, label_name)
                return False

            elif action == ActionType.STAR:
                return self.gmail_client.star(email_id)

            elif action == ActionType.MARK_READ:
                return self.gmail_client.mark_as_read(email_id)

            elif action == ActionType.NONE:
                return True  # No action needed

            else:
                logger.warning(f"Action {action} not implemented for direct execution")
                return True

        except Exception as e:
            logger.error(f"Error executing action {action} on {email_id}: {e}")
            return False

    def _create_rule_from_suggestion(self, suggestion: AISuggestion) -> Optional[Rule]:
        """
        Create a rule from a suggestion.

        Args:
            suggestion: Suggestion with rule details

        Returns:
            Created Rule or None
        """
        if not suggestion.suggested_rule:
            return None

        try:
            rule_data = suggestion.suggested_rule
            name = rule_data.get('name', f"Auto: {suggestion.email_subject[:30]}")

            # Parse conditions
            conditions_data = rule_data.get('conditions', {})
            conditions = RuleCondition.from_dict(conditions_data)

            # Parse actions
            actions_data = rule_data.get('actions', [])
            actions = []
            for action_data in actions_data:
                if isinstance(action_data, str):
                    action_data = {'action_type': action_data}
                actions.append(RuleAction.from_dict(action_data))

            # If no actions specified, use the suggested action
            if not actions:
                action = RuleAction(
                    action_type=suggestion.suggested_action,
                    label_name=suggestion.suggested_label,
                )
                actions = [action]

            # Create and save rule
            rule = self.rule_engine.create_rule(
                name=name,
                conditions=conditions,
                actions=actions,
                created_by="ai",
            )

            return rule

        except Exception as e:
            logger.error(f"Error creating rule from suggestion: {e}")
            return None

    def expire_old_suggestions(self, max_age_days: int = 7) -> int:
        """
        Expire old pending suggestions.

        Args:
            max_age_days: Maximum age in days before expiring

        Returns:
            Number of suggestions expired
        """
        from datetime import timedelta

        suggestions = self.data_store.load_suggestions()
        cutoff = datetime.now() - timedelta(days=max_age_days)
        expired_count = 0

        for suggestion in suggestions:
            if (
                suggestion.status == SuggestionStatus.PENDING
                and suggestion.created_at < cutoff
            ):
                suggestion.status = SuggestionStatus.EXPIRED
                suggestion.reviewed_at = datetime.now()
                suggestion.reviewed_action = "expired"
                expired_count += 1

        if expired_count > 0:
            self.data_store.save_suggestions(suggestions)
            logger.info(f"Expired {expired_count} old suggestions")

        return expired_count

    def get_statistics(self) -> dict:
        """
        Get suggestion statistics.

        Returns:
            Dictionary with statistics
        """
        suggestions = self.data_store.load_suggestions()

        stats = {
            'total': len(suggestions),
            'pending': 0,
            'approved': 0,
            'rejected': 0,
            'expired': 0,
            'by_category': {},
            'by_action': {},
        }

        for s in suggestions:
            # Status counts
            if s.status == SuggestionStatus.PENDING:
                stats['pending'] += 1
            elif s.status == SuggestionStatus.APPROVED:
                stats['approved'] += 1
            elif s.status == SuggestionStatus.REJECTED:
                stats['rejected'] += 1
            elif s.status == SuggestionStatus.EXPIRED:
                stats['expired'] += 1

            # Category counts
            cat = s.category.value if hasattr(s.category, 'value') else str(s.category)
            stats['by_category'][cat] = stats['by_category'].get(cat, 0) + 1

            # Action counts
            act = s.suggested_action.value if hasattr(s.suggested_action, 'value') else str(s.suggested_action)
            stats['by_action'][act] = stats['by_action'].get(act, 0) + 1

        return stats
