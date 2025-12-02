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
from typing import Dict, List, Set

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, TypeHandler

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
ProfileConfig = Dict[str, str]


def _normalize_key(slug: str) -> str:
    return slug.strip().upper().replace("-", "_")


def load_profiles() -> Dict[str, ProfileConfig]:
    profiles: Dict[str, ProfileConfig] = {}
    raw_profiles = os.environ.get("POLIMI_PROFILES", "")
    slugs = [slug.strip() for slug in raw_profiles.split(",") if slug.strip()]

    def add_profile(slug: str, username: str, password: str, secret: str) -> None:
        if not username or not password or not secret:
            return
        key = _normalize_key(slug)
        label = os.environ.get(f"POLIMI_LABEL_{key}") or slug
        profiles[slug] = {
            "username": username,
            "password": password,
            "totp": secret,
            "label": label,
        }

    if not slugs:
        add_profile(
            "default",
            os.environ.get("POLIMI_USERNAME", ""),
            os.environ.get("POLIMI_PASSWORD", ""),
            os.environ.get("POLIMI_TOTP_SECRET", ""),
        )
    else:
        for slug in slugs:
            key = _normalize_key(slug)
            add_profile(
                slug,
                os.environ.get(f"POLIMI_USERNAME_{key}", ""),
                os.environ.get(f"POLIMI_PASSWORD_{key}", ""),
                os.environ.get(f"POLIMI_TOTP_SECRET_{key}", ""),
            )

    if not profiles:
        logger.warning("No credential profiles configured. Set POLIMI_USERNAME or POLIMI_PROFILES.")
    else:
        logger.info("Loaded credential profiles: %s", ", ".join(profiles.keys()))
    return profiles


PROFILES = load_profiles()


def format_logs(logs: List[str]) -> str:
    if not logs:
        return "_بدون لاگ._"
    trimmed = logs[-MAX_LOG_LINES:]
    return "\n".join(f"- {line}" for line in trimmed)


def build_result_message(result: dict, profile_label: str | None = None) -> str:
    status = "✅ ورود موفق بود." if result.get("success") else "❌ ورود ناموفق بود."
    parts = []
    if profile_label:
        parts.append(f"*پروفایل:* `{profile_label}`")
    parts.append(status)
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
    keyboard = ReplyKeyboardMarkup(
        [["/login"]],
        resize_keyboard=True,
        one_time_keyboard=False,
    )
    await update.message.reply_text(
        "سلام! برای آغاز ورود فقط دکمه /login را لمس کن یا از دکمه‌های پروفایل استفاده کن.",
        reply_markup=keyboard,
    )


async def login_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    logger.info("/login invoked by user=%s", user.id if user else None)
    if not user or not is_authorized(user.id):
        await update.message.reply_text("اجازه دسترسی نداری.")
        return

    if not PROFILES:
        await update.message.reply_text("هیچ پروفایل معتبری تنظیم نشده است.")
        return
    if len(PROFILES) == 1:
        slug, creds = next(iter(PROFILES.items()))
        await run_login_for_profile(
            context,
            chat_id=update.effective_chat.id,
            slug=slug,
            creds=creds,
            reply_to_message_id=update.message.message_id if update.message else None,
        )
        return

    keyboard = [
        [InlineKeyboardButton(profile["label"], callback_data=f"login:{slug}")]
        for slug, profile in PROFILES.items()
    ]
    await update.message.reply_text(
        "لطفاً پروفایل مورد نظر را انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    keyboard = ReplyKeyboardMarkup(
        [["/login"]],
        resize_keyboard=True,
    )
    await update.message.reply_text(
        "فرمان‌های موجود:\n/login - اجرای فرآیند ورود\n/help - نمایش این پیام",
        reply_markup=keyboard,
    )


async def log_every_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.debug("Raw update: %s", update)


async def login_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info("Callback received: %s", update)
    query = update.callback_query
    await query.answer()
    if not query.data or not query.data.startswith("login:"):
        await query.edit_message_text("درخواست نامعتبر بود.")
        return

    slug = query.data.split(":", 1)[1]
    creds = PROFILES.get(slug)
    if not creds:
        await query.edit_message_text("پروفایل پیدا نشد. تنظیمات را بررسی کن.")
        return

    logger.info("Button clicked for profile=%s by user=%s", slug, update.effective_user.id if update.effective_user else "unknown")
    await query.edit_message_reply_markup(reply_markup=None)

    chat_id = query.message.chat_id if query.message else (query.from_user.id if query.from_user else None)
    if chat_id is None:
        await query.edit_message_text("chat نامشخص بود، نمی‌توانم نتیجه را ارسال کنم.")
        return

    reply_to = query.message.message_id if query.message else None
    await run_login_for_profile(context, chat_id=chat_id, slug=slug, creds=creds, reply_to_message_id=reply_to)


async def run_login_for_profile(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    slug: str,
    creds: ProfileConfig,
    reply_to_message_id: int | None = None,
) -> None:
    progress = await context.bot.send_message(
        chat_id=chat_id,
        text=f"اجرای Selenium برای پروفایل «{creds['label']}» ...",
        reply_to_message_id=reply_to_message_id,
    )
    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            partial(
                perform_login,
                username=creds["username"],
                password=creds["password"],
                totp_secret=creds["totp"],
                headless=RUN_HEADLESS,
            ),
        )
    except Exception as exc:
        logger.exception("Login failed for profile %s", slug)
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=progress.message_id,
            text=f"❌ اجرای پروفایل «{creds['label']}» با خطا مواجه شد:\n`{exc}`",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    await context.bot.edit_message_text(
        chat_id=chat_id,
        message_id=progress.message_id,
        text=build_result_message(result, creds["label"]),
        parse_mode=ParseMode.MARKDOWN,
    )


def main() -> None:
    ensure_configuration()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("login", login_command))
    app.add_handler(CallbackQueryHandler(login_button))
    app.add_handler(TypeHandler(Update, log_every_update), group=-1)

    logger.info("Bot started. Waiting for commands...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
