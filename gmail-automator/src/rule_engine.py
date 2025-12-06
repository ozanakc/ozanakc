"""Rule engine for matching and processing emails."""

import logging
import re
from typing import Optional

from .models import (
    ActionType,
    DataStore,
    EmailMessage,
    Rule,
    RuleAction,
    RuleCondition,
)

logger = logging.getLogger(__name__)


class RuleEngine:
    """Engine for matching emails against rules and executing actions."""

    def __init__(self, data_store: DataStore):
        """
        Initialize rule engine.

        Args:
            data_store: DataStore for persistence
        """
        self.data_store = data_store

    def get_all_rules(self) -> list[Rule]:
        """Get all rules sorted by priority."""
        rules = self.data_store.load_rules()
        return sorted(rules, key=lambda r: r.priority)

    def get_enabled_rules(self) -> list[Rule]:
        """Get all enabled rules sorted by priority."""
        rules = self.get_all_rules()
        return [r for r in rules if r.enabled]

    def match_email(self, email: EmailMessage) -> Optional[Rule]:
        """
        Find the first matching rule for an email.

        Args:
            email: Email to match

        Returns:
            First matching Rule or None
        """
        rules = self.get_enabled_rules()

        for rule in rules:
            if self._matches_conditions(email, rule.conditions):
                logger.info(f"Email '{email.subject[:50]}' matched rule: {rule.name}")
                # Update match count
                rule.match_count += 1
                self.data_store.update_rule(rule)
                return rule

        logger.debug(f"No rule matched for email: {email.subject[:50]}")
        return None

    def _matches_conditions(self, email: EmailMessage, conditions: RuleCondition) -> bool:
        """
        Check if an email matches all conditions.

        All specified conditions must match (AND logic).

        Args:
            email: Email to check
            conditions: Conditions to match against

        Returns:
            True if all conditions match
        """
        # sender_contains - partial match on sender email/name
        if conditions.sender_contains:
            search_text = f"{email.sender_email} {email.sender_name}".lower()
            if conditions.sender_contains.lower() not in search_text:
                return False

        # sender_domain - exact match on sender's domain
        if conditions.sender_domain:
            email_domain = email.get_sender_domain()
            if email_domain != conditions.sender_domain.lower():
                return False

        # subject_contains - partial match on subject
        if conditions.subject_contains:
            if conditions.subject_contains.lower() not in email.subject.lower():
                return False

        # subject_regex - regex pattern for subject
        if conditions.subject_regex:
            try:
                if not re.search(conditions.subject_regex, email.subject, re.IGNORECASE):
                    return False
            except re.error as e:
                logger.warning(f"Invalid regex pattern '{conditions.subject_regex}': {e}")
                return False

        # body_keywords - ANY keyword must match
        if conditions.body_keywords:
            body_lower = email.body_text.lower()
            if not any(kw.lower() in body_lower for kw in conditions.body_keywords):
                return False

        # body_keywords_all - ALL keywords must match
        if conditions.body_keywords_all:
            body_lower = email.body_text.lower()
            if not all(kw.lower() in body_lower for kw in conditions.body_keywords_all):
                return False

        return True

    def check_watch_topics(self, email: EmailMessage, watch_topics: list[str]) -> list[str]:
        """
        Check if email contains any watched topics.

        Args:
            email: Email to check
            watch_topics: List of topics to watch for

        Returns:
            List of matched topics
        """
        matched = []
        search_text = f"{email.subject} {email.body_text}".lower()

        for topic in watch_topics:
            if topic.lower() in search_text:
                matched.append(topic)

        if matched:
            logger.info(f"Email '{email.subject[:50]}' matched watch topics: {matched}")

        return matched

    # ==================== Rule Management ====================

    def create_rule(
        self,
        name: str,
        conditions: RuleCondition,
        actions: list[RuleAction],
        priority: int = 100,
        created_by: str = "user",
    ) -> Rule:
        """
        Create a new rule.

        Args:
            name: Human-readable rule name
            conditions: Matching conditions
            actions: Actions to take
            priority: Rule priority (lower = higher priority)
            created_by: Who created the rule ("user" or "ai")

        Returns:
            Created Rule
        """
        rule = Rule(
            id=Rule.generate_id(),
            name=name,
            conditions=conditions,
            actions=actions,
            priority=priority,
            created_by=created_by,
        )
        self.data_store.add_rule(rule)
        logger.info(f"Created rule: {rule.name} (ID: {rule.id})")
        return rule

    def update_rule(self, rule: Rule) -> None:
        """Update an existing rule."""
        from datetime import datetime
        rule.updated_at = datetime.now()
        self.data_store.update_rule(rule)
        logger.info(f"Updated rule: {rule.name}")

    def delete_rule(self, rule_id: str) -> bool:
        """Delete a rule by ID."""
        success = self.data_store.delete_rule(rule_id)
        if success:
            logger.info(f"Deleted rule: {rule_id}")
        return success

    def toggle_rule(self, rule_id: str) -> Optional[bool]:
        """
        Toggle a rule's enabled state.

        Returns:
            New enabled state, or None if rule not found
        """
        rule = self.data_store.get_rule(rule_id)
        if rule:
            rule.enabled = not rule.enabled
            self.update_rule(rule)
            return rule.enabled
        return None

    def reorder_rules(self, rule_ids: list[str]) -> None:
        """
        Reorder rules based on list of IDs.

        Args:
            rule_ids: List of rule IDs in desired order
        """
        rules = self.data_store.load_rules()
        rule_map = {r.id: r for r in rules}

        for priority, rule_id in enumerate(rule_ids):
            if rule_id in rule_map:
                rule_map[rule_id].priority = priority

        self.data_store.save_rules(list(rule_map.values()))
        logger.info(f"Reordered {len(rule_ids)} rules")

    def get_rules_summary(self) -> list[dict]:
        """
        Get a summary of all rules for AI context.

        Returns:
            List of rule summaries
        """
        rules = self.get_all_rules()
        summaries = []

        for rule in rules:
            summary = {
                'name': rule.name,
                'conditions': rule.conditions.to_dict(),
                'actions': [a.action_type.value if hasattr(a.action_type, 'value') else a.action_type for a in rule.actions],
                'enabled': rule.enabled,
            }
            summaries.append(summary)

        return summaries

    @staticmethod
    def create_rule_from_suggestion(
        suggestion_rule: dict,
        name: str,
    ) -> tuple[RuleCondition, list[RuleAction]]:
        """
        Create rule components from AI suggestion.

        Args:
            suggestion_rule: Rule suggestion from AI
            name: Rule name

        Returns:
            Tuple of (RuleCondition, list[RuleAction])
        """
        # Parse conditions
        conditions_data = suggestion_rule.get('conditions', {})
        conditions = RuleCondition.from_dict(conditions_data)

        # Parse actions
        actions_data = suggestion_rule.get('actions', [])
        actions = []
        for action_data in actions_data:
            if isinstance(action_data, str):
                action_data = {'action_type': action_data}
            actions.append(RuleAction.from_dict(action_data))

        return conditions, actions
