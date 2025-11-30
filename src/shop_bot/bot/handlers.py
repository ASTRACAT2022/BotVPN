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
    REMWAVE_HOSTS,
    YOOKASSA_SHOP_ID,
    YOOKASSA_SECRET_KEY,
)
from src.shop_bot.database import User, Plan, Key, get_db
from src.shop_bot.bot import keyboards
from src.shop_bot.modules import remnawave_api

# Configure YooKassa
Configuration.account_id = YOOKASSA_SHOP_ID
Configuration.secret_key = YOOKASSA_SECRET_KEY

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Conversation states for adding a plan
PLAN_NAME, PLAN_PRICE, PLAN_MONTHS, PLAN_HOST = range(4)


def start(update: Update, context: CallbackContext) -> None:
    """Handler for the /start command."""
    db = next(get_db())
    telegram_id = update.message.from_user.id
    username = update.message.from_user.username

    user = db.query(User).filter(User.telegram_id == telegram_id).first()
    if not user:
        email = f"user{telegram_id}@bot.local"
        user = User(telegram_id=telegram_id, username=username, email=email)
        db.add(user)
        db.commit()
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
    host_name = list(REMWAVE_HOSTS.keys())[0]

    try:
        response_data = remnawave_api.create_or_update_key_on_host(
            host_name=host_name, email=user.email, days_to_add=FREE_TRIAL_DAYS
        )

        new_key = Key(
            user_id=user.id,
            plan_id=None,
            key_value=response_data["subscriptionUrl"],
            remnawave_user_uuid=response_data["uuid"],
            expire_at=datetime.utcnow() + timedelta(days=FREE_TRIAL_DAYS),
        )
        db.add(new_key)
        db.commit()

        update.message.reply_text(
            f"🎉 Вам выдан бесплатный пробный ключ на {FREE_TRIAL_DAYS} дня!\n"
            f"Ваш ключ: `{response_data['subscriptionUrl']}`",
            parse_mode="Markdown",
            reply_markup=keyboards.main_menu_keyboard(),
        )
        logger.info(f"Free trial key issued to {user.username}")

    except remnawave_api.RemnawaveAPIError as e:
        logger.error(f"Failed to create free trial for {user.username}: {e}")
        update.message.reply_text(
            "К сожалению, не удалось выдать пробный ключ. Попробуйте позже."
        )


def text_handler(update: Update, context: CallbackContext) -> None:
    """Handles text messages from the main menu."""
    text = update.message.text
    if text == "🚀 Купить подписку":
        buy_subscription_handler(update, context)
    elif text == "🔑 Мои ключи":
        my_keys_handler(update, context)
    elif text == "ℹ️ Информация":
        info_handler(update, context)
    # Admin panel text handler
    elif update.effective_user.id in ADMIN_TELEGRAM_IDS:
        admin_text_handler(update, context)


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
            f"📊 **Статистика бота**\n\n"
            f"👥 Всего пользователей: {total_users}\n"
            f"🔑 Активных ключей: {active_keys}\n"
            f"📋 Всего тарифных планов: {total_plans}"
        )
        update.message.reply_text(stats_message, parse_mode="Markdown")
    elif text == "📝 Управление планами":
        plans = db.query(Plan).all()
        update.message.reply_text(
            "Здесь вы можете управлять тарифными планами:",
            reply_markup=keyboards.manage_plans_keyboard(plans),
        )
    elif text == "📢 Рассылка":
        # Placeholder for broadcast
        update.message.reply_text("Раздел рассылки в разработке.")
    elif text == "🔙 Выйти из админки":
        update.message.reply_text(
            "Вы вышли из панели администратора.",
            reply_markup=keyboards.main_menu_keyboard(),
        )


def info_handler(update: Update, context: CallbackContext) -> None:
    """Shows info about the bot."""
    update.message.reply_text("Это бот для управления VPN-подписками.")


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
    elif data == "add_plan":
        if update.effective_user.id not in ADMIN_TELEGRAM_IDS:
            return ConversationHandler.END
        query.message.reply_text("Введите название нового тарифного плана:")
        return PLAN_NAME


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
        # Create a keyboard for host selection
        hosts = list(REMWAVE_HOSTS.keys())
        buttons = [[InlineKeyboardButton(host, callback_data=f"select_host_{host}")] for host in hosts]
        update.message.reply_text(
            "Срок действия принят. Теперь выберите сервер (хост):",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return PLAN_HOST
    except ValueError:
        update.message.reply_text("Неверный формат. Пожалуйста, введите целое число месяцев.")
        return PLAN_MONTHS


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
        if action == "new":
            response_data = remnawave_api.create_or_update_key_on_host(
                host_name=plan.host_name,
                email=user.email,
                days_to_add=plan.months * 30,
            )
            new_key = Key(
                user_id=user.id,
                plan_id=plan.id,
                key_value=response_data["subscriptionUrl"],
                remnawave_user_uuid=response_data["uuid"],
                expire_at=datetime.utcnow() + timedelta(days=plan.months * 30),
            )
            db.add(new_key)
            db.commit()
            message = (
                f"✅ Оплата прошла успешно!\n\n"
                f"Ваш новый ключ: `{new_key.key_value}`"
            )

        elif action == "extend" and key_id:
            key = db.query(Key).filter(Key.id == key_id).first()
            if not key:
                raise ValueError("Key to extend not found.")

            start_date = max(datetime.utcnow(), key.expire_at)
            new_expire_at = start_date + timedelta(days=plan.months * 30)

            remnawave_api.create_or_update_key_on_host(
                host_name=plan.host_name,
                email=user.email,
                expire_at=new_expire_at,
            )
            key.expire_at = new_expire_at
            db.commit()
            message = (
                f"✅ Подписка успешно продлена!\n\n"
                f"Новая дата окончания: {new_expire_at.strftime('%Y-%m-%d')}"
            )
        else:
            raise ValueError(f"Invalid action or missing key_id for extend: {action}")

        context.bot.send_message(telegram_id, message, parse_mode="Markdown")
        logger.info(f"Successfully processed payment for user {user.username}")

    except (remnawave_api.RemnawaveAPIError, ValueError) as e:
        logger.error(f"Payment processing failed for {user.username}: {e}")
        context.bot.send_message(
            telegram_id,
            "❌ Произошла ошибка при создании или продлении ключа. "
            "Пожалуйста, обратитесь в поддержку.",
        )
