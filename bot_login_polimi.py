"""
Simple Telegram bot wrapper around the Polimi login automation.

Usage
-----
1. Install dependencies (once):
       pip install python-telegram-bot==21.5 selenium webdriver-manager pyotp
2. Export configuration:
       export TELEGRAM_BOT_TOKEN="123:ABC"
       export TELEGRAM_ALLOWED_USER_IDS="11111111,22222222"   # optional
       export LOGIN_HEADLESS="1"                             # run Chrome headless
3. Run:
       python test/bot_login_polimi.py
"""

import asyncio
import logging
import os
from functools import partial
from typing import List, Set

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

from login_polimi import perform_login

from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger("login-bot")

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED_USERS: Set[int] = {
    int(uid.strip())
    for uid in os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").split(",")
    if uid.strip().isdigit()
}
RUN_HEADLESS = os.environ.get("LOGIN_HEADLESS", "1") != "0"
MAX_LOG_LINES = int(os.environ.get("TELEGRAM_LOG_LINES", "12"))


def format_logs(logs: List[str]) -> str:
    if not logs:
        return "_بدون لاگ._"
    trimmed = logs[-MAX_LOG_LINES:]
    return "\n".join(f"- {line}" for line in trimmed)


def build_result_message(result: dict) -> str:
    status = "✅ ورود موفق بود." if result.get("success") else "❌ ورود ناموفق بود."
    parts = [status]
    if result.get("token"):
        parts.append(f"`Token:` `{result['token']}`")
    if result.get("error"):
        parts.append(f"_Error:_ `{result['error']}`")
    parts.append("")
    parts.append("*Logs:*")
    parts.append(format_logs(result.get("logs", [])))
    return "\n".join(parts)


def ensure_configuration() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is required.")


def is_authorized(user_id: int) -> bool:
    return not ALLOWED_USERS or user_id in ALLOWED_USERS


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("سلام! از فرمان /login برای اجرای احراز هویت استفاده کن.")


async def login_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not is_authorized(user.id):
        await update.message.reply_text("اجازه دسترسی نداری.")
        return

    await update.message.reply_text("در حال اجرای Selenium، چند لحظه منتظر بمان...")
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, partial(perform_login, headless=RUN_HEADLESS))
    await update.message.reply_text(build_result_message(result), parse_mode=ParseMode.MARKDOWN)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("فرمان‌های موجود:\n/login - اجرای فرآیند ورود\n/help - نمایش این پیام")


def main() -> None:
    ensure_configuration()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("login", login_command))

    logger.info("Bot started. Waiting for commands...")
    app.run_polling()


if __name__ == "__main__":
    main()
