"""Data models for Gmail Automator."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional
import uuid
import json


class ActionType(str, Enum):
    """Available email actions."""
    ARCHIVE = "archive"
    DELETE = "delete"
    LABEL = "label"
    STAR = "star"
    MARK_READ = "mark_read"
    SUMMARIZE = "summarize"
    NOTIFY = "notify"


class EmailCategory(str, Enum):
    """Email categories for AI classification."""
    NEWSLETTER = "newsletter"
    MARKETING = "marketing"
    IMPORTANT = "important"
    WORK = "work"
    PERSONAL = "personal"
    TRANSACTION = "transaction"
    SPAM = "spam"
    OTHER = "other"


class ImportanceLevel(str, Enum):
    """Importance levels for emails."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SuggestionStatus(str, Enum):
    """Status of AI suggestions."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class Email:
    """Represents an email from Gmail."""
    id: str
    thread_id: str
    sender: str
    sender_email: str
    subject: str
    body: str
    body_preview: str
    received_at: datetime
    labels: list[str] = field(default_factory=list)
    is_read: bool = False
    is_starred: bool = False

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "sender": self.sender,
            "sender_email": self.sender_email,
            "subject": self.subject,
            "body": self.body,
            "body_preview": self.body_preview,
            "received_at": self.received_at.isoformat(),
            "labels": self.labels,
            "is_read": self.is_read,
            "is_starred": self.is_starred,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Email":
        """Create from dictionary."""
        return cls(
            id=data["id"],
            thread_id=data["thread_id"],
            sender=data["sender"],
            sender_email=data["sender_email"],
            subject=data["subject"],
            body=data["body"],
            body_preview=data["body_preview"],
            received_at=datetime.fromisoformat(data["received_at"]),
            labels=data.get("labels", []),
            is_read=data.get("is_read", False),
            is_starred=data.get("is_starred", False),
        )

    def get_sender_domain(self) -> str:
        """Extract domain from sender email."""
        if "@" in self.sender_email:
            return self.sender_email.split("@")[1].lower()
        return ""


@dataclass
class RuleCondition:
    """A condition for matching emails."""
    sender_contains: Optional[str] = None
    sender_domain: Optional[str] = None
    subject_contains: Optional[str] = None
    subject_regex: Optional[str] = None
    body_keywords: Optional[list[str]] = None  # ANY match
    body_keywords_all: Optional[list[str]] = None  # ALL must match

    def to_dict(self) -> dict:
        """Convert to dictionary, excluding None values."""
        return {k: v for k, v in {
            "sender_contains": self.sender_contains,
            "sender_domain": self.sender_domain,
            "subject_contains": self.subject_contains,
            "subject_regex": self.subject_regex,
            "body_keywords": self.body_keywords,
            "body_keywords_all": self.body_keywords_all,
        }.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> "RuleCondition":
        """Create from dictionary."""
        return cls(
            sender_contains=data.get("sender_contains"),
            sender_domain=data.get("sender_domain"),
            subject_contains=data.get("subject_contains"),
            subject_regex=data.get("subject_regex"),
            body_keywords=data.get("body_keywords"),
            body_keywords_all=data.get("body_keywords_all"),
        )


@dataclass
class RuleAction:
    """An action to perform on matched emails."""
    action_type: ActionType
    label_name: Optional[str] = None  # For LABEL action
    notify_topic: Optional[str] = None  # For NOTIFY action

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        result = {"action_type": self.action_type.value}
        if self.label_name:
            result["label_name"] = self.label_name
        if self.notify_topic:
            result["notify_topic"] = self.notify_topic
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "RuleAction":
        """Create from dictionary."""
        return cls(
            action_type=ActionType(data["action_type"]),
            label_name=data.get("label_name"),
            notify_topic=data.get("notify_topic"),
        )


@dataclass
class Rule:
    """A rule for processing emails."""
    id: str
    name: str
    condition: RuleCondition
    actions: list[RuleAction]
    enabled: bool = True
    priority: int = 0  # Higher priority = processed first
    created_at: datetime = field(default_factory=datetime.now)
    auto_generated: bool = False  # True if created from AI suggestion

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "condition": self.condition.to_dict(),
            "actions": [a.to_dict() for a in self.actions],
            "enabled": self.enabled,
            "priority": self.priority,
            "created_at": self.created_at.isoformat(),
            "auto_generated": self.auto_generated,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Rule":
        """Create from dictionary."""
        return cls(
            id=data["id"],
            name=data["name"],
            condition=RuleCondition.from_dict(data["condition"]),
            actions=[RuleAction.from_dict(a) for a in data["actions"]],
            enabled=data.get("enabled", True),
            priority=data.get("priority", 0),
            created_at=datetime.fromisoformat(data["created_at"]) if "created_at" in data else datetime.now(),
            auto_generated=data.get("auto_generated", False),
        )

    @staticmethod
    def generate_id() -> str:
        """Generate a unique rule ID."""
        return f"rule_{uuid.uuid4().hex[:8]}"


@dataclass
class AISuggestion:
    """AI-generated suggestion for handling an email."""
    id: str
    email_id: str
    email_snapshot: dict  # Snapshot of email at time of suggestion
    suggested_action: RuleAction
    category: EmailCategory
    importance: ImportanceLevel
    summary: str
    suggested_rule: Optional[Rule]
    reasoning: str
    status: SuggestionStatus = SuggestionStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    resolved_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "email_id": self.email_id,
            "email_snapshot": self.email_snapshot,
            "suggested_action": self.suggested_action.to_dict(),
            "category": self.category.value,
            "importance": self.importance.value,
            "summary": self.summary,
            "suggested_rule": self.suggested_rule.to_dict() if self.suggested_rule else None,
            "reasoning": self.reasoning,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AISuggestion":
        """Create from dictionary."""
        return cls(
            id=data["id"],
            email_id=data["email_id"],
            email_snapshot=data["email_snapshot"],
            suggested_action=RuleAction.from_dict(data["suggested_action"]),
            category=EmailCategory(data["category"]),
            importance=ImportanceLevel(data["importance"]),
            summary=data["summary"],
            suggested_rule=Rule.from_dict(data["suggested_rule"]) if data.get("suggested_rule") else None,
            reasoning=data["reasoning"],
            status=SuggestionStatus(data["status"]),
            created_at=datetime.fromisoformat(data["created_at"]),
            resolved_at=datetime.fromisoformat(data["resolved_at"]) if data.get("resolved_at") else None,
        )

    @staticmethod
    def generate_id() -> str:
        """Generate a unique suggestion ID."""
        return f"sug_{uuid.uuid4().hex[:8]}"


@dataclass
class ProcessedEmail:
    """Record of a processed email."""
    email_id: str
    rule_id: Optional[str]  # None if handled by AI suggestion
    suggestion_id: Optional[str]  # None if handled by rule
    actions_taken: list[str]
    processed_at: datetime = field(default_factory=datetime.now)
    matched_topics: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "email_id": self.email_id,
            "rule_id": self.rule_id,
            "suggestion_id": self.suggestion_id,
            "actions_taken": self.actions_taken,
            "processed_at": self.processed_at.isoformat(),
            "matched_topics": self.matched_topics,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ProcessedEmail":
        """Create from dictionary."""
        return cls(
            email_id=data["email_id"],
            rule_id=data.get("rule_id"),
            suggestion_id=data.get("suggestion_id"),
            actions_taken=data["actions_taken"],
            processed_at=datetime.fromisoformat(data["processed_at"]),
            matched_topics=data.get("matched_topics", []),
        )


@dataclass
class NotificationEvent:
    """A notification to be sent."""
    title: str
    message: str
    email: Optional[Email] = None
    matched_topics: list[str] = field(default_factory=list)
    importance: ImportanceLevel = ImportanceLevel.MEDIUM

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "title": self.title,
            "message": self.message,
            "email": self.email.to_dict() if self.email else None,
            "matched_topics": self.matched_topics,
            "importance": self.importance.value,
        }
