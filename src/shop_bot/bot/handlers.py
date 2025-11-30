import io
import logging
import uuid
from datetime import datetime, timedelta
from typing import Optional

import qrcode
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackContext
from yookassa import Configuration, Payment

from config import (
    ADMIN_TELEGRAM_IDS,
    FREE_TRIAL_ENABLED,
    FREE_TRIAL_DAYS,
    YOOKASSA_SHOP_ID,
    YOOKASSA_SECRET_KEY,
    REFERRAL_BONUS_AMOUNT,
    REFERRAL_PAYMENTS_THRESHOLD,
    CRYPTOBOT_TOKEN,
)
import os
from src.shop_bot.database import User, Plan, Key, Host, get_db
from src.shop_bot.bot import keyboards
from src.shop_bot.modules import remnawave_api, cryptobot_api
from src.shop_bot.backup import create_backup
from src.shop_bot.modules.captcha_handlers import protected_create_or_update_key

# Configure YooKassa
Configuration.account_id = YOOKASSA_SHOP_ID
Configuration.secret_key = YOOKASSA_SECRET_KEY

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Conversation states for adding a plan
PLAN_NAME, PLAN_PRICE, PLAN_MONTHS, PLAN_HOST = range(4)

# Conversation states for adding a host
HOST_NAME, HOST_API_URL, HOST_API_TOKEN, HOST_SQUAD_UUID = range(4, 8)

# Conversation states for support ticket
SUPPORT_MESSAGE = range(8, 9)


from functools import wraps
from config import FORCE_SUBSCRIBE_CHANNEL

def check_subscription(func):
    @wraps(func)
    def wrapped(update: Update, context: CallbackContext, *args, **kwargs):
        user_id = update.effective_user.id
        try:
            member = context.bot.get_chat_member(chat_id=FORCE_SUBSCRIBE_CHANNEL, user_id=user_id)
            if member.status in ['member', 'administrator', 'creator']:
                return func(update, context, *args, **kwargs)
            else:
                update.message.reply_text(
                    f"Для использования бота, пожалуйста, подпишитесь на наш канал: {FORCE_SUBSCRIBE_CHANNEL}"
                )
                return
        except Exception as e:
            logger.error(f"Error checking subscription: {e}")
            update.message.reply_text("Не удалось проверить подписку на канал. Попробуйте позже.")
            return
    return wrapped


@check_subscription
def start(update: Update, context: CallbackContext) -> None:
    """Handler for the /start command, also handles referral links."""
    db = next(get_db())
    telegram_id = update.message.from_user.id
    username = update.message.from_user.username

    user = db.query(User).filter(User.telegram_id == telegram_id).first()

    # Handle referral
    referrer_id = None
    if context.args:
        try:
            potential_referrer_id = int(context.args[0])
            if potential_referrer_id != telegram_id:
                referrer = db.query(User).filter(User.telegram_id == potential_referrer_id).first()
                if referrer:
                    referrer_id = referrer.id
        except (ValueError, IndexError):
            pass # Ignore invalid referral codes

    if not user:
        email = f"user{telegram_id}@bot.local"
        user = User(
            telegram_id=telegram_id,
            username=username,
            email=email,
            referrer_id=referrer_id,
        )
        db.add(user)
        db.commit()

        if referrer_id:
            logger.info(f"New user {username} created with referrer ID {referrer_id}")
            context.bot.send_message(
                chat_id=potential_referrer_id,
                text=f"🎉 Ваш друг @{username} присоединился по вашей ссылке!",
            )
        else:
            logger.info(f"New user created: {username} ({telegram_id})")

        update.message.reply_text(
            f"Добро пожаловать, {username}! Я помогу вам управлять VPN-подписками."
        )

        if FREE_TRIAL_ENABLED:
            handle_free_trial(update, context, user)
    else:
        update.message.reply_text(
            f"С возвращением, {username}!", reply_markup=keyboards.main_menu_keyboard()
        )


def handle_free_trial(update: Update, context: CallbackContext, user: User):
    """Gives a new user a free trial key if enabled."""
    db = next(get_db())
    trial_host = db.query(Host).filter(Host.is_active == True).first()
    if not trial_host:
        logger.warning("No active hosts found for free trial.")
        return

    try:
        protected_create_or_update_key(
            update,
            context,
            db=db,
            host_name=trial_host.name,
            email=user.email,
            days_to_add=FREE_TRIAL_DAYS,
            is_trial=True
        )
    except Exception as e:
        logger.error(f"Failed to initiate free trial for {user.username}: {e}")
        update.message.reply_text(
            "К сожалению, не удалось инициировать выдачу пробного ключа. Попробуйте позже."
        )


def text_handler(update: Update, context: CallbackContext) -> None:
    """Handles text messages from the main menu."""
    text = update.message.text
    if text == "🚀 Купить подписку":
        buy_subscription_handler(update, context)
    elif text == "🔑 Мои ключи":
        my_keys_handler(update, context)
    elif text == "🤝 Реферальная программа":
        referral_program_handler(update, context)
    elif text == "💬 Поддержка":
        return start_support_conversation(update, context)
    elif text == "ℹ️ Информация":
        info_handler(update, context)
    # Admin panel text handler
    elif update.effective_user.id in ADMIN_TELEGRAM_IDS:
        admin_text_handler(update, context)


@check_subscription
def admin_command(update: Update, context: CallbackContext) -> None:
    """Handler for the /admin command."""
    if update.effective_user.id in ADMIN_TELEGRAM_IDS:
        update.message.reply_text(
            "Добро пожаловать в панель администратора!",
            reply_markup=keyboards.admin_main_menu_keyboard(),
        )
    else:
        update.message.reply_text("У вас нет прав доступа к этой команде.")


def admin_text_handler(update: Update, context: CallbackContext) -> None:
    """Handles text commands for the admin panel."""
    text = update.message.text
    db = next(get_db())

    if text == "📊 Статистика":
        total_users = db.query(User).count()
        active_keys = db.query(Key).filter(Key.expire_at > datetime.utcnow()).count()
        total_plans = db.query(Plan).count()
        stats_message = (
            f"📊 **Статистика бота**\\n\\n"
            f"👥 Всего пользователей: {total_users}\\n"
            f"🔑 Активных ключей: {active_keys}\\n"
            f"📋 Всего тарифных планов: {total_plans}"
        )
        update.message.reply_text(stats_message, parse_mode="Markdown")
    elif text == "👥 Управление пользователями":
        show_user_list(update, context)
    elif text == "📝 Управление планами":
        plans = db.query(Plan).all()
        update.message.reply_text(
            "Здесь вы можете управлять тарифными планами:",
            reply_markup=keyboards.manage_plans_keyboard(plans),
        )
    elif text == "⚙️ Управление хостами":
        hosts = db.query(Host).all()
        update.message.reply_text(
            "Здесь вы можете управлять хостами Remnawave:",
            reply_markup=keyboards.manage_hosts_keyboard(hosts),
        )
    elif text == "📢 Рассылка":
        # Placeholder for broadcast
        update.message.reply_text("Раздел рассылки в разработке.")
    elif text == "💾 Бэкап":
        update.message.reply_text("Создание бэкапа...")
        backup_file = create_backup()
        if backup_file:
            with open(backup_file, "rb") as f:
                context.bot.send_document(
                    chat_id=update.effective_chat.id,
                    document=f,
                    filename=os.path.basename(backup_file),
                    caption="✅ Бэкап базы данных успешно создан.",
                )
            os.remove(backup_file) # Clean up the backup file
        else:
            update.message.reply_text("❌ Не удалось создать бэкап.")
    elif text == "🔙 Выйти из админки":
        update.message.reply_text(
            "Вы вышли из панели администратора.",
            reply_markup=keyboards.main_menu_keyboard(),
        )


@check_subscription
def info_handler(update: Update, context: CallbackContext) -> None:
    """Shows info about the bot."""
    update.message.reply_text("Это бот для управления VPN-подписками.")


@check_subscription
def buy_subscription_handler(update: Update, context: CallbackContext) -> None:
    """Displays available subscription plans."""
    db = next(get_db())
    plans = db.query(Plan).filter(Plan.is_active == True).all()
    target = update.callback_query.message if update.callback_query else update.message

    if not plans:
        target.reply_text("К сожалению, сейчас нет доступных тарифных планов.")
        return

    target.reply_text(
        "Выберите тарифный план:",
        reply_markup=keyboards.buy_subscription_keyboard(plans),
    )


@check_subscription
def my_keys_handler(update: Update, context: CallbackContext) -> None:
    """Displays user's active keys, editing the message if it's a callback."""
    db = next(get_db())
    telegram_id = update.effective_user.id
    user = db.query(User).filter(User.telegram_id == telegram_id).first()
    query = update.callback_query

    # Determine the target and method (edit or send new)
    if query:
        target_message = query.message
        reply_method = target_message.edit_text
    else:
        target_message = update.message
        reply_method = target_message.reply_text

    if not user or not user.keys:
        reply_method(
            "У вас пока нет активных ключей.",
            reply_markup=keyboards.my_keys_keyboard([]),
        )
        return

    reply_method("Ваши ключи:", reply_markup=keyboards.my_keys_keyboard(user.keys))

@check_subscription
def callback_query_handler(update: Update, context: CallbackContext) -> None:
    """Handles all callback queries from inline keyboards."""
    query = update.callback_query
    query.answer()
    data = query.data
    db = next(get_db())

    if data.startswith("buy_plan_"):
        plan_id = int(data.split("_")[2])
        query.message.edit_text(
            "Выберите способ оплаты:",
            reply_markup=keyboards.payment_method_keyboard(plan_id, action="new"),
        )
    elif data in ["buy_new_key", "buy_subscription"]:
        plans = db.query(Plan).filter(Plan.is_active == True).all()
        query.message.edit_text(
            "Выберите тарифный план:",
            reply_markup=keyboards.buy_subscription_keyboard(plans),
        )
    elif data.startswith("manage_key_"):
        key_id = int(data.split("_")[2])
        key = db.query(Key).filter(Key.id == key_id).first()
        query.message.edit_text(
            f"Управление ключом (до {key.expire_at.strftime('%Y-%m-%d')})",
            reply_markup=keyboards.manage_key_keyboard(key),
        )
    elif data == "my_keys":
        my_keys_handler(update, context)
    elif data.startswith("extend_key_"):
        key_id = int(data.split("_")[2])
        key = db.query(Key).filter(Key.id == key_id).first()
        query.message.edit_text(
            "Выберите способ оплаты для продления:",
            reply_markup=keyboards.payment_method_keyboard(
                key.plan_id, action="extend", key_id=key.id
            ),
        )
    elif data.startswith("get_qr_"):
        key_id = int(data.split("_")[2])
        key = db.query(Key).filter(Key.id == key_id).first()
        if key:
            # Generate QR code in memory
            qr_image = qrcode.make(key.key_value)
            bio = io.BytesIO()
            bio.name = "key_qr.png"
            qr_image.save(bio, "PNG")
            bio.seek(0)
            query.message.reply_photo(
                photo=bio, caption="Отсканируйте этот QR-код для импорта ключа."
            )
        else:
            query.message.reply_text("Не удалось найти ключ.")
    elif data.startswith("pay_yookassa_"):
        parts = data.split("_")
        plan_id = int(parts[2])
        action = parts[3]
        key_id = int(parts[4]) if len(parts) > 4 else None
        create_yookassa_payment_handler(update, context, plan_id, action, key_id)
    elif data.startswith("pay_cryptobot_"):
        parts = data.split("_")
        plan_id = int(parts[2])
        action = parts[3]
        key_id = int(parts[4]) if len(parts) > 4 else None
        create_cryptobot_payment_handler(update, context, plan_id, action, key_id)
    # Admin handlers
    elif data.startswith("delete_plan_"):
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return
        plan_id = int(data.split("_")[2])
        plan = db.query(Plan).filter(Plan.id == plan_id).first()
        if plan:
            db.delete(plan)
            db.commit()
            query.answer("Тарифный план удален.")
            # Refresh the list
            plans = db.query(Plan).all()
            query.message.edit_text(
                "План удален. Вот обновленный список:",
                reply_markup=keyboards.manage_plans_keyboard(plans),
            )
        else:
            query.answer("План не найден.")
    elif data.startswith("users_page_"):
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return
        page = int(data.split("_")[2])
        show_user_list(update, context, page=page)
    elif data.startswith("view_user_"):
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return
        user_id = int(data.split("_")[2])
        user = db.query(User).filter(User.id == user_id).first()
        if user:
            keys_info = "\\n".join(
                [f"- Ключ до {key.expire_at.strftime('%Y-%m-%d')}" for key in user.keys]
            )
            message = (
                f"**Пользователь:** {user.username or user.telegram_id}\\n"
                f"**Email:** {user.email}\\n"
                f"**Дата регистрации:** {user.created_at.strftime('%Y-%m-%d')}\\n\\n"
                f"**Ключи:**\\n{keys_info or 'Нет активных ключей.'}"
            )
            query.message.edit_text(message, parse_mode="Markdown")
        else:
            query.answer("Пользователь не найден.")
    elif data.startswith("delete_host_"):
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return
        host_id = int(data.split("_")[2])
        host = db.query(Host).filter(Host.id == host_id).first()
        if host:
            db.delete(host)
            db.commit()
            query.answer("Хост удален.")
            hosts = db.query(Host).all()
            query.message.edit_text(
                "Хост удален. Вот обновленный список:",
                reply_markup=keyboards.manage_hosts_keyboard(hosts),
            )
        else:
            query.answer("Хост не найден.")
    elif data == "add_host":
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return ConversationHandler.END
        query.message.reply_text("Введите название нового хоста (например, 'ams-1'):")
        return HOST_NAME
    elif data == "add_plan":
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return ConversationHandler.END
        query.message.reply_text("Введите название нового тарифного плана:")
        return PLAN_NAME

def _finalize_key_creation(context, db, user_email, response_data, original_request, api_kwargs):
    user = db.query(User).filter(User.email == user_email).first()
    metadata = original_request.get("metadata_after_success")

    if original_request.get("is_trial"):
        expire_date = datetime.utcnow() + timedelta(days=api_kwargs.get("days_to_add", 0))
        new_key = Key(
            user_id=user.id,
            plan_id=None,
            host_name=api_kwargs["host_name"],
            key_value=response_data["subscriptionUrl"],
            remnawave_user_uuid=response_data["uuid"],
            expire_at=expire_date,
        )
        db.add(new_key)
        db.commit()
        context.bot.send_message(
            chat_id=user.telegram_id,
            text=f"🎉 Вам выдан бесплатный пробный ключ до {expire_date.strftime('%Y-%m-%d')}!\\n"
                 f"Ваш ключ: `{response_data['subscriptionUrl']}`",
            parse_mode="Markdown",
        )
    elif metadata:
        plan = db.query(Plan).filter(Plan.id == metadata["plan_id"]).first()
        action = metadata["action"]
        key_id = metadata.get("key_id")

        if action == "new":
            expire_date = datetime.utcnow() + timedelta(days=plan.months * 30)
            key = Key(
                user_id=user.id,
                plan_id=plan.id,
                host_name=plan.host_name,
                key_value=response_data["subscriptionUrl"],
                remnawave_user_uuid=response_data["uuid"],
                expire_at=expire_date,
            )
            db.add(key)
        elif action == "extend":
            key = db.query(Key).filter(Key.id == key_id).first()
            if key:
                start_date = max(datetime.utcnow(), key.expire_at)
                key.expire_at = start_date + timedelta(days=plan.months * 30)

        db.commit()

        context.bot.send_message(
            chat_id=user.telegram_id,
            text=f"✅ Оплата прошла успешно! Ваш ключ {'продлен' if action == 'extend' else 'готов'}.",
            reply_markup=keyboards.after_payment_keyboard(key.id)
        )
        check_and_award_referral_bonus(context, user)

def received_plan_name(update: Update, context: CallbackContext) -> int:
    """Handles receiving the name of the new plan."""
    context.user_data["plan_name"] = update.message.text
    update.message.reply_text("Отлично. Теперь введите цену (например, 250.00):")
    return PLAN_PRICE


def received_plan_price(update: Update, context: CallbackContext) -> int:
    """Handles receiving the price of the new plan."""
    try:
        context.user_data["plan_price"] = float(update.message.text)
        update.message.reply_text("Цена принята. Сколько месяцев будет действовать подписка?")
        return PLAN_MONTHS
    except ValueError:
        update.message.reply_text("Неверный формат цены. Пожалуйста, введите число.")
        return PLAN_PRICE


def received_plan_months(update: Update, context: CallbackContext) -> int:
    """Handles receiving the duration in months."""
    try:
        context.user_data["plan_months"] = int(update.message.text)
        db = next(get_db())
        hosts = db.query(Host).filter(Host.is_active == True).all()
        if not hosts:
            update.message.reply_text("Нет доступных хостов. Сначала добавьте хост.")
            return ConversationHandler.END

        buttons = [
            [InlineKeyboardButton(host.name, callback_data=f"select_host_{host.name}")]
            for host in hosts
        ]
        update.message.reply_text(
            "Срок действия принят. Теперь выберите сервер (хост):",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return PLAN_HOST
    except ValueError:
        update.message.reply_text("Неверный формат. Пожалуйста, введите целое число месяцев.")
        return PLAN_MONTHS


def show_user_list(update: Update, context: CallbackContext, page: int = 0):
    """Displays a paginated list of users to an admin."""
    db = next(get_db())
    query = update.callback_query
    target = query.message if query else update.message

    users_per_page = 5
    offset = page * users_per_page

    total_users = db.query(User).count()
    total_pages = (total_users + users_per_page - 1) // users_per_page

    users = db.query(User).offset(offset).limit(users_per_page).all()

    reply_markup = keyboards.user_management_keyboard(users, page, total_pages)

    if query:
        target.edit_text("Выберите пользователя для просмотра:", reply_markup=reply_markup)
    else:
        target.reply_text("Выберите пользователя для просмотра:", reply_markup=reply_markup)


def received_plan_host(update: Update, context: CallbackContext) -> int:
    """Handles host selection and finalizes plan creation."""
    query = update.callback_query
    host_name = query.data.split("_")[2]

    db = next(get_db())
    new_plan = Plan(
        name=context.user_data["plan_name"],
        price=context.user_data["plan_price"],
        months=context.user_data["plan_months"],
        host_name=host_name,
    )
    db.add(new_plan)
    db.commit()

    query.message.edit_text(f"✅ Новый тарифный план '{new_plan.name}' успешно создан!")

    # Clean up user_data
    context.user_data.clear()
    return ConversationHandler.END


def cancel_plan_creation(update: Update, context: CallbackContext) -> int:
    """Cancels the plan creation conversation."""
    update.message.reply_text(
        "Создание нового плана отменено.", reply_markup=keyboards.admin_main_menu_keyboard()
    )
    context.user_data.clear()
    return ConversationHandler.END


# Host creation conversation handlers
def received_host_name(update: Update, context: CallbackContext) -> int:
    context.user_data["host_name"] = update.message.text
    update.message.reply_text("Введите API URL хоста:")
    return HOST_API_URL


def received_host_api_url(update: Update, context: CallbackContext) -> int:
    context.user_data["host_api_url"] = update.message.text
    update.message.reply_text("Введите API Token хоста:")
    return HOST_API_TOKEN


def received_host_api_token(update: Update, context: CallbackContext) -> int:
    context.user_data["host_api_token"] = update.message.text
    update.message.reply_text("Введите Squad UUID хоста:")
    return HOST_SQUAD_UUID


def received_host_squad_uuid(update: Update, context: CallbackContext) -> int:
    db = next(get_db())
    new_host = Host(
        name=context.user_data["host_name"],
        api_url=context.user_data["host_api_url"],
        api_token=context.user_data["host_api_token"],
        squad_uuid=context.user_data["host_squad_uuid"],
    )
    db.add(new_host)
    db.commit()

    update.message.reply_text(f"✅ Новый хост '{new_host.name}' успешно создан!")
    context.user_data.clear()
    return ConversationHandler.END


def cancel_host_creation(update: Update, context: CallbackContext) -> int:
    update.message.reply_text(
        "Создание нового хоста отменено.", reply_markup=keyboards.admin_main_menu_keyboard()
    )
    context.user_data.clear()
    return ConversationHandler.END


def referral_program_handler(update: Update, context: CallbackContext) -> None:
    """Handles the 'Referral Program' button."""
    db = next(get_db())
    user = db.query(User).filter(User.telegram_id == update.effective_user.id).first()

    referral_link = f"https://t.me/{context.bot.username}?start={user.telegram_id}"

    referrals = db.query(User).filter(User.referrer_id == user.id).count()

    message = (
        f"🤝 **Реферальная программа**\\n\\n"
        f"Приглашайте друзей и получайте бонусы! За каждого друга, который совершит покупку, "
        f"вы получите {context.bot_data.get('referral_bonus', 50.0)} руб. на ваш баланс.\\n\\n"
        f"🔗 Ваша реферальная ссылка:\\n`{referral_link}`\\n\\n"
        f"💰 Ваш реферальный баланс: {user.referral_balance} руб.\\n"
        f"👥 Приглашено пользователей: {referrals}"
    )
    update.message.reply_text(message, parse_mode="Markdown")


# Support conversation handlers
def start_support_conversation(update: Update, context: CallbackContext) -> int:
    update.message.reply_text(
        "Опишите вашу проблему или вопрос. Мы постараемся ответить как можно скорее.\\n"
        "Для отмены введите /cancel."
    )
    return SUPPORT_MESSAGE


def received_support_message(update: Update, context: CallbackContext) -> int:
    user_message = update.message.text
    user = update.effective_user

    # Forward the message to all admins
    for admin_id in ADMIN_TELEGRAM_IDS:
        context.bot.send_message(
            chat_id=admin_id,
            text=f"Новое сообщение в поддержку от @{user.username} (ID: {user.id}):\\n\\n{user_message}"
        )

    update.message.reply_text("Ваше сообщение отправлено в поддержку. Спасибо!")
    return ConversationHandler.END


def cancel_support_conversation(update: Update, context: CallbackContext) -> int:
    update.message.reply_text(
        "Обращение в поддержку отменено.", reply_markup=keyboards.main_menu_keyboard()
    )
    return ConversationHandler.END


def create_cryptobot_payment_handler(
    update: Update, context: CallbackContext, plan_id: int, action: str, key_id: Optional[int]
) -> None:
    """Creates a CryptoBot invoice and sends the link to the user."""
    query = update.callback_query
    db = next(get_db())
    plan = db.query(Plan).filter(Plan.id == plan_id).first()

    if not plan:
        query.message.edit_text("Ошибка: Тарифный план не найден.")
        return

    asset = "USDT"
    amount = plan.price / 90.0

    metadata = {
        "user_id": update.effective_user.id,
        "username": update.effective_user.username,
        "plan_id": plan_id,
        "action": action,
        "key_id": key_id,
        "payment_method": "CryptoBot",
    }

    invoice = cryptobot_api.create_invoice(
        asset=asset, amount=amount, description=f"Подписка: {plan.name}", metadata=metadata
    )

    if invoice:
        payment_button = InlineKeyboardButton("🔗 Перейти к оплате", url=invoice["bot_invoice_url"])
        query.message.edit_text(
            "Ваш счет в CryptoBot создан. Нажмите кнопку ниже для оплаты.",
            reply_markup=InlineKeyboardMarkup([[payment_button]]),
        )
    else:
        query.message.edit_text("Не удалось создать счет в CryptoBot. Попробуйте позже.")


def create_yookassa_payment_handler(
    update: Update, context: CallbackContext, plan_id: int, action: str, key_id: Optional[int]
) -> None:
    """Creates a YooKassa payment and sends the link to the user."""
    query = update.callback_query
    db = next(get_db())
    plan = db.query(Plan).filter(Plan.id == plan_id).first()

    if not plan:
        query.message.edit_text("Ошибка: Тарифный план не найден.")
        return

    metadata = {
        "user_id": update.effective_user.id,
        "username": update.effective_user.username,
        "plan_id": plan_id,
        "price": plan.price,
        "months": plan.months,
        "host_name": plan.host_name,
        "action": action,
        "key_id": key_id,
        "payment_method": "YooKassa",
    }

    payment_payload = {
        "amount": {"value": str(plan.price), "currency": "RUB"},
        "confirmation": {
            "type": "redirect",
            "return_url": f"https://t.me/{context.bot.username}",
        },
        "capture": True,
        "description": f"Оплата подписки: {plan.name}",
        "metadata": metadata,
    }

    try:
        payment = Payment.create(payment_payload, uuid.uuid4())
        confirmation_url = payment.confirmation.confirmation_url
        payment_button = InlineKeyboardButton(
            "🔗 Перейти к оплате", url=confirmation_url
        )
        query.message.edit_text(
            "Ваш заказ сформирован. Нажмите кнопку ниже, чтобы перейти к оплате.",
            reply_markup=InlineKeyboardMarkup([[payment_button]]),
        )
    except Exception as e:
        logger.error(f"YooKassa payment creation failed: {e}")
        query.message.edit_text(
            "Произошла ошибка при создании платежа. Пожалуйста, попробуйте позже."
        )


def process_successful_payment(context: CallbackContext, metadata: dict) -> None:
    """
    Handles the logic after a successful payment.
    This function is called by the webhook handler.
    """
    db = next(get_db())
    telegram_id = metadata["user_id"]
    plan_id = metadata["plan_id"]
    action = metadata["action"]
    key_id = metadata.get("key_id")

    user = db.query(User).filter(User.telegram_id == telegram_id).first()
    plan = db.query(Plan).filter(Plan.id == plan_id).first()

    if not user or not plan:
        logger.error(f"User or Plan not found in metadata: {metadata}")
        return

    try:
        class PseudoUpdate:
            def __init__(self, user_id):
                self.effective_user = lambda: None
                self.effective_user.id = user_id
                self.callback_query = None
                self.message = lambda: None
                self.message.reply_text = lambda text, reply_markup: context.bot.send_message(chat_id=user_id, text=text, reply_markup=reply_markup)

        update = PseudoUpdate(telegram_id)

        expire_at = None
        if action == "extend":
             key = db.query(Key).filter(Key.id == key_id).first()
             if key:
                start_date = max(datetime.utcnow(), key.expire_at)
                expire_at = start_date + timedelta(days=plan.months * 30)

        protected_create_or_update_key(
            update,
            context,
            db=db,
            host_name=plan.host_name,
            email=user.email,
            days_to_add=plan.months * 30 if action == "new" else None,
            expire_at=expire_at,
            is_trial=False,
            metadata_after_success=metadata
        )

    except Exception as e:
        logger.error(f"Failed to initiate payment processing for {user.username}: {e}")
        context.bot.send_message(
            telegram_id,
            "❌ Произошла ошибка при инициации обработки платежа. "
            "Пожалуйста, обратитесь в поддержку.",
        )


def check_and_award_referral_bonus(context: CallbackContext, referral_user: User):
    """Checks if a user's payment should trigger a bonus for their referrer."""
    db = next(get_db())

    if not referral_user.referrer_id:
        return

    # Check if this user has made enough payments
    payment_count = db.query(Key).filter(Key.user_id == referral_user.id, Key.plan_id != None).count()

    if payment_count == REFERRAL_PAYMENTS_THRESHOLD:
        referrer = db.query(User).filter(User.id == referral_user.referrer_id).first()
        if referrer:
            referrer.referral_balance += REFERRAL_BONUS_AMOUNT
            db.commit()

            logger.info(f"Awarded {REFERRAL_BONUS_AMOUNT} bonus to {referrer.username} for referral of {referral_user.username}")
            context.bot.send_message(
                chat_id=referrer.telegram_id,
                text=(
                    f"🎉 Вам начислен бонус в размере {REFERRAL_BONUS_AMOUNT} руб.!\\n"
                    f"Ваш друг @{referral_user.username} совершил свою первую покупку."
                ),
            )
