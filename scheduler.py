import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram import Bot
from telegram.error import TelegramError

import database as db

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


def job_id(channel_id: int) -> str:
    return f"channel_{channel_id}"


async def send_broadcast(channel_id: int, bot: Bot):
    """Send the next message in rotation to the channel."""
    channel = db.get_channel(channel_id)
    if not channel or not channel["enabled"]:
        return

    message = db.get_next_message(channel_id)
    if message is None:
        logger.info("Channel %s has no messages to send", channel_id)
        return

    chat_id = channel["chat_id"]
    try:
        if message["content_type"] == "text":
            await bot.send_message(chat_id=chat_id, text=message["text_content"])
        elif message["content_type"] == "photo":
            await bot.send_photo(
                chat_id=chat_id,
                photo=message["file_id"],
                caption=message["text_content"] or None,
            )
        elif message["content_type"] == "video":
            await bot.send_video(
                chat_id=chat_id,
                video=message["file_id"],
                caption=message["text_content"] or None,
            )
        elif message["content_type"] == "document":
            await bot.send_document(
                chat_id=chat_id,
                document=message["file_id"],
                caption=message["text_content"] or None,
            )
        elif message["content_type"] == "animation":
            await bot.send_animation(
                chat_id=chat_id,
                animation=message["file_id"],
                caption=message["text_content"] or None,
            )
    except TelegramError as e:
        logger.error("Failed to send broadcast to channel %s: %s", channel_id, e)


def schedule_channel(channel_id: int, interval_minutes: int, bot: Bot):
    """Add or update a periodic job for the given channel."""
    remove_channel_job(channel_id)
    if interval_minutes and interval_minutes > 0:
        scheduler.add_job(
            send_broadcast,
            "interval",
            minutes=interval_minutes,
            id=job_id(channel_id),
            args=[channel_id, bot],
            replace_existing=True,
            max_instances=1,
        )


def remove_channel_job(channel_id: int):
    job = scheduler.get_job(job_id(channel_id))
    if job:
        scheduler.remove_job(job_id(channel_id))


def init_scheduler(bot: Bot):
    """Load all enabled channels from DB and schedule their jobs."""
    if not scheduler.running:
        scheduler.start()

    for channel in db.get_all_enabled_channels():
        if channel["interval_minutes"] and channel["interval_minutes"] > 0:
            schedule_channel(channel["id"], channel["interval_minutes"], bot)
