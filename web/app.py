"""Flask web application for Gmail Automator."""

import os
from datetime import datetime
from functools import wraps
from typing import Optional

from flask import Flask, render_template, request, jsonify, redirect, url_for, flash

from src.models import (
    Rule,
    RuleCondition,
    RuleAction,
    ActionType,
    SuggestionStatus,
)
from src.processor import EmailProcessor


def create_app(
    processor: EmailProcessor,
    secret_key: str = None,
    watch_topics: list[str] = None,
) -> Flask:
    """Create Flask application.

    Args:
        processor: Email processor instance
        secret_key: Flask secret key
        watch_topics: Initial watch topics list

    Returns:
        Flask application
    """
    app = Flask(__name__)
    app.secret_key = secret_key or os.urandom(24)

    # Store references
    app.processor = processor
    app.watch_topics = watch_topics or []

    # Register routes
    register_routes(app)

    return app


def register_routes(app: Flask) -> None:
    """Register all routes."""

    @app.route("/")
    def dashboard():
        """Main dashboard."""
        stats = app.processor.get_stats()
        recent = app.processor.get_recent_processed(limit=20)
        pending = app.processor.suggestions.get_pending_suggestions()

        return render_template(
            "dashboard.html",
            stats=stats,
            recent=recent,
            pending_count=len(pending),
            is_polling=app.processor.is_running(),
        )

    @app.route("/suggestions")
    def suggestions():
        """Pending suggestions page."""
        pending = app.processor.suggestions.get_pending_suggestions()
        return render_template("suggestions.html", suggestions=pending)

    @app.route("/suggestions/<suggestion_id>/approve", methods=["POST"])
    def approve_suggestion(suggestion_id: str):
        """Approve a suggestion."""
        result = app.processor.approve_suggestion(suggestion_id)
        if result:
            flash(f"Suggestion approved. Actions: {', '.join(result.get('actions_taken', []))}", "success")
            if result.get("rule_created"):
                flash(f"New rule created: {result.get('rule_id')}", "info")
        else:
            flash("Failed to approve suggestion", "error")
        return redirect(url_for("suggestions"))

    @app.route("/suggestions/<suggestion_id>/reject", methods=["POST"])
    def reject_suggestion(suggestion_id: str):
        """Reject a suggestion."""
        reason = request.form.get("reason", "")
        if app.processor.reject_suggestion(suggestion_id, reason):
            flash("Suggestion rejected", "success")
        else:
            flash("Failed to reject suggestion", "error")
        return redirect(url_for("suggestions"))

    @app.route("/suggestions/history")
    def suggestions_history():
        """View suggestion history."""
        status_filter = request.args.get("status")
        if status_filter:
            status = SuggestionStatus(status_filter)
            all_suggestions = app.processor.suggestions.get_all_suggestions(status=status)
        else:
            all_suggestions = app.processor.suggestions.get_all_suggestions()

        return render_template(
            "suggestions_history.html",
            suggestions=all_suggestions,
            current_filter=status_filter,
        )

    @app.route("/rules")
    def rules():
        """Rules management page."""
        all_rules = app.processor.rules.get_all_rules()
        return render_template("rules.html", rules=all_rules)

    @app.route("/rules/new", methods=["GET", "POST"])
    def new_rule():
        """Create new rule."""
        if request.method == "POST":
            try:
                rule = _parse_rule_form(request.form)
                app.processor.rules.add_rule(rule)
                flash(f"Rule '{rule.name}' created", "success")
                return redirect(url_for("rules"))
            except Exception as e:
                flash(f"Error creating rule: {e}", "error")

        return render_template("rule_form.html", rule=None, action_types=ActionType)

    @app.route("/rules/<rule_id>/edit", methods=["GET", "POST"])
    def edit_rule(rule_id: str):
        """Edit existing rule."""
        rule = app.processor.rules.get_rule(rule_id)
        if not rule:
            flash("Rule not found", "error")
            return redirect(url_for("rules"))

        if request.method == "POST":
            try:
                updated_rule = _parse_rule_form(request.form, rule_id)
                app.processor.rules.update_rule(updated_rule)
                flash(f"Rule '{updated_rule.name}' updated", "success")
                return redirect(url_for("rules"))
            except Exception as e:
                flash(f"Error updating rule: {e}", "error")

        return render_template("rule_form.html", rule=rule, action_types=ActionType)

    @app.route("/rules/<rule_id>/delete", methods=["POST"])
    def delete_rule(rule_id: str):
        """Delete a rule."""
        if app.processor.rules.delete_rule(rule_id):
            flash("Rule deleted", "success")
        else:
            flash("Failed to delete rule", "error")
        return redirect(url_for("rules"))

    @app.route("/rules/<rule_id>/toggle", methods=["POST"])
    def toggle_rule(rule_id: str):
        """Enable/disable a rule."""
        rule = app.processor.rules.get_rule(rule_id)
        if rule:
            if rule.enabled:
                app.processor.rules.disable_rule(rule_id)
                flash(f"Rule '{rule.name}' disabled", "success")
            else:
                app.processor.rules.enable_rule(rule_id)
                flash(f"Rule '{rule.name}' enabled", "success")
        else:
            flash("Rule not found", "error")
        return redirect(url_for("rules"))

    @app.route("/rules/reorder", methods=["POST"])
    def reorder_rules():
        """Reorder rules by priority."""
        rule_ids = request.json.get("rule_ids", [])
        if app.processor.rules.reorder_rules(rule_ids):
            return jsonify({"success": True})
        return jsonify({"success": False, "error": "Failed to reorder"}), 400

    @app.route("/settings")
    def settings():
        """Settings page."""
        return render_template(
            "settings.html",
            watch_topics=app.watch_topics,
            is_polling=app.processor.is_running(),
        )

    @app.route("/settings/topics", methods=["POST"])
    def update_topics():
        """Update watch topics."""
        topics_text = request.form.get("topics", "")
        topics = [t.strip() for t in topics_text.split("\n") if t.strip()]
        app.watch_topics = topics
        app.processor.topics.update_topics(topics)
        flash(f"Updated {len(topics)} watch topics", "success")
        return redirect(url_for("settings"))

    @app.route("/process", methods=["POST"])
    def trigger_process():
        """Manually trigger email processing."""
        stats = app.processor.process_emails()
        flash(
            f"Processed {stats['processed']} emails. "
            f"Rules matched: {stats['matched_rules']}, "
            f"AI suggestions: {stats['ai_suggestions']}",
            "success"
        )
        return redirect(url_for("dashboard"))

    @app.route("/polling/start", methods=["POST"])
    def start_polling():
        """Start background polling."""
        interval = int(request.form.get("interval", 60))
        app.processor.start_polling(interval)
        flash(f"Started polling every {interval} seconds", "success")
        return redirect(url_for("settings"))

    @app.route("/polling/stop", methods=["POST"])
    def stop_polling():
        """Stop background polling."""
        app.processor.stop_polling()
        flash("Stopped polling", "success")
        return redirect(url_for("settings"))

    # API endpoints
    @app.route("/api/stats")
    def api_stats():
        """Get statistics."""
        return jsonify(app.processor.get_stats())

    @app.route("/api/suggestions")
    def api_suggestions():
        """Get pending suggestions."""
        pending = app.processor.suggestions.get_pending_suggestions()
        return jsonify([s.to_dict() for s in pending])

    @app.route("/api/suggestions/<suggestion_id>/approve", methods=["POST"])
    def api_approve_suggestion(suggestion_id: str):
        """Approve a suggestion via API."""
        result = app.processor.approve_suggestion(suggestion_id)
        if result:
            return jsonify({"success": True, **result})
        return jsonify({"success": False, "error": "Failed to approve"}), 400

    @app.route("/api/suggestions/<suggestion_id>/reject", methods=["POST"])
    def api_reject_suggestion(suggestion_id: str):
        """Reject a suggestion via API."""
        data = request.json or {}
        reason = data.get("reason", "")
        if app.processor.reject_suggestion(suggestion_id, reason):
            return jsonify({"success": True})
        return jsonify({"success": False, "error": "Failed to reject"}), 400

    @app.route("/api/rules")
    def api_rules():
        """Get all rules."""
        rules = app.processor.rules.get_all_rules()
        return jsonify([r.to_dict() for r in rules])

    @app.route("/api/process", methods=["POST"])
    def api_process():
        """Trigger processing via API."""
        stats = app.processor.process_emails()
        return jsonify(stats)

    @app.route("/api/recent")
    def api_recent():
        """Get recently processed emails."""
        limit = int(request.args.get("limit", 50))
        recent = app.processor.get_recent_processed(limit)
        return jsonify(recent)


def _parse_rule_form(form, existing_id: str = None) -> Rule:
    """Parse rule from form data.

    Args:
        form: Form data
        existing_id: Existing rule ID if editing

    Returns:
        Rule object
    """
    # Parse condition
    condition = RuleCondition(
        sender_contains=form.get("sender_contains") or None,
        sender_domain=form.get("sender_domain") or None,
        subject_contains=form.get("subject_contains") or None,
        subject_regex=form.get("subject_regex") or None,
        body_keywords=_parse_list(form.get("body_keywords", "")),
        body_keywords_all=_parse_list(form.get("body_keywords_all", "")),
    )

    # Parse action
    action_type = ActionType(form.get("action_type", "archive"))
    action = RuleAction(
        action_type=action_type,
        label_name=form.get("label_name") or None,
        notify_topic=form.get("notify_topic") or None,
    )

    return Rule(
        id=existing_id or Rule.generate_id(),
        name=form.get("name", "Unnamed Rule"),
        condition=condition,
        actions=[action],
        enabled=form.get("enabled") == "on",
        priority=int(form.get("priority", 0)),
    )


def _parse_list(text: str) -> Optional[list[str]]:
    """Parse comma-separated list.

    Args:
        text: Comma-separated text

    Returns:
        List of strings or None
    """
    if not text:
        return None
    items = [item.strip() for item in text.split(",") if item.strip()]
    return items if items else None
