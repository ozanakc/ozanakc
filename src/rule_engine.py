"""Rule engine for matching and processing emails."""

import json
import logging
import re
from pathlib import Path
from typing import Optional

from .models import Email, Rule, RuleCondition, RuleAction, ActionType

logger = logging.getLogger(__name__)


class RuleEngine:
    """Engine for managing and matching email rules."""

    def __init__(self, rules_path: str = "data/rules.json"):
        """Initialize rule engine.

        Args:
            rules_path: Path to rules JSON file
        """
        self.rules_path = Path(rules_path)
        self.rules: list[Rule] = []
        self._load_rules()

    def _load_rules(self) -> None:
        """Load rules from JSON file."""
        if self.rules_path.exists():
            try:
                with open(self.rules_path, "r") as f:
                    data = json.load(f)
                    self.rules = [Rule.from_dict(r) for r in data]
                    # Sort by priority (highest first)
                    self.rules.sort(key=lambda r: r.priority, reverse=True)
                logger.info(f"Loaded {len(self.rules)} rules")
            except Exception as e:
                logger.error(f"Failed to load rules: {e}")
                self.rules = []
        else:
            logger.info("No rules file found, starting with empty rules")
            self.rules = []

    def _save_rules(self) -> None:
        """Save rules to JSON file."""
        try:
            self.rules_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.rules_path, "w") as f:
                json.dump([r.to_dict() for r in self.rules], f, indent=2)
            logger.info(f"Saved {len(self.rules)} rules")
        except Exception as e:
            logger.error(f"Failed to save rules: {e}")

    def match(self, email: Email) -> Optional[Rule]:
        """Find the first matching rule for an email.

        Args:
            email: Email to match

        Returns:
            Matching Rule or None
        """
        for rule in self.rules:
            if not rule.enabled:
                continue
            if self._matches_condition(email, rule.condition):
                logger.debug(f"Email {email.id} matched rule '{rule.name}'")
                return rule
        return None

    def _matches_condition(self, email: Email, condition: RuleCondition) -> bool:
        """Check if an email matches a rule condition.

        All non-None conditions must match (AND logic).

        Args:
            email: Email to check
            condition: Condition to match against

        Returns:
            True if all conditions match
        """
        # Check sender_contains
        if condition.sender_contains:
            search_text = f"{email.sender} {email.sender_email}".lower()
            if condition.sender_contains.lower() not in search_text:
                return False

        # Check sender_domain
        if condition.sender_domain:
            if email.get_sender_domain() != condition.sender_domain.lower():
                return False

        # Check subject_contains
        if condition.subject_contains:
            if condition.subject_contains.lower() not in email.subject.lower():
                return False

        # Check subject_regex
        if condition.subject_regex:
            try:
                if not re.search(condition.subject_regex, email.subject, re.IGNORECASE):
                    return False
            except re.error as e:
                logger.warning(f"Invalid regex pattern: {e}")
                return False

        # Check body_keywords (ANY match)
        if condition.body_keywords:
            body_lower = email.body.lower()
            if not any(kw.lower() in body_lower for kw in condition.body_keywords):
                return False

        # Check body_keywords_all (ALL must match)
        if condition.body_keywords_all:
            body_lower = email.body.lower()
            if not all(kw.lower() in body_lower for kw in condition.body_keywords_all):
                return False

        return True

    def add_rule(self, rule: Rule) -> None:
        """Add a new rule.

        Args:
            rule: Rule to add
        """
        # Check for duplicate ID
        if any(r.id == rule.id for r in self.rules):
            logger.warning(f"Rule with ID {rule.id} already exists, updating")
            self.update_rule(rule)
            return

        self.rules.append(rule)
        # Re-sort by priority
        self.rules.sort(key=lambda r: r.priority, reverse=True)
        self._save_rules()
        logger.info(f"Added rule: {rule.name}")

    def update_rule(self, rule: Rule) -> bool:
        """Update an existing rule.

        Args:
            rule: Rule with updated values

        Returns:
            True if rule was found and updated
        """
        for i, r in enumerate(self.rules):
            if r.id == rule.id:
                self.rules[i] = rule
                self.rules.sort(key=lambda r: r.priority, reverse=True)
                self._save_rules()
                logger.info(f"Updated rule: {rule.name}")
                return True
        return False

    def delete_rule(self, rule_id: str) -> bool:
        """Delete a rule by ID.

        Args:
            rule_id: ID of rule to delete

        Returns:
            True if rule was found and deleted
        """
        for i, rule in enumerate(self.rules):
            if rule.id == rule_id:
                del self.rules[i]
                self._save_rules()
                logger.info(f"Deleted rule: {rule_id}")
                return True
        return False

    def get_rule(self, rule_id: str) -> Optional[Rule]:
        """Get a rule by ID.

        Args:
            rule_id: ID of rule to get

        Returns:
            Rule or None if not found
        """
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None

    def get_all_rules(self) -> list[Rule]:
        """Get all rules.

        Returns:
            List of all rules
        """
        return self.rules.copy()

    def enable_rule(self, rule_id: str) -> bool:
        """Enable a rule.

        Args:
            rule_id: ID of rule to enable

        Returns:
            True if rule was found and enabled
        """
        rule = self.get_rule(rule_id)
        if rule:
            rule.enabled = True
            self._save_rules()
            return True
        return False

    def disable_rule(self, rule_id: str) -> bool:
        """Disable a rule.

        Args:
            rule_id: ID of rule to disable

        Returns:
            True if rule was found and disabled
        """
        rule = self.get_rule(rule_id)
        if rule:
            rule.enabled = False
            self._save_rules()
            return True
        return False

    def reorder_rules(self, rule_ids: list[str]) -> bool:
        """Reorder rules by setting priorities.

        Args:
            rule_ids: List of rule IDs in desired order (first = highest priority)

        Returns:
            True if all rules were found and reordered
        """
        # Verify all IDs exist
        existing_ids = {r.id for r in self.rules}
        if not all(rid in existing_ids for rid in rule_ids):
            return False

        # Set priorities based on position
        priority = len(rule_ids)
        for rule_id in rule_ids:
            rule = self.get_rule(rule_id)
            if rule:
                rule.priority = priority
                priority -= 1

        self.rules.sort(key=lambda r: r.priority, reverse=True)
        self._save_rules()
        return True

    def get_rules_summary(self) -> str:
        """Get a summary of all rules for AI context.

        Returns:
            Human-readable summary of all rules
        """
        if not self.rules:
            return "No rules defined yet."

        lines = ["Current rules:"]
        for rule in self.rules:
            status = "enabled" if rule.enabled else "disabled"
            conditions = []

            if rule.condition.sender_contains:
                conditions.append(f"sender contains '{rule.condition.sender_contains}'")
            if rule.condition.sender_domain:
                conditions.append(f"sender domain is '{rule.condition.sender_domain}'")
            if rule.condition.subject_contains:
                conditions.append(f"subject contains '{rule.condition.subject_contains}'")
            if rule.condition.subject_regex:
                conditions.append(f"subject matches regex '{rule.condition.subject_regex}'")
            if rule.condition.body_keywords:
                conditions.append(f"body contains any of {rule.condition.body_keywords}")
            if rule.condition.body_keywords_all:
                conditions.append(f"body contains all of {rule.condition.body_keywords_all}")

            actions = [a.action_type.value for a in rule.actions]

            lines.append(
                f"- {rule.name} ({status}): "
                f"IF {' AND '.join(conditions)} "
                f"THEN {', '.join(actions)}"
            )

        return "\n".join(lines)


class TopicMatcher:
    """Matcher for watch topics."""

    def __init__(self, topics: list[str]):
        """Initialize topic matcher.

        Args:
            topics: List of topics to watch for
        """
        self.topics = [t.lower() for t in topics]

    def match(self, email: Email) -> list[str]:
        """Find all matching topics in an email.

        Args:
            email: Email to check

        Returns:
            List of matched topics (original case)
        """
        matched = []
        search_text = f"{email.subject} {email.body}".lower()

        for topic in self.topics:
            if topic in search_text:
                matched.append(topic)

        return matched

    def update_topics(self, topics: list[str]) -> None:
        """Update the list of topics to watch.

        Args:
            topics: New list of topics
        """
        self.topics = [t.lower() for t in topics]
