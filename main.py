import logging
import threading

from telegram.ext import (
    Updater,
    CommandHandler,
    MessageHandler,
    Filters,
    CallbackQueryHandler,
    ConversationHandler,
)

from config import TELEGRAM_BOT_TOKEN
from src.shop_bot.bot import handlers
from src.shop_bot.database import create_tables
from src.shop_bot.webhook_server.app import create_webhook_app
from src.shop_bot.scheduler import start_scheduler

# Configure logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def main() -> None:
    """Start the bot and the webhook server."""
    # Ensure database and tables are created
    create_tables()

    # --- Start Telegram Bot ---
    updater = Updater(TELEGRAM_BOT_TOKEN, use_context=True)
    # Start the backup scheduler
    start_scheduler(updater.bot)
    dispatcher = updater.dispatcher

    # Add handlers
    dispatcher.add_handler(CommandHandler("start", handlers.start))
    dispatcher.add_handler(CommandHandler("admin", handlers.admin_command))

    # Conversation handler for adding plans
    plan_conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(handlers.callback_query_handler, pattern="^add_plan$")],
        states={
            handlers.PLAN_NAME: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_name)],
            handlers.PLAN_PRICE: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_price)],
            handlers.PLAN_MONTHS: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_months)],
            handlers.PLAN_HOST: [CallbackQueryHandler(handlers.received_plan_host, pattern="^select_host_")],
        },
        fallbacks=[CommandHandler("cancel", handlers.cancel_plan_creation)],
    )

    host_conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(handlers.callback_query_handler, pattern="^add_host$")],
        states={
            handlers.HOST_NAME: [MessageHandler(Filters.text & ~Filters.command, handlers.received_host_name)],
            handlers.HOST_API_URL: [MessageHandler(Filters.text & ~Filters.command, handlers.received_host_api_url)],
            handlers.HOST_API_TOKEN: [MessageHandler(Filters.text & ~Filters.command, handlers.received_host_api_token)],
            handlers.HOST_SQUAD_UUID: [MessageHandler(Filters.text & ~Filters.command, handlers.received_host_squad_uuid)],
        },
        fallbacks=[CommandHandler("cancel", handlers.cancel_host_creation)],
    )

    dispatcher.add_handler(plan_conv_handler)
    dispatcher.add_handler(host_conv_handler)

    support_conv_handler = ConversationHandler(
        entry_points=[MessageHandler(Filters.text("💬 Поддержка"), handlers.start_support_conversation)],
        states={
            handlers.SUPPORT_MESSAGE: [MessageHandler(Filters.text & ~Filters.command, handlers.received_support_message)],
        },
        fallbacks=[CommandHandler("cancel", handlers.cancel_support_conversation)],
    )

    dispatcher.add_handler(support_conv_handler)
    dispatcher.add_handler(MessageHandler(Filters.text & ~Filters.command, handlers.text_handler))
    dispatcher.add_handler(CallbackQueryHandler(handlers.callback_query_handler))


    # --- Start Webhook Server ---
    # We need the bot's context for the webhook to send messages back to the user
    bot_context = updater.dispatcher.bot
    flask_app = create_webhook_app(bot_context)

    # Run Flask app in a separate thread
    # Use a production-ready WSGI server like Gunicorn or Waitress in a real deployment
    webhook_server = threading.Thread(
        target=lambda: flask_app.run(host="0.0.0.0", port=8000), daemon=True
    )
    webhook_server.start()
    logger.info("Webhook server started on http://0.0.0.0:8000")

    # Start the Bot
    updater.start_polling()
    logger.info("Telegram bot has started polling.")

    # Run the bot until you press Ctrl-C
    updater.idle()


if __name__ == "__main__":
    main()
