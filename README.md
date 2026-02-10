# RSS Subscribe Pusher

A Telegram Bot to forward RSS feeds to Telegram channels/groups. Configuration is managed via Nacos and local JSON files.

## Features

- **Nacos Integration**: Fetches sensitive configuration (Bot Token, Admin IDs) from a Nacos Config Server.
- **Multi-Group Support**: Supports multiple Telegram groups/channels, each with its own subscription list.
- **Custom Intervals**: Configure fetch intervals per group (10s, 30s, 1m, 2m, 5m, 10m).
- **RSSHub Friendly**: Uses `cloudscraper` to bypass Cloudflare protection commonly found on RSSHub instances.
- **Bot Management**: Manage subscriptions and settings directly via Telegram commands.

## Requirements

- Python 3.8+
- Nacos Server (running on LAN or accessible)
- Telegram Bot Token

## Installation

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Configuration

### Nacos Configuration

You must have a Nacos server running. Create a configuration with the following details:

- **Data ID**: `rss-pusher-config` (default, configurable via env)
- **Group**: `DEFAULT_GROUP` (default)
- **Format**: JSON

**Content Example:**
```json
{
    "telegram_token": "YOUR_TELEGRAM_BOT_TOKEN",
    "admin_ids": [123456789, 987654321]
}
```

### Environment Variables

You can configure the Nacos connection via environment variables:

- `NACOS_SERVER_ADDR`: Nacos server address (default: `127.0.0.1:8848`)
- `NACOS_NAMESPACE`: Nacos namespace ID (default: public/empty)
- `NACOS_DATA_ID`: Config Data ID (default: `rss-pusher-config`)
- `NACOS_GROUP`: Config Group (default: `DEFAULT_GROUP`)
- `NACOS_USERNAME`: Nacos username (optional)
- `NACOS_PASSWORD`: Nacos password (optional)

## Usage

Run the bot:
```bash
python main.py
```

## Bot Commands

### In Group/Channel
- `/add <url> <name>`: Add a new RSS feed subscription.
- `/remove <url>`: Remove a subscription.
- `/list`: List all active subscriptions and current interval.
- `/interval <time>`: Set the fetch interval (Enum: 10s, 30s, 1m, 2m, 5m, 10m).

### Private Chat (Admins Only)
Admins configured in Nacos can manage any group by providing the `chat_id` as the first argument:

- `/add <chat_id> <url> <name>`
- `/remove <chat_id> <url>`
- `/list <chat_id>` (or just `/list` to see all configured chats)
- `/interval <chat_id> <time>`

## Data Storage

- `subscriptions.json`: Stores the mapping of Chat IDs to Feed URLs and intervals.
- `processed_entries.json`: Stores the IDs of already sent RSS entries to prevent duplicates.
