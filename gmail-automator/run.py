#!/usr/bin/env python3
"""
Gmail Automator - Main Entry Point

This script starts the Gmail Automator service with both the web interface
and background email processing.

Usage:
    python run.py                    # Start with default settings
    python run.py --web-only         # Start only the web interface
    python run.py --process-only     # Run email processing once and exit
    python run.py --no-background    # Start web without background processing
"""

import argparse
import logging
import os
import signal
import sys
import threading
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.processor import EmailProcessor
from web.app import create_app


def setup_logging(level: str = "INFO") -> None:
    """Configure logging for the application."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ]
    )

    # Reduce noise from third-party libraries
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)
    logging.getLogger("google").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Gmail Automator - AI-powered email automation"
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to configuration file (default: config.yaml)"
    )
    parser.add_argument(
        "--web-only",
        action="store_true",
        help="Start only the web interface without background processing"
    )
    parser.add_argument(
        "--process-only",
        action="store_true",
        help="Run email processing once and exit"
    )
    parser.add_argument(
        "--no-background",
        action="store_true",
        help="Start web interface without background processing"
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Web server host (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="Web server port (default: 5000)"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug mode"
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)"
    )

    args = parser.parse_args()

    # Setup logging
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    # Check for required configuration
    if not os.path.exists(args.config):
        logger.error(f"Configuration file not found: {args.config}")
        logger.info("Please create a config.yaml file. See README.md for details.")
        sys.exit(1)

    # Check for API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        logger.warning("ANTHROPIC_API_KEY not set - AI analysis will be disabled")

    try:
        # Initialize processor
        logger.info("Initializing Gmail Automator...")
        processor = EmailProcessor(config_path=args.config)

        # Authenticate with Gmail
        logger.info("Authenticating with Gmail API...")
        processor.authenticate()
        logger.info("Authentication successful!")

        if args.process_only:
            # One-time processing
            logger.info("Running one-time email processing...")
            stats = processor.process_emails()
            logger.info(f"Processing complete: {stats}")
            return

        # Setup signal handlers for graceful shutdown
        shutdown_event = threading.Event()

        def signal_handler(signum, frame):
            logger.info("Shutdown signal received...")
            shutdown_event.set()
            processor.stop_background_processing()
            sys.exit(0)

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

        # Start background processing (unless disabled)
        if not args.web_only and not args.no_background:
            logger.info("Starting background email processing...")
            processor.start_background_processing()

        # Create and run web application
        app = create_app(processor)

        # Get web config
        web_config = processor.config.get("web", {})
        host = args.host or web_config.get("host", "0.0.0.0")
        port = args.port or web_config.get("port", 5000)
        debug = args.debug or web_config.get("debug", False)

        logger.info(f"Starting web interface at http://{host}:{port}")
        print("\n" + "=" * 60)
        print("  Gmail Automator is running!")
        print("=" * 60)
        print(f"  Web Interface: http://{host}:{port}")
        print(f"  Background Processing: {'Enabled' if not args.no_background and not args.web_only else 'Disabled'}")
        print("=" * 60)
        print("  Press Ctrl+C to stop\n")

        app.run(
            host=host,
            port=port,
            debug=debug,
            use_reloader=False,  # Disable reloader to prevent duplicate threads
        )

    except FileNotFoundError as e:
        logger.error(str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        processor.stop_background_processing()
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
