"""AI-powered email analyzer using Claude API."""

import json
import logging
from typing import Optional

import anthropic

from .models import (
    ActionType,
    AISuggestion,
    EmailCategory,
    EmailMessage,
    ImportanceLevel,
)

logger = logging.getLogger(__name__)


ANALYSIS_PROMPT = """You are an intelligent email assistant helping to automate email management.
Analyze the following email and provide recommendations for how to handle it.

## Email Details
**From:** {sender}
**Subject:** {subject}
**Received:** {received_at}
**Body Preview:**
{body_preview}

## Existing Rules Summary
The user already has the following rules configured (do not suggest duplicates):
{existing_rules}

## Your Task
Analyze this email and provide a JSON response with:

1. **suggested_action**: What action to take on this email
   - "archive": Remove from inbox (newsletters, automated notifications)
   - "delete": Move to trash (spam, unwanted)
   - "label": Add a label for organization
   - "star": Star for importance
   - "mark_read": Just mark as read
   - "summarize": Generate summary and notify
   - "notify": Alert about this email
   - "none": No action needed, keep in inbox

2. **suggested_label**: If action is "label", what label name to use (e.g., "Newsletters", "Receipts", "Work")

3. **category**: Classify the email
   - "newsletter": Regular newsletters, digests
   - "marketing": Promotional emails, ads
   - "important": Critical communications
   - "work": Work-related emails
   - "personal": Personal correspondence
   - "transaction": Receipts, confirmations, shipping
   - "spam": Spam or unwanted
   - "social": Social media notifications
   - "update": Software updates, account notifications
   - "unknown": Cannot determine

4. **importance**: Rate importance level
   - "low": Can be processed later
   - "medium": Normal priority
   - "high": Should be seen soon
   - "critical": Urgent attention needed

5. **summary**: A brief 1-2 sentence summary of the email content

6. **reasoning**: Brief explanation of why you made these recommendations

7. **suggested_rule**: A reusable rule to handle similar emails in the future
   Structure:
   {{
     "name": "Human-readable rule name",
     "conditions": {{
       // Use the most general but accurate condition:
       // Prefer sender_domain over sender_contains for newsletters/companies
       // Use subject_contains for recurring patterns
       "sender_domain": "example.com",  // or
       "sender_contains": "newsletter",  // or
       "subject_contains": "Weekly Digest",  // or
       "subject_regex": "Order #[0-9]+",  // for patterns
       "body_keywords": ["unsubscribe", "newsletter"]  // optional
     }},
     "actions": [
       {{"action_type": "archive"}},  // or
       {{"action_type": "label", "label_name": "Newsletters"}}
     ]
   }}

## Important Guidelines
- Be smart about rule conditions: use sender_domain for company emails, not full email addresses
- Don't create duplicate rules - check the existing rules first
- For newsletters and marketing, prefer "archive" or "label + archive"
- For important work emails, suggest "notify" or "star"
- Transaction emails (receipts, confirmations) should be labeled and archived
- Only suggest "delete" for clear spam

Respond ONLY with valid JSON, no other text:
"""


class AIAnalyzer:
    """Analyzes emails using Claude AI to suggest actions and rules."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 1024,
    ):
        """
        Initialize AI analyzer.

        Args:
            api_key: Anthropic API key
            model: Claude model to use
            max_tokens: Maximum tokens for response
        """
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.max_tokens = max_tokens

    def analyze_email(
        self,
        email: EmailMessage,
        existing_rules_summary: list[dict],
    ) -> Optional[AISuggestion]:
        """
        Analyze an email and generate a suggestion.

        Args:
            email: Email to analyze
            existing_rules_summary: Summary of existing rules

        Returns:
            AISuggestion or None if analysis failed
        """
        try:
            # Format existing rules for context
            rules_text = self._format_rules_summary(existing_rules_summary)

            # Build prompt
            prompt = ANALYSIS_PROMPT.format(
                sender=email.sender,
                subject=email.subject,
                received_at=email.received_at.strftime("%Y-%m-%d %H:%M"),
                body_preview=email.body_preview[:1500],  # Limit body preview
                existing_rules=rules_text,
            )

            # Call Claude API
            logger.info(f"Analyzing email: {email.subject[:50]}...")
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[
                    {"role": "user", "content": prompt}
                ],
            )

            # Extract response text
            response_text = response.content[0].text

            # Parse JSON response
            analysis = self._parse_response(response_text)
            if not analysis:
                logger.warning("Failed to parse AI response")
                return None

            # Create suggestion
            suggestion = AISuggestion(
                id=AISuggestion.generate_id(),
                email_id=email.id,
                email_subject=email.subject,
                email_sender=email.sender,
                email_preview=email.body_preview[:300],
                suggested_action=self._parse_action(analysis.get('suggested_action', 'none')),
                suggested_label=analysis.get('suggested_label'),
                category=self._parse_category(analysis.get('category', 'unknown')),
                importance=self._parse_importance(analysis.get('importance', 'medium')),
                summary=analysis.get('summary', ''),
                reasoning=analysis.get('reasoning', ''),
                suggested_rule=analysis.get('suggested_rule'),
            )

            logger.info(
                f"Generated suggestion for '{email.subject[:30]}': "
                f"action={suggestion.suggested_action.value}, "
                f"category={suggestion.category.value}"
            )

            return suggestion

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error: {e}")
            return None
        except Exception as e:
            logger.error(f"Error analyzing email: {e}")
            return None

    def _format_rules_summary(self, rules: list[dict]) -> str:
        """Format rules summary for the prompt."""
        if not rules:
            return "No existing rules configured."

        lines = []
        for rule in rules:
            conditions = rule.get('conditions', {})
            cond_parts = []
            for key, value in conditions.items():
                cond_parts.append(f"{key}={value}")
            actions = ', '.join(rule.get('actions', []))
            lines.append(f"- {rule['name']}: {' AND '.join(cond_parts)} → {actions}")

        return '\n'.join(lines)

    def _parse_response(self, response_text: str) -> Optional[dict]:
        """Parse JSON response from AI."""
        try:
            # Try to extract JSON from response
            text = response_text.strip()

            # Remove markdown code blocks if present
            if text.startswith('```json'):
                text = text[7:]
            elif text.startswith('```'):
                text = text[3:]
            if text.endswith('```'):
                text = text[:-3]

            return json.loads(text.strip())
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse JSON response: {e}")
            logger.debug(f"Response was: {response_text[:500]}")

            # Try to find JSON object in response
            import re
            json_match = re.search(r'\{[\s\S]*\}', response_text)
            if json_match:
                try:
                    return json.loads(json_match.group())
                except json.JSONDecodeError:
                    pass

            return None

    def _parse_action(self, action_str: str) -> ActionType:
        """Parse action string to ActionType enum."""
        action_map = {
            'archive': ActionType.ARCHIVE,
            'delete': ActionType.DELETE,
            'label': ActionType.LABEL,
            'star': ActionType.STAR,
            'mark_read': ActionType.MARK_READ,
            'summarize': ActionType.SUMMARIZE,
            'notify': ActionType.NOTIFY,
            'none': ActionType.NONE,
        }
        return action_map.get(action_str.lower(), ActionType.NONE)

    def _parse_category(self, category_str: str) -> EmailCategory:
        """Parse category string to EmailCategory enum."""
        category_map = {
            'newsletter': EmailCategory.NEWSLETTER,
            'marketing': EmailCategory.MARKETING,
            'important': EmailCategory.IMPORTANT,
            'work': EmailCategory.WORK,
            'personal': EmailCategory.PERSONAL,
            'transaction': EmailCategory.TRANSACTION,
            'spam': EmailCategory.SPAM,
            'social': EmailCategory.SOCIAL,
            'update': EmailCategory.UPDATE,
            'unknown': EmailCategory.UNKNOWN,
        }
        return category_map.get(category_str.lower(), EmailCategory.UNKNOWN)

    def _parse_importance(self, importance_str: str) -> ImportanceLevel:
        """Parse importance string to ImportanceLevel enum."""
        importance_map = {
            'low': ImportanceLevel.LOW,
            'medium': ImportanceLevel.MEDIUM,
            'high': ImportanceLevel.HIGH,
            'critical': ImportanceLevel.CRITICAL,
        }
        return importance_map.get(importance_str.lower(), ImportanceLevel.MEDIUM)

    def generate_email_summary(self, email: EmailMessage) -> str:
        """
        Generate a summary of an email.

        Args:
            email: Email to summarize

        Returns:
            Summary text
        """
        try:
            prompt = f"""Summarize this email in 2-3 concise sentences:

From: {email.sender}
Subject: {email.subject}
Body:
{email.body_text[:2000]}

Provide only the summary, no other text."""

            response = self.client.messages.create(
                model=self.model,
                max_tokens=256,
                messages=[
                    {"role": "user", "content": prompt}
                ],
            )

            return response.content[0].text.strip()

        except Exception as e:
            logger.error(f"Error generating summary: {e}")
            return f"Summary unavailable. Subject: {email.subject}"
