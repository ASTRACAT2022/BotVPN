import json
import uuid
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackContext
from ..database import SessionLocal, CaptchaSession
from . import remnawave_api
from datetime import datetime, timedelta
from config import APP_URL

logger = logging.getLogger(__name__)

def protected_create_or_update_key(update: Update, context: CallbackContext, db: SessionLocal, host_name: str, email: str, days_to_add: int = None, expire_at: datetime = None, is_trial: bool = False, metadata_after_success: dict = None):
    """
    Initiates a CAPTCHA verification before calling the remnawave_api.
    """
    session_id = str(uuid.uuid4())

    # Store the request details in the database
    original_request = {
        "host_name": host_name,
        "email": email,
        "days_to_add": days_to_add,
        "expire_at": expire_at.isoformat() if expire_at else None,
        "is_trial": is_trial,
        "metadata_after_success": metadata_after_success
    }

    captcha_session = CaptchaSession(
        id=session_id,
        user_id=update.effective_user.id,
        original_request=json.dumps(original_request),
        created_at=datetime.utcnow(),
        expires_at=datetime.utcnow() + timedelta(minutes=10) # CAPTCHA valid for 10 minutes
    )
    db.add(captcha_session)
    db.commit()

    # Send the CAPTCHA link to the user
    captcha_url = f"{APP_URL}/captcha/{session_id}"
    keyboard = [[InlineKeyboardButton("🔒 Пройти проверку", url=captcha_url)]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = "⏳ Для продолжения, пожалуйста, подтвердите, что вы не робот."

    if update.callback_query:
        update.callback_query.edit_message_text(message_text, reply_markup=reply_markup)
    else:
        update.message.reply_text(message_text, reply_markup=reply_markup)
