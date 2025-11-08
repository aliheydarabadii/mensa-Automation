# mensa Login Automation + Telegram Bot

This mini-project automates the Polimi/360Welfare login flow with Selenium and allows you to trigger it manually or remotely through a Telegram bot.

## Contents

- `test/login_polimi.py` – standalone script that performs the login, handles the 2FA TOTP step, and returns a structured result.
- `test/bot_login_polimi.py` – Telegram bot that runs the same login helper when you send the `/login` command.

## Requirements

- Python 3.9+
- Google Chrome or Chromium
- `pip install python-telegram-bot==21.5 selenium webdriver-manager pyotp`

> **Security tip:** never hardcode credentials or TOTP secrets in the scripts when deploying. Use environment variables instead.

## Configuration

Set these environment variables before running either script (command examples for macOS/Linux shells):

```bash
export POLIMI_USERNAME="your_username"
export POLIMI_PASSWORD="your_password"
export POLIMI_TOTP_SECRET="BASE32_SECRET"
```

You can override the defaults by passing them into `perform_login(...)`, but environment variables keep secrets outside the repo.

### Telegram-specific variables

```bash
export TELEGRAM_BOT_TOKEN="123456:ABCDEF"             # required
export TELEGRAM_ALLOWED_USER_IDS="11111,22222"        # optional, comma-separated numeric IDs
export LOGIN_HEADLESS="1"                             # "0" to see the Chrome window
export TELEGRAM_LOG_LINES="12"                        # number of log lines to send back
```

Find your Telegram user ID by chatting with @RawDataBot or similar services.

## Running the Selenium script directly

```bash
python test/login_polimi.py
```

The script prints logs and exits with a summary of success/error plus the extracted token if the page exposes one (`#numToken`).

## Running the Telegram bot

```bash
python test/bot_login_polimi.py
```

Send `/login` to your bot. It will:

1. Ensure you are an authorized user (if `TELEGRAM_ALLOWED_USER_IDS` is set).
2. Launch Selenium (headless by default).
3. Reply with success/failure, the token (if found), and the latest log lines.

Use `/help` or `/start` for quick instructions inside Telegram.

## Troubleshooting

- **ChromeDriver mismatch**: `webdriver-manager` downloads the right driver automatically, but make sure Chrome is updated.
- **Permission errors while compiling/running**: point `PYTHONPYCACHEPREFIX` to a writable folder if your Python cannot write to its default cache.
- **Selector changes**: if the 360Welfare UI changes, adjust the XPath selectors in `perform_login`.

Feel free to extend the bot with additional commands (e.g., `/status`, scheduled checks) depending on your workflow.
