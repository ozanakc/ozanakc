# Gmail Automator

AI-powered Gmail automation system that learns from your decisions. When an email doesn't match any existing rule, it uses Claude AI to analyze the email and suggest an action for your approval. Approved suggestions automatically create new rules.

## Features

- **Gmail Integration**: Full Gmail API support with OAuth2 authentication
- **Rule Engine**: Flexible rule matching with multiple conditions (sender, subject, body keywords, regex)
- **AI-Powered Learning**: Claude AI analyzes unmatched emails and suggests actions
- **Topic Watching**: Get notified immediately when emails mention specific topics
- **Web Dashboard**: Clean, modern interface for managing rules and reviewing suggestions
- **Notifications**: Console, webhook (Slack/Teams), and Telegram support

## Quick Start

### 1. Prerequisites

- Python 3.10+
- Google Cloud Console account
- Anthropic API key

### 2. Gmail API Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or select existing)
3. Enable the Gmail API:
   - Navigate to "APIs & Services" > "Library"
   - Search for "Gmail API"
   - Click "Enable"
4. Create OAuth credentials:
   - Go to "APIs & Services" > "Credentials"
   - Click "Create Credentials" > "OAuth client ID"
   - Select "Desktop app" as application type
   - Download the credentials JSON file
   - Rename it to `credentials.json` and place in project root

### 3. Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/gmail-automator.git
cd gmail-automator

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 4. Configuration

Create a `.env` file with your API keys:

```bash
ANTHROPIC_API_KEY=your-anthropic-api-key
SECRET_KEY=your-random-secret-key
```

Or set them as environment variables:

```bash
export ANTHROPIC_API_KEY=your-anthropic-api-key
export SECRET_KEY=your-random-secret-key
```

Edit `config.yaml` to customize settings:

```yaml
gmail:
  credentials_path: credentials.json
  poll_interval_seconds: 60
  max_emails_per_poll: 20

watch_topics:
  - "urgent"
  - "GITEX"
  - "investor"
```

### 5. First Run

```bash
python run.py
```

On first run:
1. A browser window will open for Gmail authentication
2. Grant the requested permissions
3. The web interface will start at http://localhost:5000

## Usage

### Web Interface

- **Dashboard**: View processing statistics and recent activity
- **Suggestions**: Review and approve/reject AI suggestions
- **Rules**: Manage email processing rules
- **Settings**: Configure polling and watch topics

### Command Line Options

```bash
# Run with web interface (default)
python run.py

# Run without web interface (CLI mode)
python run.py --no-web

# Process emails once and exit
python run.py --process-once

# Use custom config file
python run.py --config my-config.yaml

# Custom port
python run.py --port 8080

# Debug mode
python run.py --debug
```

### Docker Deployment

```bash
# Build and run with Docker Compose
docker-compose up -d

# View logs
docker-compose logs -f

# Stop
docker-compose down
```

Make sure to:
1. Place `credentials.json` in the project root
2. Set `ANTHROPIC_API_KEY` in `.env` or environment

## Rule Configuration

Rules support these conditions (combined with AND logic):

| Condition | Description |
|-----------|-------------|
| `sender_domain` | Match sender's email domain |
| `sender_contains` | Partial match on sender name/email |
| `subject_contains` | Partial match on subject |
| `subject_regex` | Regex pattern for subject |
| `body_keywords` | Any keyword matches (OR) |
| `body_keywords_all` | All keywords must match (AND) |

Available actions:

| Action | Description |
|--------|-------------|
| `archive` | Remove from inbox |
| `delete` | Move to trash |
| `label` | Add a Gmail label |
| `star` | Star the email |
| `mark_read` | Mark as read |
| `summarize` | Generate AI summary and notify |
| `notify` | Send notification |

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/stats` | GET | Get processing statistics |
| `/api/suggestions` | GET | Get pending suggestions |
| `/api/suggestions/{id}/approve` | POST | Approve a suggestion |
| `/api/suggestions/{id}/reject` | POST | Reject a suggestion |
| `/api/rules` | GET | Get all rules |
| `/api/process` | POST | Trigger email processing |
| `/api/recent` | GET | Get recently processed emails |

## Project Structure

```
gmail-automator/
├── config.yaml              # Configuration file
├── requirements.txt         # Python dependencies
├── setup.py                 # Package setup
├── run.py                   # Main entry point
├── Dockerfile               # Docker image definition
├── docker-compose.yml       # Docker Compose config
├── src/
│   ├── __init__.py
│   ├── gmail_client.py      # Gmail API wrapper
│   ├── rule_engine.py       # Rule matching logic
│   ├── ai_analyzer.py       # Claude AI integration
│   ├── suggestion_manager.py # Pending suggestions
│   ├── notification.py      # Notifications
│   ├── processor.py         # Main orchestrator
│   └── models.py            # Data classes
├── web/
│   ├── app.py               # Flask application
│   ├── templates/           # HTML templates
│   └── static/              # CSS files
└── data/                    # Persisted data (gitignored)
    ├── rules.json
    ├── suggestions.json
    └── processed.json
```

## How It Works

1. **Email Arrives**: New unread email detected in inbox
2. **Rule Matching**: Check against existing rules in priority order
3. **If Match**: Execute configured actions (archive, label, etc.)
4. **If No Match**: Send to Claude AI for analysis
5. **AI Suggests**: Returns action, category, importance, and suggested rule
6. **User Reviews**: Approve or reject in web interface
7. **If Approved**:
   - Execute action on email
   - Create new rule for future emails
8. **Learning**: Similar future emails are auto-processed

## Notifications

### Webhook (Slack/Teams)

Set `webhook_url` in config to receive notifications:

```yaml
notifications:
  webhook_url: https://hooks.slack.com/services/YOUR/WEBHOOK/URL
```

### Telegram

1. Create a bot with [@BotFather](https://t.me/botfather)
2. Get your chat ID by messaging [@userinfobot](https://t.me/userinfobot)
3. Configure in config.yaml:

```yaml
notifications:
  telegram_bot_token: YOUR_BOT_TOKEN
  telegram_chat_id: YOUR_CHAT_ID
```

## Troubleshooting

### Gmail Authentication Issues

- Ensure `credentials.json` is in project root
- Delete `data/token.pickle` to re-authenticate
- Check that Gmail API is enabled in Google Cloud Console

### AI Analysis Not Working

- Verify `ANTHROPIC_API_KEY` is set correctly
- Check API key has sufficient credits
- Review logs for API error messages

### Emails Not Processing

- Check polling is active (green indicator in dashboard)
- Verify Gmail authentication is working
- Check logs for error messages

## Security Notes

- Store `credentials.json` and `.env` securely
- Never commit sensitive files to git
- Use environment variables in production
- Review AI suggestions before approving

## License

MIT License - see LICENSE file for details.
