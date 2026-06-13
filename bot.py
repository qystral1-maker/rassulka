import logging
import os

from dotenv import load_dotenv
from telegram import MessageOriginChannel, Update
from telegram.constants import ChatMemberStatus, ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import database as db
import keyboards as kb
from scheduler import init_scheduler, schedule_channel, remove_channel_job

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

load_dotenv()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "PUT_YOUR_TOKEN_HERE")

HELP_TEXT = (
    "<b>Как пользоваться ботом</b>\n\n"
    "1. Добавь меня в свой канал как администратора с правом публикации сообщений.\n"
    "2. Нажми «➕ Добавить канал» и перешли мне любой пост из этого канала "
    "(или отправь его @username, если канал публичный).\n"
    "3. Открой канал в списке и добавь одно или несколько сообщений для рассылки - "
    "текст, фото, видео или документ.\n"
    "4. Настрой расписание - как часто отправлять сообщения.\n"
    "5. Нажми «▶️ Запустить рассылку» - бот будет по очереди публиковать "
    "добавленные сообщения с заданным интервалом.\n\n"
    "Можно добавить сколько угодно каналов и сообщений."
)


# ---------------------- Helper functions ----------------------

async def render_main_menu(update_or_query, text="Главное меню", edit=True):
    if edit and hasattr(update_or_query, "edit_message_text"):
        await update_or_query.edit_message_text(
            text, reply_markup=kb.main_menu_keyboard()
        )
    else:
        await update_or_query.message.reply_text(
            text, reply_markup=kb.main_menu_keyboard()
        )


def channel_summary_text(channel) -> str:
    title = channel["title"] or channel["username"] or str(channel["chat_id"])
    status = "▶️ Активна" if channel["enabled"] else "⏸ Остановлена"
    count = db.get_message_count(channel["id"])
    return (
        f"<b>Канал:</b> {title}\n"
        f"<b>Статус рассылки:</b> {status}\n"
        f"<b>Интервал:</b> {kb.format_interval(channel['interval_minutes'])}\n"
        f"<b>Сообщений в очереди:</b> {count}"
    )


# ---------------------- Command handlers ----------------------

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "👋 Привет! Я помогу настроить автоматическую рассылку сообщений в твои "
        "Telegram-каналы.\n\nВыбери действие:",
        reply_markup=kb.main_menu_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        HELP_TEXT, parse_mode=ParseMode.HTML, reply_markup=kb.back_to_main_keyboard()
    )


# ---------------------- Callback query handler ----------------------

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    owner_id = update.effective_user.id

    await query.answer()

    if data == "noop":
        return

    if data == "main":
        context.user_data.clear()
        await query.edit_message_text(
            "Главное меню. Выбери действие:", reply_markup=kb.main_menu_keyboard()
        )
        return

    if data == "help":
        await query.edit_message_text(
            HELP_TEXT, parse_mode=ParseMode.HTML, reply_markup=kb.back_to_main_keyboard()
        )
        return

    if data.startswith("channels|"):
        page = int(data.split("|")[1])
        channels = db.get_channels(owner_id)
        if not channels:
            await query.edit_message_text(
                "У тебя пока нет добавленных каналов.\n\n"
                "Нажми «➕ Добавить канал», чтобы подключить первый канал.",
                reply_markup=kb.channels_keyboard(channels, page),
            )
            return
        await query.edit_message_text(
            "📺 Твои каналы:", reply_markup=kb.channels_keyboard(channels, page)
        )
        return

    if data == "add_channel":
        context.user_data["awaiting"] = "channel"
        await query.edit_message_text(
            "Добавь меня в свой канал как <b>администратора</b> с правом публикации "
            "сообщений, а затем:\n\n"
            "• перешли мне сюда любой пост из этого канала,\n"
            "или\n"
            "• отправь юзернейм публичного канала в формате <code>@channel</code>.",
            parse_mode=ParseMode.HTML,
            reply_markup=kb.cancel_keyboard("main"),
        )
        return

    if data.startswith("channel|"):
        channel_id = int(data.split("|")[1])
        channel = db.get_channel(channel_id)
        if not channel:
            await query.edit_message_text(
                "Канал не найден.", reply_markup=kb.back_to_main_keyboard()
            )
            return
        await query.edit_message_text(
            channel_summary_text(channel),
            parse_mode=ParseMode.HTML,
            reply_markup=kb.channel_menu_keyboard(channel),
        )
        return

    if data.startswith("messages|"):
        _, channel_id, page = data.split("|")
        channel_id, page = int(channel_id), int(page)
        messages = db.get_messages(channel_id)
        text = "📝 Сообщения для рассылки:" if messages else (
            "Сообщений пока нет.\n\nНажми «➕ Добавить сообщение», чтобы добавить "
            "текст, фото, видео или документ."
        )
        await query.edit_message_text(
            text, reply_markup=kb.messages_keyboard(channel_id, messages, page)
        )
        return

    if data.startswith("add_message|"):
        channel_id = int(data.split("|")[1])
        context.user_data["awaiting"] = ("message", channel_id)
        await query.edit_message_text(
            "Отправь сообщение, которое нужно добавить в очередь рассылки.\n\n"
            "Можно отправить текст, фото, видео или документ (при необходимости — "
            "с подписью).",
            reply_markup=kb.cancel_keyboard(f"messages|{channel_id}|0"),
        )
        return

    if data.startswith("del_message|"):
        _, channel_id, msg_id = data.split("|")
        channel_id, msg_id = int(channel_id), int(msg_id)
        db.delete_message(msg_id, channel_id)
        messages = db.get_messages(channel_id)
        await query.edit_message_text(
            "🗑 Сообщение удалено.\n\n📝 Сообщения для рассылки:"
            if messages else "🗑 Сообщение удалено.\n\nСообщений пока нет.",
            reply_markup=kb.messages_keyboard(channel_id, messages, 0),
        )
        return

    if data.startswith("schedule|"):
        channel_id = int(data.split("|")[1])
        channel = db.get_channel(channel_id)
        await query.edit_message_text(
            f"⏱ Текущий интервал: {kb.format_interval(channel['interval_minutes'])}\n\n"
            "Выбери, как часто отправлять сообщения:",
            reply_markup=kb.schedule_keyboard(channel_id),
        )
        return

    if data.startswith("set_interval|"):
        _, channel_id, minutes = data.split("|")
        channel_id, minutes = int(channel_id), int(minutes)
        db.set_interval(channel_id, minutes)
        channel = db.get_channel(channel_id)
        if channel["enabled"]:
            schedule_channel(channel_id, minutes, context.bot)
        await query.edit_message_text(
            f"✅ Интервал установлен: {kb.format_interval(minutes)}\n\n"
            + channel_summary_text(db.get_channel(channel_id)),
            parse_mode=ParseMode.HTML,
            reply_markup=kb.channel_menu_keyboard(db.get_channel(channel_id)),
        )
        return

    if data.startswith("custom_interval|"):
        channel_id = int(data.split("|")[1])
        context.user_data["awaiting"] = ("interval", channel_id)
        await query.edit_message_text(
            "Введи интервал рассылки в минутах (целое число больше 0).\n"
            "Например: <code>45</code> — рассылка каждые 45 минут.",
            parse_mode=ParseMode.HTML,
            reply_markup=kb.cancel_keyboard(f"schedule|{channel_id}"),
        )
        return

    if data.startswith("toggle|"):
        channel_id = int(data.split("|")[1])
        channel = db.get_channel(channel_id)
        new_state = not channel["enabled"]

        if new_state:
            if db.get_message_count(channel_id) == 0:
                await query.answer(
                    "Сначала добавь хотя бы одно сообщение для рассылки.",
                    show_alert=True,
                )
                return
            if not channel["interval_minutes"]:
                await query.answer(
                    "Сначала настрой расписание рассылки.", show_alert=True
                )
                return

        db.set_enabled(channel_id, new_state)
        if new_state:
            schedule_channel(channel_id, channel["interval_minutes"], context.bot)
        else:
            remove_channel_job(channel_id)

        channel = db.get_channel(channel_id)
        await query.edit_message_text(
            channel_summary_text(channel),
            parse_mode=ParseMode.HTML,
            reply_markup=kb.channel_menu_keyboard(channel),
        )
        return

    if data.startswith("confirm_delete|"):
        channel_id = int(data.split("|")[1])
        channel = db.get_channel(channel_id)
        title = channel["title"] or channel["username"] or str(channel["chat_id"])
        await query.edit_message_text(
            f"Удалить канал «{title}» и все его сообщения рассылки?\n\n"
            "Это действие нельзя отменить.",
            reply_markup=kb.confirm_delete_keyboard(channel_id),
        )
        return

    if data.startswith("delete_channel|"):
        channel_id = int(data.split("|")[1])
        remove_channel_job(channel_id)
        db.delete_channel(channel_id)
        channels = db.get_channels(owner_id)
        await query.edit_message_text(
            "🗑 Канал удалён.\n\n📺 Твои каналы:" if channels else
            "🗑 Канал удалён.\n\nУ тебя пока нет добавленных каналов.",
            reply_markup=kb.channels_keyboard(channels, 0),
        )
        return


# ---------------------- Message handler (for stateful input) ----------------------

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    awaiting = context.user_data.get("awaiting")
    if not awaiting:
        return  # Ignore random messages outside of any flow

    message = update.message
    owner_id = update.effective_user.id

    # ---------- Adding a channel ----------
    if awaiting == "channel":
        chat = None

        if isinstance(message.forward_origin, MessageOriginChannel):
            chat = message.forward_origin.chat
        elif message.text and message.text.strip().startswith("@"):
            username = message.text.strip()
            try:
                chat = await context.bot.get_chat(username)
            except TelegramError as e:
                await message.reply_text(
                    f"Не удалось найти канал {username}: {e.message}\n\n"
                    "Проверь юзернейм и попробуй снова.",
                    reply_markup=kb.cancel_keyboard("main"),
                )
                return
            if chat.type != ChatType.CHANNEL:
                await message.reply_text(
                    "Это не канал. Отправь юзернейм канала или перешли пост из него.",
                    reply_markup=kb.cancel_keyboard("main"),
                )
                return
        else:
            await message.reply_text(
                "Перешли пост из канала или отправь его юзернейм в формате "
                "<code>@channel</code>.",
                parse_mode=ParseMode.HTML,
                reply_markup=kb.cancel_keyboard("main"),
            )
            return

        # Check that the bot is an admin with posting rights
        try:
            member = await context.bot.get_chat_member(chat.id, context.bot.id)
        except TelegramError as e:
            await message.reply_text(
                f"Не удалось проверить права бота в канале: {e.message}\n\n"
                "Убедись, что бот добавлен в канал как администратор.",
                reply_markup=kb.cancel_keyboard("main"),
            )
            return

        is_admin = member.status == ChatMemberStatus.ADMINISTRATOR
        can_post = getattr(member, "can_post_messages", True)
        if not is_admin or not can_post:
            await message.reply_text(
                "Бот должен быть администратором канала с правом публикации "
                "сообщений. Добавь нужные права и попробуй снова.",
                reply_markup=kb.cancel_keyboard("main"),
            )
            return

        channel_id = db.add_channel(
            chat_id=chat.id,
            title=chat.title,
            username=f"@{chat.username}" if chat.username else None,
            owner_id=owner_id,
        )
        context.user_data.clear()
        channel = db.get_channel(channel_id)
        await message.reply_text(
            f"✅ Канал «{channel['title']}» успешно добавлен!\n\n"
            + channel_summary_text(channel),
            parse_mode=ParseMode.HTML,
            reply_markup=kb.channel_menu_keyboard(channel),
        )
        return

    # ---------- Adding a broadcast message ----------
    if isinstance(awaiting, (list, tuple)) and awaiting[0] == "message":
        channel_id = awaiting[1]

        content_type = None
        text_content = None
        file_id = None

        if message.photo:
            content_type = "photo"
            file_id = message.photo[-1].file_id
            text_content = message.caption
        elif message.video:
            content_type = "video"
            file_id = message.video.file_id
            text_content = message.caption
        elif message.animation:
            content_type = "animation"
            file_id = message.animation.file_id
            text_content = message.caption
        elif message.document:
            content_type = "document"
            file_id = message.document.file_id
            text_content = message.caption
        elif message.text:
            content_type = "text"
            text_content = message.text
        else:
            await message.reply_text(
                "Этот тип содержимого пока не поддерживается. Отправь текст, "
                "фото, видео или документ.",
                reply_markup=kb.cancel_keyboard(f"messages|{channel_id}|0"),
            )
            return

        db.add_message(channel_id, content_type, text_content, file_id)
        context.user_data.clear()
        messages = db.get_messages(channel_id)
        await message.reply_text(
            "✅ Сообщение добавлено в очередь рассылки!",
            reply_markup=kb.messages_keyboard(channel_id, messages, 0),
        )
        return

    # ---------- Custom interval ----------
    if isinstance(awaiting, (list, tuple)) and awaiting[0] == "interval":
        channel_id = awaiting[1]

        if not message.text or not message.text.strip().isdigit():
            await message.reply_text(
                "Нужно отправить целое число минут (больше 0). Попробуй снова.",
                reply_markup=kb.cancel_keyboard(f"schedule|{channel_id}"),
            )
            return

        minutes = int(message.text.strip())
        if minutes <= 0:
            await message.reply_text(
                "Интервал должен быть больше 0 минут. Попробуй снова.",
                reply_markup=kb.cancel_keyboard(f"schedule|{channel_id}"),
            )
            return

        db.set_interval(channel_id, minutes)
        channel = db.get_channel(channel_id)
        if channel["enabled"]:
            schedule_channel(channel_id, minutes, context.bot)

        context.user_data.clear()
        await message.reply_text(
            f"✅ Интервал установлен: {kb.format_interval(minutes)}\n\n"
            + channel_summary_text(channel),
            parse_mode=ParseMode.HTML,
            reply_markup=kb.channel_menu_keyboard(channel),
        )
        return


# ---------------------- App bootstrap ----------------------

async def post_init(application: Application):
    init_scheduler(application.bot)
    logger.info("Scheduler initialized")


def main():
    if BOT_TOKEN == "PUT_YOUR_TOKEN_HERE" or not BOT_TOKEN:
        raise RuntimeError(
            "Bot token is not set. Put it into the BOT_TOKEN environment "
            "variable or .env file."
        )

    db.init_db()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(
        MessageHandler(filters.ALL & ~filters.COMMAND, handle_message)
    )

    logger.info("Bot started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
