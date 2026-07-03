import logging

from telegram import Bot
from telegram.error import TelegramError

from app.config import settings

logger = logging.getLogger("bot.notifications")

_bot: Bot | None = None

STATUS_LABELS = {
    "received": "Received",
    "pending": "Pending",
    "processing": "Processing",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
}


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        _bot = Bot(token=settings.bot_token)
    return _bot


async def _send(chat_id: int, text: str) -> None:
    if not settings.enable_bot or not chat_id:
        return
    try:
        await get_bot().send_message(chat_id=chat_id, text=text, parse_mode="HTML")
    except TelegramError as exc:
        # Never let a notification failure break the order flow.
        logger.warning("Failed to send Telegram message to %s: %s", chat_id, exc)


async def notify_buyer_order_placed(user_id: int, order_id: int, total: float) -> None:
    await _send(
        user_id,
        f"<b>Order #{order_id} confirmed</b>\n\n"
        f"Total: <b>${total:.2f}</b>\n"
        f"We'll let you know when the status changes. Thank you for your order!",
    )


async def notify_buyer_status_changed(user_id: int, order_id: int, status: str) -> None:
    label = STATUS_LABELS.get(status, status)
    await _send(
        user_id,
        f"<b>Order #{order_id}</b> status updated: <b>{label}</b>",
    )


async def notify_admin_new_order(order_id: int, customer_name: str, total: float) -> None:
    await _send(
        settings.admin_chat_id,
        f"<b>New order #{order_id}</b>\n"
        f"Customer: {customer_name}\n"
        f"Total: <b>${total:.2f}</b>",
    )
