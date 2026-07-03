import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes

from app.config import settings

logger = logging.getLogger("bot")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    name = user.first_name if user else "there"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("Open Shop", web_app=WebAppInfo(url=settings.webapp_url))]]
    )
    await update.message.reply_text(
        f"Hi {name}!\nTap the button below to start shopping.",
        reply_markup=keyboard,
    )


def build_application() -> Application:
    application = Application.builder().token(settings.bot_token).build()
    application.add_handler(CommandHandler("start", start))
    return application


async def run_polling(application: Application) -> None:
    """Start the bot in long-polling mode without blocking the event loop."""
    await application.initialize()
    await application.start()
    await application.updater.start_polling(drop_pending_updates=True)
    logger.info("Telegram bot started (long polling).")


async def stop_polling(application: Application) -> None:
    if application.updater:
        await application.updater.stop()
    await application.stop()
    await application.shutdown()
    logger.info("Telegram bot stopped.")
