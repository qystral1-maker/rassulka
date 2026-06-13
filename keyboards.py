from telegram import InlineKeyboardButton, InlineKeyboardMarkup

PAGE_SIZE = 5

INTERVAL_OPTIONS = [
    (30, "30 минут"),
    (60, "1 час"),
    (120, "2 часа"),
    (180, "3 часа"),
    (360, "6 часов"),
    (720, "12 часов"),
    (1440, "24 часа"),
]


def format_interval(minutes: int) -> str:
    if not minutes or minutes <= 0:
        return "не задано"
    for value, label in INTERVAL_OPTIONS:
        if value == minutes:
            return label
    if minutes % 1440 == 0:
        days = minutes // 1440
        return f"{days} дн."
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} ч."
    return f"{minutes} мин."


def main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("📺 Мои каналы", callback_data="channels|0")],
        [InlineKeyboardButton("➕ Добавить канал", callback_data="add_channel")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
    ]
    return InlineKeyboardMarkup(keyboard)


def back_to_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ В главное меню", callback_data="main")]]
    )


def channels_keyboard(channels, page: int = 0) -> InlineKeyboardMarkup:
    start = page * PAGE_SIZE
    chunk = channels[start:start + PAGE_SIZE]

    rows = []
    for ch in chunk:
        status = "▶️" if ch["enabled"] else "⏸"
        title = ch["title"] or ch["username"] or str(ch["chat_id"])
        rows.append(
            [InlineKeyboardButton(f"{status} {title}", callback_data=f"channel|{ch['id']}")]
        )

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"channels|{page - 1}"))
    if start + PAGE_SIZE < len(channels):
        nav.append(InlineKeyboardButton("➡️", callback_data=f"channels|{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton("➕ Добавить канал", callback_data="add_channel")])
    rows.append([InlineKeyboardButton("⬅️ В главное меню", callback_data="main")])
    return InlineKeyboardMarkup(rows)


def channel_menu_keyboard(channel) -> InlineKeyboardMarkup:
    status_label = "⏸ Остановить рассылку" if channel["enabled"] else "▶️ Запустить рассылку"
    rows = [
        [InlineKeyboardButton(
            "📝 Сообщения", callback_data=f"messages|{channel['id']}|0"
        )],
        [InlineKeyboardButton(
            f"⏱ Расписание: {format_interval(channel['interval_minutes'])}",
            callback_data=f"schedule|{channel['id']}",
        )],
        [InlineKeyboardButton(status_label, callback_data=f"toggle|{channel['id']}")],
        [InlineKeyboardButton("🗑 Удалить канал", callback_data=f"confirm_delete|{channel['id']}")],
        [InlineKeyboardButton("⬅️ К списку каналов", callback_data="channels|0")],
    ]
    return InlineKeyboardMarkup(rows)


def messages_keyboard(channel_id: int, messages, page: int = 0) -> InlineKeyboardMarkup:
    start = page * PAGE_SIZE
    chunk = messages[start:start + PAGE_SIZE]

    rows = []
    for idx, msg in enumerate(chunk, start=start + 1):
        preview = (msg["text_content"] or "").strip().replace("\n", " ")
        if not preview:
            preview = f"[{msg['content_type']}]"
        if len(preview) > 30:
            preview = preview[:30] + "…"
        rows.append([
            InlineKeyboardButton(f"{idx}. {preview}", callback_data="noop"),
            InlineKeyboardButton("🗑", callback_data=f"del_message|{channel_id}|{msg['id']}"),
        ])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"messages|{channel_id}|{page - 1}"))
    if start + PAGE_SIZE < len(messages):
        nav.append(InlineKeyboardButton("➡️", callback_data=f"messages|{channel_id}|{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton("➕ Добавить сообщение", callback_data=f"add_message|{channel_id}")])
    rows.append([InlineKeyboardButton("⬅️ К каналу", callback_data=f"channel|{channel_id}")])
    return InlineKeyboardMarkup(rows)


def schedule_keyboard(channel_id: int) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for minutes, label in INTERVAL_OPTIONS:
        row.append(InlineKeyboardButton(label, callback_data=f"set_interval|{channel_id}|{minutes}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    rows.append([InlineKeyboardButton("✏️ Своё значение (в минутах)", callback_data=f"custom_interval|{channel_id}")])
    rows.append([InlineKeyboardButton("⬅️ К каналу", callback_data=f"channel|{channel_id}")])
    return InlineKeyboardMarkup(rows)


def confirm_delete_keyboard(channel_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("✅ Да, удалить", callback_data=f"delete_channel|{channel_id}")],
        [InlineKeyboardButton("❌ Отмена", callback_data=f"channel|{channel_id}")],
    ]
    return InlineKeyboardMarkup(rows)


def cancel_keyboard(back_data: str = "main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Отмена", callback_data=back_data)]]
    )
