"""Data models for Gmail Automator."""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Optional
import json
import uuid


class EmailCategory(str, Enum):
    """Categories for email classification."""
    NEWSLETTER = "newsletter"
    MARKETING = "marketing"
    IMPORTANT = "important"
    WORK = "work"
    PERSONAL = "personal"
    TRANSACTION = "transaction"
    SPAM = "spam"
    SOCIAL = "social"
    UPDATE = "update"
    UNKNOWN = "unknown"


class ImportanceLevel(str, Enum):
    """Importance levels for emails."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActionType(str, Enum):
    """Available actions for email processing."""
    ARCHIVE = "archive"
    DELETE = "delete"
    LABEL = "label"
    STAR = "star"
    MARK_READ = "mark_read"
    SUMMARIZE = "summarize"
    NOTIFY = "notify"
    NONE = "none"


class SuggestionStatus(str, Enum):
    """Status of AI suggestions."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


@dataclass
class EmailMessage:
    """Represents an email message from Gmail."""
    id: str
    thread_id: str
    sender: str
    sender_email: str
    sender_name: str
    subject: str
    body_preview: str
    body_text: str
    received_at: datetime
    labels: list[str] = field(default_factory=list)
    is_read: bool = False
    is_starred: bool = False
    snippet: str = ""

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        data = asdict(self)
        data['received_at'] = self.received_at.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'EmailMessage':
        """Create from dictionary."""
        data = data.copy()
        if isinstance(data.get('received_at'), str):
            data['received_at'] = datetime.fromisoformat(data['received_at'])
        return cls(**data)

    def get_sender_domain(self) -> str:
        """Extract domain from sender email."""
        if '@' in self.sender_email:
            return self.sender_email.split('@')[1].lower()
        return ""


@dataclass
class RuleCondition:
    """Conditions for matching emails."""
    sender_contains: Optional[str] = None
    sender_domain: Optional[str] = None
    subject_contains: Optional[str] = None
    subject_regex: Optional[str] = None
    body_keywords: Optional[list[str]] = None  # ANY match
    body_keywords_all: Optional[list[str]] = None  # ALL must match

    def to_dict(self) -> dict:
        """Convert to dictionary, excluding None values."""
        return {k: v for k, v in asdict(self).items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> 'RuleCondition':
        """Create from dictionary."""
        return cls(
            sender_contains=data.get('sender_contains'),
            sender_domain=data.get('sender_domain'),
            subject_contains=data.get('subject_contains'),
            subject_regex=data.get('subject_regex'),
            body_keywords=data.get('body_keywords'),
            body_keywords_all=data.get('body_keywords_all'),
        )


@dataclass
class RuleAction:
    """Actions to perform on matched emails."""
    action_type: ActionType
    label_name: Optional[str] = None  # For label action
    notification_topic: Optional[str] = None  # For notify action

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        data = {
            'action_type': self.action_type.value if isinstance(self.action_type, ActionType) else self.action_type
        }
        if self.label_name:
            data['label_name'] = self.label_name
        if self.notification_topic:
            data['notification_topic'] = self.notification_topic
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'RuleAction':
        """Create from dictionary."""
        action_type = data.get('action_type', 'none')
        if isinstance(action_type, str):
            action_type = ActionType(action_type)
        return cls(
            action_type=action_type,
            label_name=data.get('label_name'),
            notification_topic=data.get('notification_topic'),
        )


@dataclass
class Rule:
    """A rule for email processing."""
    id: str
    name: str
    conditions: RuleCondition
    actions: list[RuleAction]
    enabled: bool = True
    priority: int = 100  # Lower number = higher priority
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    created_by: str = "user"  # "user" or "ai"
    match_count: int = 0

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            'id': self.id,
            'name': self.name,
            'conditions': self.conditions.to_dict(),
            'actions': [a.to_dict() for a in self.actions],
            'enabled': self.enabled,
            'priority': self.priority,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'created_by': self.created_by,
            'match_count': self.match_count,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Rule':
        """Create from dictionary."""
        return cls(
            id=data['id'],
            name=data['name'],
            conditions=RuleCondition.from_dict(data.get('conditions', {})),
            actions=[RuleAction.from_dict(a) for a in data.get('actions', [])],
            enabled=data.get('enabled', True),
            priority=data.get('priority', 100),
            created_at=datetime.fromisoformat(data['created_at']) if isinstance(data.get('created_at'), str) else data.get('created_at', datetime.now()),
            updated_at=datetime.fromisoformat(data['updated_at']) if isinstance(data.get('updated_at'), str) else data.get('updated_at', datetime.now()),
            created_by=data.get('created_by', 'user'),
            match_count=data.get('match_count', 0),
        )

    @staticmethod
    def generate_id() -> str:
        """Generate a unique rule ID."""
        return f"rule_{uuid.uuid4().hex[:8]}"


@dataclass
class AISuggestion:
    """AI-generated suggestion for email processing."""
    id: str
    email_id: str
    email_subject: str
    email_sender: str
    email_preview: str
    suggested_action: ActionType
    suggested_label: Optional[str]
    category: EmailCategory
    importance: ImportanceLevel
    summary: str
    reasoning: str
    suggested_rule: Optional[dict]  # Rule conditions/actions in dict form
    status: SuggestionStatus = SuggestionStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    reviewed_at: Optional[datetime] = None
    reviewed_action: Optional[str] = None  # What action was taken on review

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            'id': self.id,
            'email_id': self.email_id,
            'email_subject': self.email_subject,
            'email_sender': self.email_sender,
            'email_preview': self.email_preview,
            'suggested_action': self.suggested_action.value if isinstance(self.suggested_action, ActionType) else self.suggested_action,
            'suggested_label': self.suggested_label,
            'category': self.category.value if isinstance(self.category, EmailCategory) else self.category,
            'importance': self.importance.value if isinstance(self.importance, ImportanceLevel) else self.importance,
            'summary': self.summary,
            'reasoning': self.reasoning,
            'suggested_rule': self.suggested_rule,
            'status': self.status.value if isinstance(self.status, SuggestionStatus) else self.status,
            'created_at': self.created_at.isoformat(),
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'reviewed_action': self.reviewed_action,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'AISuggestion':
        """Create from dictionary."""
        return cls(
            id=data['id'],
            email_id=data['email_id'],
            email_subject=data['email_subject'],
            email_sender=data['email_sender'],
            email_preview=data.get('email_preview', ''),
            suggested_action=ActionType(data['suggested_action']) if isinstance(data['suggested_action'], str) else data['suggested_action'],
            suggested_label=data.get('suggested_label'),
            category=EmailCategory(data['category']) if isinstance(data['category'], str) else data['category'],
            importance=ImportanceLevel(data['importance']) if isinstance(data['importance'], str) else data['importance'],
            summary=data['summary'],
            reasoning=data['reasoning'],
            suggested_rule=data.get('suggested_rule'),
            status=SuggestionStatus(data['status']) if isinstance(data['status'], str) else data['status'],
            created_at=datetime.fromisoformat(data['created_at']) if isinstance(data.get('created_at'), str) else data.get('created_at', datetime.now()),
            reviewed_at=datetime.fromisoformat(data['reviewed_at']) if data.get('reviewed_at') else None,
            reviewed_action=data.get('reviewed_action'),
        )

    @staticmethod
    def generate_id() -> str:
        """Generate a unique suggestion ID."""
        return f"sug_{uuid.uuid4().hex[:8]}"


@dataclass
class ProcessedEmail:
    """Record of a processed email."""
    email_id: str
    subject: str
    sender: str
    processed_at: datetime
    matched_rule_id: Optional[str]
    actions_taken: list[str]
    ai_suggestion_id: Optional[str] = None
    watch_topics_matched: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            'email_id': self.email_id,
            'subject': self.subject,
            'sender': self.sender,
            'processed_at': self.processed_at.isoformat(),
            'matched_rule_id': self.matched_rule_id,
            'actions_taken': self.actions_taken,
            'ai_suggestion_id': self.ai_suggestion_id,
            'watch_topics_matched': self.watch_topics_matched,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ProcessedEmail':
        """Create from dictionary."""
        return cls(
            email_id=data['email_id'],
            subject=data['subject'],
            sender=data['sender'],
            processed_at=datetime.fromisoformat(data['processed_at']) if isinstance(data.get('processed_at'), str) else data.get('processed_at', datetime.now()),
            matched_rule_id=data.get('matched_rule_id'),
            actions_taken=data.get('actions_taken', []),
            ai_suggestion_id=data.get('ai_suggestion_id'),
            watch_topics_matched=data.get('watch_topics_matched', []),
        )


@dataclass
class NotificationMessage:
    """A notification to be sent."""
    title: str
    body: str
    email_id: Optional[str] = None
    priority: ImportanceLevel = ImportanceLevel.MEDIUM
    topic: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            'title': self.title,
            'body': self.body,
            'email_id': self.email_id,
            'priority': self.priority.value if isinstance(self.priority, ImportanceLevel) else self.priority,
            'topic': self.topic,
            'timestamp': self.timestamp.isoformat(),
        }


class DataStore:
    """Handles persistence of data to JSON files."""

    def __init__(self, rules_path: str, suggestions_path: str, processed_path: str):
        self.rules_path = rules_path
        self.suggestions_path = suggestions_path
        self.processed_path = processed_path

        # Ensure data directory exists
        import os
        for path in [rules_path, suggestions_path, processed_path]:
            os.makedirs(os.path.dirname(path), exist_ok=True)

    def _load_json(self, path: str) -> list:
        """Load JSON file, return empty list if not exists."""
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _save_json(self, path: str, data: list) -> None:
        """Save data to JSON file."""
        with open(path, 'w') as f:
            json.dump(data, f, indent=2, default=str)

    # Rules
    def load_rules(self) -> list[Rule]:
        """Load all rules from storage."""
        data = self._load_json(self.rules_path)
        return [Rule.from_dict(r) for r in data]

    def save_rules(self, rules: list[Rule]) -> None:
        """Save all rules to storage."""
        data = [r.to_dict() for r in rules]
        self._save_json(self.rules_path, data)

    def add_rule(self, rule: Rule) -> None:
        """Add a new rule."""
        rules = self.load_rules()
        rules.append(rule)
        self.save_rules(rules)

    def update_rule(self, rule: Rule) -> None:
        """Update an existing rule."""
        rules = self.load_rules()
        for i, r in enumerate(rules):
            if r.id == rule.id:
                rules[i] = rule
                break
        self.save_rules(rules)

    def delete_rule(self, rule_id: str) -> bool:
        """Delete a rule by ID."""
        rules = self.load_rules()
        original_len = len(rules)
        rules = [r for r in rules if r.id != rule_id]
        if len(rules) < original_len:
            self.save_rules(rules)
            return True
        return False

    def get_rule(self, rule_id: str) -> Optional[Rule]:
        """Get a rule by ID."""
        rules = self.load_rules()
        for r in rules:
            if r.id == rule_id:
                return r
        return None

    # Suggestions
    def load_suggestions(self) -> list[AISuggestion]:
        """Load all suggestions from storage."""
        data = self._load_json(self.suggestions_path)
        return [AISuggestion.from_dict(s) for s in data]

    def save_suggestions(self, suggestions: list[AISuggestion]) -> None:
        """Save all suggestions to storage."""
        data = [s.to_dict() for s in suggestions]
        self._save_json(self.suggestions_path, data)

    def add_suggestion(self, suggestion: AISuggestion) -> None:
        """Add a new suggestion."""
        suggestions = self.load_suggestions()
        suggestions.append(suggestion)
        self.save_suggestions(suggestions)

    def update_suggestion(self, suggestion: AISuggestion) -> None:
        """Update an existing suggestion."""
        suggestions = self.load_suggestions()
        for i, s in enumerate(suggestions):
            if s.id == suggestion.id:
                suggestions[i] = suggestion
                break
        self.save_suggestions(suggestions)

    def get_suggestion(self, suggestion_id: str) -> Optional[AISuggestion]:
        """Get a suggestion by ID."""
        suggestions = self.load_suggestions()
        for s in suggestions:
            if s.id == suggestion_id:
                return s
        return None

    def get_pending_suggestions(self) -> list[AISuggestion]:
        """Get all pending suggestions."""
        suggestions = self.load_suggestions()
        return [s for s in suggestions if s.status == SuggestionStatus.PENDING]

    # Processed emails
    def load_processed(self) -> list[ProcessedEmail]:
        """Load all processed email records."""
        data = self._load_json(self.processed_path)
        return [ProcessedEmail.from_dict(p) for p in data]

    def save_processed(self, processed: list[ProcessedEmail]) -> None:
        """Save all processed email records."""
        data = [p.to_dict() for p in processed]
        self._save_json(self.processed_path, data)

    def add_processed(self, record: ProcessedEmail) -> None:
        """Add a processed email record."""
        processed = self.load_processed()
        processed.append(record)
        # Keep only last 1000 records
        if len(processed) > 1000:
            processed = processed[-1000:]
        self.save_processed(processed)

    def is_processed(self, email_id: str) -> bool:
        """Check if an email has already been processed."""
        processed = self.load_processed()
        return any(p.email_id == email_id for p in processed)

    def get_recent_processed(self, limit: int = 50) -> list[ProcessedEmail]:
        """Get recent processed emails."""
        processed = self.load_processed()
        return sorted(processed, key=lambda x: x.processed_at, reverse=True)[:limit]
