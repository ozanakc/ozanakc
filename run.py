#!/usr/bin/env python3
"""Gmail Automator - Main entry point."""

import argparse
import logging
import os
import re
import signal
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from src.gmail_client import GmailClient
from src.rule_engine import RuleEngine, TopicMatcher
from src.ai_analyzer import AIAnalyzer
from src.suggestion_manager import SuggestionManager
from src.notification import NotificationService
from src.processor import EmailProcessor
from web.app import create_app

# Load environment variables from .env file
load_dotenv()


def load_config(config_path: str = "config.yaml") -> dict:
    """Load configuration from YAML file.

    Args:
        config_path: Path to config file

    Returns:
        Configuration dictionary
    """
    config_file = Path(config_path)

    if not config_file.exists():
        print(f"Config file not found: {config_path}")
        print("Creating default config.yaml...")
        # Create default config
        default_config = """# Gmail Automator Configuration

gmail:
  credentials_path: credentials.json
  token_path: data/token.pickle
  poll_interval_seconds: 60
  max_emails_per_poll: 20

anthropic:
  api_key: ${ANTHROPIC_API_KEY}
  model: claude-sonnet-4-20250514

notifications:
  webhook_url: null
  telegram_bot_token: null
  telegram_chat_id: null

watch_topics:
  - "urgent"
  - "important"

web:
  host: 0.0.0.0
  port: 5000
  secret_key: ${SECRET_KEY}

logging:
  level: INFO
  file: data/automator.log
"""
        with open(config_file, "w") as f:
            f.write(default_config)

    with open(config_file, "r") as f:
        config = yaml.safe_load(f)

    # Replace environment variables
    config = _expand_env_vars(config)

    return config


def _expand_env_vars(obj):
    """Recursively expand environment variables in config.

    Args:
        obj: Config object (dict, list, or value)

    Returns:
        Object with environment variables expanded
    """
    if isinstance(obj, dict):
        return {k: _expand_env_vars(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_expand_env_vars(item) for item in obj]
    elif isinstance(obj, str):
        # Match ${VAR_NAME} pattern
        pattern = r'\$\{([^}]+)\}'
        matches = re.findall(pattern, obj)
        for match in matches:
            env_value = os.environ.get(match, "")
            obj = obj.replace(f"${{{match}}}", env_value)
        return obj
    return obj


def setup_logging(config: dict) -> None:
    """Configure logging.

    Args:
        config: Logging configuration
    """
    log_config = config.get("logging", {})
    level = getattr(logging, log_config.get("level", "INFO").upper())
    log_file = log_config.get("file")

    # Create formatter
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # File handler (if configured)
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)


def create_processor(config: dict) -> EmailProcessor:
    """Create and configure the email processor.

    Args:
        config: Application configuration

    Returns:
        Configured EmailProcessor
    """
    # Create data directory
    Path("data").mkdir(exist_ok=True)

    # Initialize Gmail client
    gmail_config = config.get("gmail", {})
    gmail_client = GmailClient(
        credentials_path=gmail_config.get("credentials_path", "credentials.json"),
        token_path=gmail_config.get("token_path", "data/token.pickle"),
    )

    # Initialize rule engine
    rule_engine = RuleEngine(rules_path="data/rules.json")

    # Initialize AI analyzer
    anthropic_config = config.get("anthropic", {})
    api_key = anthropic_config.get("api_key")
    if not api_key:
        logging.warning("ANTHROPIC_API_KEY not set - AI features will not work")
        api_key = "dummy-key"  # Will fail gracefully when used

    ai_analyzer = AIAnalyzer(
        api_key=api_key,
        model=anthropic_config.get("model", "claude-sonnet-4-20250514"),
    )

    # Initialize suggestion manager
    suggestion_manager = SuggestionManager(suggestions_path="data/suggestions.json")

    # Initialize notification service
    notif_config = config.get("notifications", {})
    notification_service = NotificationService(
        webhook_url=notif_config.get("webhook_url"),
        telegram_bot_token=notif_config.get("telegram_bot_token"),
        telegram_chat_id=notif_config.get("telegram_chat_id"),
    )

    # Initialize topic matcher
    watch_topics = config.get("watch_topics", [])
    topic_matcher = TopicMatcher(watch_topics)

    # Create processor
    processor = EmailProcessor(
        gmail_client=gmail_client,
        rule_engine=rule_engine,
        ai_analyzer=ai_analyzer,
        suggestion_manager=suggestion_manager,
        notification_service=notification_service,
        topic_matcher=topic_matcher,
    )

    return processor


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Gmail Automator - AI-powered email automation"
    )
    parser.add_argument(
        "--config",
        "-c",
        default="config.yaml",
        help="Path to config file (default: config.yaml)",
    )
    parser.add_argument(
        "--no-web",
        action="store_true",
        help="Run without web interface (CLI mode)",
    )
    parser.add_argument(
        "--process-once",
        action="store_true",
        help="Process emails once and exit",
    )
    parser.add_argument(
        "--port",
        "-p",
        type=int,
        help="Override web server port",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug mode",
    )

    args = parser.parse_args()

    # Load configuration
    config = load_config(args.config)

    # Setup logging
    setup_logging(config)
    logger = logging.getLogger(__name__)

    logger.info("Starting Gmail Automator...")

    # Create processor
    processor = create_processor(config)

    # Authenticate with Gmail
    try:
        logger.info("Authenticating with Gmail API...")
        processor.gmail.authenticate()
        logger.info("Gmail authentication successful")
    except FileNotFoundError as e:
        logger.error(f"Gmail authentication failed: {e}")
        logger.error("Please download credentials.json from Google Cloud Console")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Gmail authentication failed: {e}")
        sys.exit(1)

    # Process once mode
    if args.process_once:
        logger.info("Processing emails (one-time mode)...")
        gmail_config = config.get("gmail", {})
        stats = processor.process_emails(
            max_emails=gmail_config.get("max_emails_per_poll", 20)
        )
        logger.info(f"Processing complete: {stats}")
        return

    # CLI mode (no web interface)
    if args.no_web:
        logger.info("Running in CLI mode (no web interface)")
        gmail_config = config.get("gmail", {})
        interval = gmail_config.get("poll_interval_seconds", 60)

        # Setup signal handler for graceful shutdown
        def signal_handler(sig, frame):
            logger.info("Received shutdown signal")
            processor.stop_polling()
            sys.exit(0)

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

        # Start polling
        processor.start_polling(interval)
        logger.info(f"Polling for emails every {interval} seconds. Press Ctrl+C to stop.")

        # Keep main thread alive
        try:
            while processor.is_running():
                signal.pause()
        except (KeyboardInterrupt, SystemExit):
            processor.stop_polling()

        return

    # Web mode (default)
    web_config = config.get("web", {})
    host = web_config.get("host", "0.0.0.0")
    port = args.port or web_config.get("port", 5000)
    secret_key = web_config.get("secret_key") or os.urandom(24).hex()

    # Create Flask app
    app = create_app(
        processor=processor,
        secret_key=secret_key,
        watch_topics=config.get("watch_topics", []),
    )

    # Setup signal handler
    def signal_handler(sig, frame):
        logger.info("Received shutdown signal")
        processor.stop_polling()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    logger.info(f"Starting web server on http://{host}:{port}")

    # Run Flask app
    app.run(
        host=host,
        port=port,
        debug=args.debug,
        use_reloader=False,  # Disable reloader to prevent double initialization
    )


if __name__ == "__main__":
    main()
