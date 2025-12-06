# Gmail Automator

AI-powered email automation for Gmail Workspace. This on-premise solution reads emails from Gmail, processes them based on rules, and **learns from your decisions** using Claude AI.

## Features

- **Gmail API Integration**: Uses OAuth2 for secure access to Gmail Workspace
- **Rule Engine**: Flexible rule system with multiple conditions and actions
- **AI-Powered Learning**: When no rule matches, Claude AI analyzes the email and suggests actions
- **Approval Workflow**: Review AI suggestions and automatically create new rules
- **Topic Watching**: Get notified when emails mention specific topics
- **Web Interface**: Modern, responsive dashboard for management
- **Multiple Notification Channels**: Console, Webhook (Slack/Teams), Telegram

## Quick Start

### Prerequisites

- Python 3.10+
- Google Cloud Project with Gmail API enabled
- Anthropic API key (for Claude)

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/gmail-automator.git
   cd gmail-automator
   ```

2. **Create virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up Google OAuth credentials** (see [Gmail API Setup](#gmail-api-setup) below)

5. **Set environment variables**
   ```bash
   export ANTHROPIC_API_KEY=your_api_key_here
   export SECRET_KEY=your_random_secret_key
   ```

6. **Run the application**
   ```bash
   python run.py
   ```

7. **Open the web interface**
   Navigate to http://localhost:5000

## Gmail API Setup

### Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the **Gmail API**:
   - Go to "APIs & Services" > "Library"
   - Search for "Gmail API"
   - Click "Enable"

### Step 2: Configure OAuth Consent Screen

1. Go to "APIs & Services" > "OAuth consent screen"
2. Select "Internal" (for Workspace) or "External" (for personal Gmail)
3. Fill in the required fields:
   - App name: "Gmail Automator"
   - User support email: Your email
   - Developer contact: Your email
4. Add scopes:
   - `https://www.googleapis.com/auth/gmail.modify`
   - `https://www.googleapis.com/auth/gmail.labels`
5. Save and continue

### Step 3: Create OAuth Credentials

1. Go to "APIs & Services" > "Credentials"
2. Click "Create Credentials" > "OAuth client ID"
3. Select "Desktop app" as application type
4. Name it "Gmail Automator Desktop"
5. Click "Create"
6. Download the JSON file and save it as `credentials.json` in the project root

### Step 4: First Run Authentication

When you run the application for the first time:
1. A browser window will open
2. Sign in with your Google account
3. Grant the requested permissions
4. The token will be saved locally for future use

## Configuration

Edit `config.yaml` to customize the application:

```yaml
gmail:
  credentials_path: credentials.json
  token_path: data/token.pickle
  poll_interval_seconds: 60
  max_emails_per_poll: 20

anthropic:
  api_key: ${ANTHROPIC_API_KEY}
  model: claude-sonnet-4-20250514

notifications:
  console_enabled: true
  webhook_url: null  # Slack/Teams webhook
  telegram_bot_token: null
  telegram_chat_id: null

watch_topics:
  - "GITEX"
  - "investor"
  - "urgent"

web:
  host: 0.0.0.0
  port: 5000
```

## Usage

### Command Line Options

```bash
# Start with default settings
python run.py

# Start only the web interface (no background processing)
python run.py --web-only

# Process emails once and exit
python run.py --process-only

# Custom host and port
python run.py --host 127.0.0.1 --port 8080

# Enable debug mode
python run.py --debug
```

### Creating Rules

Rules can be created in two ways:

1. **Manually** via the web interface:
   - Go to "Rules" > "New Rule"
   - Define conditions (sender, subject, body keywords)
   - Choose actions (archive, label, delete, etc.)

2. **From AI suggestions**:
   - When an email doesn't match any rule, AI analyzes it
   - Review the suggestion in "Suggestions"
   - Click "Approve & Create Rule" to add the rule

### Rule Conditions

| Condition | Description |
|-----------|-------------|
| `sender_contains` | Partial match on sender email/name |
| `sender_domain` | Exact match on sender's domain |
| `subject_contains` | Partial match on subject line |
| `subject_regex` | Regular expression for subject |
| `body_keywords` | Any keyword matches (OR logic) |
| `body_keywords_all` | All keywords must match (AND logic) |

### Available Actions

| Action | Description |
|--------|-------------|
| `archive` | Remove from inbox |
| `delete` | Move to trash |
| `label` | Add a Gmail label |
| `star` | Star the email |
| `mark_read` | Mark as read |
| `summarize` | Generate AI summary |
| `notify` | Send notification |

## Docker Deployment

### Using Docker Compose (Recommended)

1. **Create `.env` file**
   ```bash
   ANTHROPIC_API_KEY=your_api_key
   SECRET_KEY=your_secret_key
   ```

2. **Place your credentials.json in the project root**

3. **Start the container**
   ```bash
   docker-compose up -d
   ```

4. **First-time OAuth**
   - Run manually first time: `docker-compose run gmail-automator python run.py`
   - Complete OAuth in browser
   - Then restart with: `docker-compose up -d`

### Using Docker Directly

```bash
docker build -t gmail-automator .

docker run -d \
  -p 5000:5000 \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/credentials.json:/app/credentials.json:ro \
  -v $(pwd)/config.yaml:/app/config.yaml:ro \
  -e ANTHROPIC_API_KEY=your_api_key \
  -e SECRET_KEY=your_secret_key \
  gmail-automator
```

## Architecture

```
gmail-automator/
├── src/
│   ├── models.py          # Data classes and storage
│   ├── gmail_client.py    # Gmail API wrapper
│   ├── rule_engine.py     # Rule matching logic
│   ├── ai_analyzer.py     # Claude integration
│   ├── suggestion_manager.py  # Approval workflow
│   ├── notification.py    # Notification handlers
│   └── processor.py       # Main orchestrator
├── web/
│   ├── app.py            # Flask application
│   ├── templates/        # HTML templates
│   └── static/           # CSS/JS assets
├── data/                 # Persisted data (gitignored)
├── config.yaml           # Configuration
├── run.py               # Entry point
└── docker-compose.yml   # Docker setup
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Dashboard |
| `/suggestions` | GET | View suggestions |
| `/rules` | GET | View rules |
| `/settings` | GET | Settings page |
| `/logs` | GET | Processing logs |
| `/api/process` | POST | Trigger processing |
| `/api/suggestions/{id}/approve` | POST | Approve suggestion |
| `/api/suggestions/{id}/reject` | POST | Reject suggestion |
| `/api/rules/{id}/toggle` | POST | Toggle rule |
| `/api/rules/{id}/delete` | DELETE | Delete rule |

## Notifications

### Webhook (Slack/Teams)

Set `webhook_url` in config to receive notifications in Slack or Microsoft Teams.

### Telegram

1. Create a bot via [@BotFather](https://t.me/botfather)
2. Get your chat ID (message [@userinfobot](https://t.me/userinfobot))
3. Set `telegram_bot_token` and `telegram_chat_id` in config

## Security Notes

- **Never commit** `credentials.json` or `token.pickle`
- Store API keys in environment variables
- Use HTTPS in production (reverse proxy recommended)
- The OAuth token is stored locally and refreshes automatically
- Your data never leaves your server (except Gmail API calls)

## Troubleshooting

### "Credentials file not found"
Ensure `credentials.json` is in the project root and correctly named.

### "Token refresh failed"
Delete `data/token.pickle` and re-authenticate.

### "API key not configured"
Set the `ANTHROPIC_API_KEY` environment variable.

### "Permission denied" errors
Ensure your OAuth consent screen includes the required scopes.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests: `pytest`
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Support

For issues and feature requests, please use the GitHub issue tracker.
