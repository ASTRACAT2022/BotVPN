from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Main menu keyboard."""
    keyboard = [
        [KeyboardButton("🚀 Купить подписку"), KeyboardButton("🔑 Мои ключи")],
        [KeyboardButton("ℹ️ Информация")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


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
    # Base callback data
    base_callback = f"pay_yookassa_{plan_id}_{action}"
    if key_id:
        base_callback += f"_{key_id}"

    keyboard.append([InlineKeyboardButton("💳 ЮKassa", callback_data=base_callback)])
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="buy_subscription")])
    return InlineKeyboardMarkup(keyboard)


def admin_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Admin panel main menu keyboard."""
    keyboard = [
        [KeyboardButton("📊 Статистика"), KeyboardButton("📝 Управление планами")],
        [KeyboardButton("📢 Рассылка"), KeyboardButton("🔙 Выйти из админки")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
