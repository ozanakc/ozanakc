"""AI-powered email analyzer using Claude API."""

import json
import logging
from typing import Optional

import anthropic

from .models import (
    Email,
    AISuggestion,
    Rule,
    RuleCondition,
    RuleAction,
    ActionType,
    EmailCategory,
    ImportanceLevel,
)

logger = logging.getLogger(__name__)

ANALYSIS_PROMPT = """You are an email assistant that helps categorize and manage emails.
Analyze the following email and provide a structured recommendation for how to handle it.

## Email Details
- From: {sender} <{sender_email}>
- Subject: {subject}
- Date: {received_at}
- Body Preview:
{body_preview}

## Existing Rules Summary
{rules_summary}

## Your Task
Analyze this email and provide a JSON response with the following structure:
{{
    "suggested_action": {{
        "action_type": "archive|delete|label|star|mark_read|summarize|notify",
        "label_name": "optional - label name if action is 'label'",
        "notify_topic": "optional - topic if action is 'notify'"
    }},
    "category": "newsletter|marketing|important|work|personal|transaction|spam|other",
    "importance": "low|medium|high|critical",
    "summary": "Brief 1-2 sentence summary of the email content",
    "suggested_rule": {{
        "name": "Human-readable rule name",
        "condition": {{
            "sender_domain": "optional - domain to match",
            "sender_contains": "optional - partial sender match",
            "subject_contains": "optional - partial subject match",
            "subject_regex": "optional - regex pattern",
            "body_keywords": ["optional", "list", "of", "keywords"]
        }}
    }},
    "reasoning": "Brief explanation of why you made these recommendations"
}}

## Guidelines
1. Prefer using sender_domain over specific email addresses for broader rule matching
2. Keep rules general enough to catch similar future emails
3. For newsletters and marketing, suggest archive action
4. For transactional emails (receipts, confirmations), suggest label + archive
5. For important work/personal emails, suggest notify or star
6. For obvious spam, suggest delete
7. Don't duplicate existing rules - check the rules summary first
8. Consider the email's urgency and importance level

Respond ONLY with the JSON object, no additional text."""


class AIAnalyzer:
    """AI-powered email analyzer using Claude."""

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-20250514"):
        """Initialize AI analyzer.

        Args:
            api_key: Anthropic API key
            model: Claude model to use
        """
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def analyze_email(
        self, email: Email, rules_summary: str
    ) -> Optional[AISuggestion]:
        """Analyze an email and generate a suggestion.

        Args:
            email: Email to analyze
            rules_summary: Summary of existing rules

        Returns:
            AISuggestion or None if analysis failed
        """
        try:
            # Build the prompt
            prompt = ANALYSIS_PROMPT.format(
                sender=email.sender,
                sender_email=email.sender_email,
                subject=email.subject,
                received_at=email.received_at.strftime("%Y-%m-%d %H:%M"),
                body_preview=email.body_preview[:1000],
                rules_summary=rules_summary,
            )

            # Call Claude API
            message = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}],
            )

            # Parse response
            response_text = message.content[0].text.strip()

            # Try to extract JSON from response
            try:
                # Handle case where response might have markdown code blocks
                if "```json" in response_text:
                    response_text = response_text.split("```json")[1].split("```")[0]
                elif "```" in response_text:
                    response_text = response_text.split("```")[1].split("```")[0]

                analysis = json.loads(response_text)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse AI response as JSON: {e}")
                logger.debug(f"Response was: {response_text}")
                return None

            # Build suggestion from analysis
            return self._build_suggestion(email, analysis)

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error: {e}")
            return None
        except Exception as e:
            logger.error(f"Error analyzing email: {e}")
            return None

    def _build_suggestion(
        self, email: Email, analysis: dict
    ) -> Optional[AISuggestion]:
        """Build an AISuggestion from AI analysis.

        Args:
            email: Original email
            analysis: Parsed AI analysis

        Returns:
            AISuggestion or None if parsing failed
        """
        try:
            # Parse suggested action
            action_data = analysis.get("suggested_action", {})
            action_type = ActionType(action_data.get("action_type", "archive"))
            suggested_action = RuleAction(
                action_type=action_type,
                label_name=action_data.get("label_name"),
                notify_topic=action_data.get("notify_topic"),
            )

            # Parse category and importance
            category = EmailCategory(analysis.get("category", "other"))
            importance = ImportanceLevel(analysis.get("importance", "medium"))

            # Build suggested rule if provided
            suggested_rule = None
            rule_data = analysis.get("suggested_rule")
            if rule_data:
                condition_data = rule_data.get("condition", {})
                condition = RuleCondition(
                    sender_domain=condition_data.get("sender_domain"),
                    sender_contains=condition_data.get("sender_contains"),
                    subject_contains=condition_data.get("subject_contains"),
                    subject_regex=condition_data.get("subject_regex"),
                    body_keywords=condition_data.get("body_keywords"),
                    body_keywords_all=condition_data.get("body_keywords_all"),
                )

                suggested_rule = Rule(
                    id=Rule.generate_id(),
                    name=rule_data.get("name", f"Auto: {email.sender_email}"),
                    condition=condition,
                    actions=[suggested_action],
                    enabled=True,
                    priority=0,
                    auto_generated=True,
                )

            return AISuggestion(
                id=AISuggestion.generate_id(),
                email_id=email.id,
                email_snapshot=email.to_dict(),
                suggested_action=suggested_action,
                category=category,
                importance=importance,
                summary=analysis.get("summary", "No summary available"),
                suggested_rule=suggested_rule,
                reasoning=analysis.get("reasoning", "No reasoning provided"),
            )

        except Exception as e:
            logger.error(f"Failed to build suggestion from analysis: {e}")
            return None

    def generate_summary(self, email: Email) -> str:
        """Generate a summary of an email.

        Args:
            email: Email to summarize

        Returns:
            Summary text
        """
        try:
            prompt = f"""Summarize this email in 2-3 sentences:

From: {email.sender} <{email.sender_email}>
Subject: {email.subject}

{email.body[:2000]}

Provide only the summary, no additional text."""

            message = self.client.messages.create(
                model=self.model,
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            )

            return message.content[0].text.strip()

        except Exception as e:
            logger.error(f"Failed to generate summary: {e}")
            return f"Summary unavailable. Subject: {email.subject}"
