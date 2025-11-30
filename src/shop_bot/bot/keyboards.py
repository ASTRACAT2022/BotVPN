from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Main menu keyboard."""
    keyboard = [
        [KeyboardButton("🚀 Купить подписку"), KeyboardButton("🔑 Мои ключи")],
        [KeyboardButton("🤝 Реферальная программа"), KeyboardButton("💬 Поддержка")],
        [KeyboardButton("ℹ️ Информация")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def user_management_keyboard(users, current_page, total_pages) -> InlineKeyboardMarkup:
    """Keyboard for managing users with pagination."""
    keyboard = []
    for user in users:
        button_text = f"{user.username or user.telegram_id}"
        callback_data = f"view_user_{user.id}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])

    # Pagination controls
    pagination_row = []
    if current_page > 0:
        pagination_row.append(
            InlineKeyboardButton("⬅️ Назад", callback_data=f"users_page_{current_page - 1}")
        )
    if current_page < total_pages - 1:
        pagination_row.append(
            InlineKeyboardButton("Вперед ➡️", callback_data=f"users_page_{current_page + 1}")
        )
    if pagination_row:
        keyboard.append(pagination_row)

    return InlineKeyboardMarkup(keyboard)


def manage_hosts_keyboard(hosts) -> InlineKeyboardMarkup:
    """Keyboard for managing Remnawave hosts."""
    keyboard = []
    for host in hosts:
        button_text = f"{host.name} ('{'Active' if host.is_active else 'Inactive'}) - 🗑️"
        callback_data = f"delete_host_{host.id}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])
    keyboard.append([InlineKeyboardButton("➕ Добавить новый хост", callback_data="add_host")])
    return InlineKeyboardMarkup(keyboard)


def manage_plans_keyboard(plans) -> InlineKeyboardMarkup:
    """Keyboard for managing subscription plans."""
    keyboard = []
    for plan in plans:
        button_text = f"'{plan.name}' ({plan.price} руб) - 🗑️"
        callback_data = f"delete_plan_{plan.id}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])
    keyboard.append([InlineKeyboardButton("➕ Добавить новый план", callback_data="add_plan")])
    return InlineKeyboardMarkup(keyboard)


def buy_subscription_keyboard(plans) -> InlineKeyboardMarkup:
    """Keyboard for selecting a subscription plan."""
    keyboard = []
    for plan in plans:
        button_text = (
            f"{plan.name} - {plan.months} мес. - {plan.price} руб. ({plan.host_name})"
        )
        callback_data = f"buy_plan_{plan.id}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])
    return InlineKeyboardMarkup(keyboard)


def my_keys_keyboard(keys) -> InlineKeyboardMarkup:
    """Keyboard for managing user's keys."""
    keyboard = []
    if not keys:
        keyboard.append(
            [InlineKeyboardButton("У вас пока нет ключей. Купить?", callback_data="buy_new_key")]
        )
    else:
        for key in keys:
            expire_date = key.expire_at.strftime("%Y-%m-%d")
            # Handle trial keys that don't have a plan
            if key.plan:
                button_text = f"Ключ до {expire_date} ({key.plan.host_name})"
            else:
                button_text = f"Пробный ключ до {expire_date}"
            callback_data = f"manage_key_{key.id}"
            keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])
    return InlineKeyboardMarkup(keyboard)


def manage_key_keyboard(key) -> InlineKeyboardMarkup:
    """Keyboard for managing a specific key (extend or get QR)."""
    keyboard = [
        [
            InlineKeyboardButton("➕ Продлить подписку", callback_data=f"extend_key_{key.id}"),
            InlineKeyboardButton("📲 Получить QR-код", callback_data=f"get_qr_{key.id}"),
        ],
        [InlineKeyboardButton("🔙 Назад к ключам", callback_data="my_keys")],
    ]
    return InlineKeyboardMarkup(keyboard)


def payment_method_keyboard(plan_id, action, key_id=None) -> InlineKeyboardMarkup:
    """Keyboard for choosing a payment method."""
    keyboard = []

    # YooKassa callback
    yookassa_callback = f"pay_yookassa_{plan_id}_{action}"
    if key_id:
        yookassa_callback += f"_{key_id}"

    # CryptoBot callback
    cryptobot_callback = f"pay_cryptobot_{plan_id}_{action}"
    if key_id:
        cryptobot_callback += f"_{key_id}"

    keyboard.append([InlineKeyboardButton("💳 ЮKassa", callback_data=yookassa_callback)])
    keyboard.append([InlineKeyboardButton("🤖 CryptoBot", callback_data=cryptobot_callback)])
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="buy_subscription")])
    return InlineKeyboardMarkup(keyboard)


def admin_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Admin panel main menu keyboard."""
    keyboard = [
        [KeyboardButton("📊 Статистика"), KeyboardButton("👥 Управление пользователями")],
        [KeyboardButton("📝 Управление планами"), KeyboardButton("⚙️ Управление хостами")],
        [KeyboardButton("📢 Рассылка"), KeyboardButton("💾 Бэкап")],
        [KeyboardButton("🔙 Выйти из админки")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
