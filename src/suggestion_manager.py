"""Manager for AI suggestions and pending approvals."""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import AISuggestion, SuggestionStatus

logger = logging.getLogger(__name__)


class SuggestionManager:
    """Manages AI suggestions and their approval workflow."""

    def __init__(self, suggestions_path: str = "data/suggestions.json"):
        """Initialize suggestion manager.

        Args:
            suggestions_path: Path to suggestions JSON file
        """
        self.suggestions_path = Path(suggestions_path)
        self.suggestions: list[AISuggestion] = []
        self._load_suggestions()

    def _load_suggestions(self) -> None:
        """Load suggestions from JSON file."""
        if self.suggestions_path.exists():
            try:
                with open(self.suggestions_path, "r") as f:
                    data = json.load(f)
                    self.suggestions = [AISuggestion.from_dict(s) for s in data]
                logger.info(f"Loaded {len(self.suggestions)} suggestions")
            except Exception as e:
                logger.error(f"Failed to load suggestions: {e}")
                self.suggestions = []
        else:
            logger.info("No suggestions file found, starting fresh")
            self.suggestions = []

    def _save_suggestions(self) -> None:
        """Save suggestions to JSON file."""
        try:
            self.suggestions_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.suggestions_path, "w") as f:
                json.dump([s.to_dict() for s in self.suggestions], f, indent=2)
            logger.debug(f"Saved {len(self.suggestions)} suggestions")
        except Exception as e:
            logger.error(f"Failed to save suggestions: {e}")

    def add_suggestion(self, suggestion: AISuggestion) -> None:
        """Add a new pending suggestion.

        Args:
            suggestion: Suggestion to add
        """
        # Check if we already have a pending suggestion for this email
        existing = self.get_suggestion_by_email(suggestion.email_id)
        if existing and existing.status == SuggestionStatus.PENDING:
            logger.debug(f"Already have pending suggestion for email {suggestion.email_id}")
            return

        self.suggestions.append(suggestion)
        self._save_suggestions()
        logger.info(f"Added suggestion {suggestion.id} for email {suggestion.email_id}")

    def get_suggestion(self, suggestion_id: str) -> Optional[AISuggestion]:
        """Get a suggestion by ID.

        Args:
            suggestion_id: ID of suggestion

        Returns:
            Suggestion or None
        """
        for suggestion in self.suggestions:
            if suggestion.id == suggestion_id:
                return suggestion
        return None

    def get_suggestion_by_email(self, email_id: str) -> Optional[AISuggestion]:
        """Get the most recent suggestion for an email.

        Args:
            email_id: Email ID

        Returns:
            Most recent suggestion or None
        """
        matching = [s for s in self.suggestions if s.email_id == email_id]
        if matching:
            return max(matching, key=lambda s: s.created_at)
        return None

    def get_pending_suggestions(self) -> list[AISuggestion]:
        """Get all pending suggestions.

        Returns:
            List of pending suggestions
        """
        return [
            s for s in self.suggestions
            if s.status == SuggestionStatus.PENDING
        ]

    def get_all_suggestions(
        self,
        status: Optional[SuggestionStatus] = None,
        limit: int = 100
    ) -> list[AISuggestion]:
        """Get suggestions with optional filtering.

        Args:
            status: Filter by status (optional)
            limit: Maximum number to return

        Returns:
            List of suggestions
        """
        suggestions = self.suggestions
        if status:
            suggestions = [s for s in suggestions if s.status == status]

        # Sort by created_at descending
        suggestions = sorted(suggestions, key=lambda s: s.created_at, reverse=True)
        return suggestions[:limit]

    def approve_suggestion(self, suggestion_id: str) -> Optional[AISuggestion]:
        """Approve a suggestion.

        Args:
            suggestion_id: ID of suggestion to approve

        Returns:
            Approved suggestion or None if not found
        """
        suggestion = self.get_suggestion(suggestion_id)
        if not suggestion:
            logger.warning(f"Suggestion {suggestion_id} not found")
            return None

        if suggestion.status != SuggestionStatus.PENDING:
            logger.warning(f"Suggestion {suggestion_id} is not pending")
            return suggestion

        suggestion.status = SuggestionStatus.APPROVED
        suggestion.resolved_at = datetime.now()
        self._save_suggestions()
        logger.info(f"Approved suggestion {suggestion_id}")
        return suggestion

    def reject_suggestion(
        self,
        suggestion_id: str,
        reason: Optional[str] = None
    ) -> Optional[AISuggestion]:
        """Reject a suggestion.

        Args:
            suggestion_id: ID of suggestion to reject
            reason: Optional reason for rejection

        Returns:
            Rejected suggestion or None if not found
        """
        suggestion = self.get_suggestion(suggestion_id)
        if not suggestion:
            logger.warning(f"Suggestion {suggestion_id} not found")
            return None

        if suggestion.status != SuggestionStatus.PENDING:
            logger.warning(f"Suggestion {suggestion_id} is not pending")
            return suggestion

        suggestion.status = SuggestionStatus.REJECTED
        suggestion.resolved_at = datetime.now()
        if reason:
            suggestion.reasoning = f"Rejected: {reason}. Original: {suggestion.reasoning}"
        self._save_suggestions()
        logger.info(f"Rejected suggestion {suggestion_id}")
        return suggestion

    def delete_suggestion(self, suggestion_id: str) -> bool:
        """Delete a suggestion.

        Args:
            suggestion_id: ID of suggestion to delete

        Returns:
            True if deleted
        """
        for i, suggestion in enumerate(self.suggestions):
            if suggestion.id == suggestion_id:
                del self.suggestions[i]
                self._save_suggestions()
                logger.info(f"Deleted suggestion {suggestion_id}")
                return True
        return False

    def cleanup_old_suggestions(self, days: int = 30) -> int:
        """Remove old resolved suggestions.

        Args:
            days: Remove suggestions older than this many days

        Returns:
            Number of suggestions removed
        """
        from datetime import timedelta

        cutoff = datetime.now() - timedelta(days=days)
        original_count = len(self.suggestions)

        self.suggestions = [
            s for s in self.suggestions
            if s.status == SuggestionStatus.PENDING
            or (s.resolved_at and s.resolved_at > cutoff)
        ]

        removed = original_count - len(self.suggestions)
        if removed > 0:
            self._save_suggestions()
            logger.info(f"Cleaned up {removed} old suggestions")

        return removed

    def get_stats(self) -> dict:
        """Get suggestion statistics.

        Returns:
            Dictionary with stats
        """
        pending = len([s for s in self.suggestions if s.status == SuggestionStatus.PENDING])
        approved = len([s for s in self.suggestions if s.status == SuggestionStatus.APPROVED])
        rejected = len([s for s in self.suggestions if s.status == SuggestionStatus.REJECTED])

        return {
            "total": len(self.suggestions),
            "pending": pending,
            "approved": approved,
            "rejected": rejected,
            "approval_rate": approved / (approved + rejected) if (approved + rejected) > 0 else 0,
        }
