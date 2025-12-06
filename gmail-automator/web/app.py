"""Flask web application for Gmail Automator management."""

import os
import sys
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_cors import CORS

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.models import (
    ActionType,
    Rule,
    RuleAction,
    RuleCondition,
)
from src.processor import EmailProcessor


def create_app(processor: EmailProcessor = None, config: dict = None) -> Flask:
    """
    Create and configure Flask application.

    Args:
        processor: EmailProcessor instance (created if not provided)
        config: Optional configuration dictionary

    Returns:
        Configured Flask app
    """
    app = Flask(__name__)
    CORS(app)

    # Configuration
    web_config = config or {}
    app.secret_key = web_config.get('secret_key', os.environ.get('SECRET_KEY', 'dev-secret-key'))
    app.config['DEBUG'] = web_config.get('debug', False)

    # Store processor in app context
    if processor is None:
        processor = EmailProcessor()
    app.processor = processor

    # ==================== Template Filters ====================

    @app.template_filter('datetime')
    def format_datetime(value):
        """Format datetime for display."""
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value
        if isinstance(value, datetime):
            return value.strftime('%Y-%m-%d %H:%M')
        return str(value)

    @app.template_filter('truncate_subject')
    def truncate_subject(value, length=50):
        """Truncate subject line."""
        if len(value) > length:
            return value[:length] + '...'
        return value

    # ==================== Dashboard ====================

    @app.route('/')
    def dashboard():
        """Main dashboard page."""
        stats = app.processor.get_statistics()
        recent = app.processor.get_recent_processed(limit=20)
        pending = app.processor.get_pending_suggestions()

        return render_template(
            'dashboard.html',
            stats=stats,
            recent_emails=recent,
            pending_count=len(pending),
            is_running=app.processor.is_running,
        )

    @app.route('/api/stats')
    def api_stats():
        """Get statistics as JSON."""
        stats = app.processor.get_statistics()
        return jsonify(stats)

    @app.route('/api/process', methods=['POST'])
    def api_process():
        """Manually trigger email processing."""
        try:
            result = app.processor.process_emails()
            return jsonify({'success': True, 'stats': result})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    @app.route('/api/toggle-processing', methods=['POST'])
    def toggle_processing():
        """Toggle background processing on/off."""
        if app.processor.is_running:
            app.processor.stop_background_processing()
            status = 'stopped'
        else:
            app.processor.start_background_processing()
            status = 'started'
        return jsonify({'success': True, 'status': status})

    # ==================== Suggestions ====================

    @app.route('/suggestions')
    def suggestions():
        """Suggestions management page."""
        pending = app.processor.get_pending_suggestions()
        all_suggestions = app.processor.suggestion_manager.get_all_suggestions(limit=100)

        return render_template(
            'suggestions.html',
            pending=pending,
            all_suggestions=all_suggestions,
        )

    @app.route('/api/suggestions/<suggestion_id>/approve', methods=['POST'])
    def approve_suggestion(suggestion_id):
        """Approve a suggestion."""
        create_rule = request.json.get('create_rule', True) if request.is_json else True

        success, message = app.processor.suggestion_manager.approve_suggestion(
            suggestion_id,
            create_rule=create_rule,
        )

        return jsonify({'success': success, 'message': message})

    @app.route('/api/suggestions/<suggestion_id>/reject', methods=['POST'])
    def reject_suggestion(suggestion_id):
        """Reject a suggestion."""
        reason = request.json.get('reason', '') if request.is_json else ''

        success, message = app.processor.suggestion_manager.reject_suggestion(
            suggestion_id,
            reason=reason,
        )

        return jsonify({'success': success, 'message': message})

    @app.route('/api/suggestions/<suggestion_id>')
    def get_suggestion(suggestion_id):
        """Get suggestion details."""
        suggestion = app.processor.suggestion_manager.get_suggestion(suggestion_id)
        if suggestion:
            return jsonify(suggestion.to_dict())
        return jsonify({'error': 'Suggestion not found'}), 404

    # ==================== Rules ====================

    @app.route('/rules')
    def rules():
        """Rules management page."""
        all_rules = app.processor.get_all_rules()
        return render_template('rules.html', rules=all_rules)

    @app.route('/rules/new', methods=['GET', 'POST'])
    def new_rule():
        """Create new rule page."""
        if request.method == 'POST':
            try:
                # Parse form data
                name = request.form.get('name', '').strip()
                if not name:
                    flash('Rule name is required', 'error')
                    return redirect(url_for('new_rule'))

                # Build conditions
                conditions = RuleCondition(
                    sender_contains=request.form.get('sender_contains') or None,
                    sender_domain=request.form.get('sender_domain') or None,
                    subject_contains=request.form.get('subject_contains') or None,
                    subject_regex=request.form.get('subject_regex') or None,
                    body_keywords=_parse_keywords(request.form.get('body_keywords', '')),
                    body_keywords_all=_parse_keywords(request.form.get('body_keywords_all', '')),
                )

                # Build actions
                actions = []
                action_type = request.form.get('action_type')
                if action_type:
                    action = RuleAction(
                        action_type=ActionType(action_type),
                        label_name=request.form.get('label_name') or None,
                        notification_topic=request.form.get('notification_topic') or None,
                    )
                    actions.append(action)

                # Create rule
                priority = int(request.form.get('priority', 100))
                app.processor.rule_engine.create_rule(
                    name=name,
                    conditions=conditions,
                    actions=actions,
                    priority=priority,
                )

                flash(f'Rule "{name}" created successfully', 'success')
                return redirect(url_for('rules'))

            except Exception as e:
                flash(f'Error creating rule: {e}', 'error')

        action_types = [a.value for a in ActionType]
        return render_template('rule_form.html', rule=None, action_types=action_types)

    @app.route('/rules/<rule_id>/edit', methods=['GET', 'POST'])
    def edit_rule(rule_id):
        """Edit rule page."""
        rule = app.processor.data_store.get_rule(rule_id)
        if not rule:
            flash('Rule not found', 'error')
            return redirect(url_for('rules'))

        if request.method == 'POST':
            try:
                # Update rule fields
                rule.name = request.form.get('name', rule.name).strip()

                # Update conditions
                rule.conditions = RuleCondition(
                    sender_contains=request.form.get('sender_contains') or None,
                    sender_domain=request.form.get('sender_domain') or None,
                    subject_contains=request.form.get('subject_contains') or None,
                    subject_regex=request.form.get('subject_regex') or None,
                    body_keywords=_parse_keywords(request.form.get('body_keywords', '')),
                    body_keywords_all=_parse_keywords(request.form.get('body_keywords_all', '')),
                )

                # Update actions
                actions = []
                action_type = request.form.get('action_type')
                if action_type:
                    action = RuleAction(
                        action_type=ActionType(action_type),
                        label_name=request.form.get('label_name') or None,
                        notification_topic=request.form.get('notification_topic') or None,
                    )
                    actions.append(action)
                rule.actions = actions

                rule.priority = int(request.form.get('priority', rule.priority))
                rule.enabled = 'enabled' in request.form

                app.processor.rule_engine.update_rule(rule)

                flash(f'Rule "{rule.name}" updated successfully', 'success')
                return redirect(url_for('rules'))

            except Exception as e:
                flash(f'Error updating rule: {e}', 'error')

        action_types = [a.value for a in ActionType]
        return render_template('rule_form.html', rule=rule, action_types=action_types)

    @app.route('/api/rules/<rule_id>/toggle', methods=['POST'])
    def toggle_rule(rule_id):
        """Toggle rule enabled state."""
        new_state = app.processor.rule_engine.toggle_rule(rule_id)
        if new_state is not None:
            return jsonify({'success': True, 'enabled': new_state})
        return jsonify({'success': False, 'error': 'Rule not found'}), 404

    @app.route('/api/rules/<rule_id>/delete', methods=['POST', 'DELETE'])
    def delete_rule(rule_id):
        """Delete a rule."""
        success = app.processor.rule_engine.delete_rule(rule_id)
        if success:
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Rule not found'}), 404

    @app.route('/api/rules/reorder', methods=['POST'])
    def reorder_rules():
        """Reorder rules by priority."""
        rule_ids = request.json.get('rule_ids', [])
        app.processor.rule_engine.reorder_rules(rule_ids)
        return jsonify({'success': True})

    # ==================== Settings ====================

    @app.route('/settings')
    def settings():
        """Settings page."""
        watch_topics = app.processor.watch_topics

        return render_template(
            'settings.html',
            watch_topics=watch_topics,
            is_running=app.processor.is_running,
        )

    @app.route('/api/settings/topics', methods=['POST'])
    def update_topics():
        """Update watch topics."""
        topics = request.json.get('topics', [])
        app.processor.watch_topics = topics
        # Note: This doesn't persist to config file - would need additional implementation
        return jsonify({'success': True, 'topics': topics})

    # ==================== Logs ====================

    @app.route('/logs')
    def logs():
        """View processing logs."""
        processed = app.processor.get_recent_processed(limit=100)
        return render_template('logs.html', processed=processed)

    # ==================== Helper Functions ====================

    def _parse_keywords(keywords_str: str) -> list:
        """Parse comma-separated keywords."""
        if not keywords_str:
            return None
        keywords = [k.strip() for k in keywords_str.split(',') if k.strip()]
        return keywords if keywords else None

    return app


def run_app(processor: EmailProcessor = None, host: str = '0.0.0.0', port: int = 5000, debug: bool = False):
    """
    Run the Flask application.

    Args:
        processor: EmailProcessor instance
        host: Host to bind to
        port: Port to bind to
        debug: Enable debug mode
    """
    app = create_app(processor)
    app.run(host=host, port=port, debug=debug)


if __name__ == '__main__':
    run_app(debug=True)
