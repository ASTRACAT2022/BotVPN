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
from src.shop_bot.database import create_tables, get_db, Plan
from src.shop_bot.webhook_server.app import create_webhook_app

# Configure logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def seed_database():
    """Populates the database with initial data (e.g., subscription plans)."""
    db = next(get_db())
    # Check if plans already exist
    if db.query(Plan).count() == 0:
        logger.info("Database is empty. Seeding with initial plans...")
        plans_to_add = [
            Plan(
                name="Standard",
                price=250.00,
                months=1,
                host_name="amsterdam_server",
            ),
            Plan(
                name="Premium",
                price=600.00,
                months=3,
                host_name="amsterdam_server",
            ),
            Plan(
                name="Gold",
                price=1000.00,
                months=6,
                host_name="frankfurt_server",
            ),
        ]
        db.add_all(plans_to_add)
        db.commit()
        logger.info("Successfully seeded the database with 3 plans.")
    else:
        logger.info("Database already contains data. Skipping seeding.")


def main() -> None:
    """Start the bot and the webhook server."""
    # Ensure database and tables are created
    create_tables()
    # Populate DB with initial data
    seed_database()

    # --- Start Telegram Bot ---
    updater = Updater(TELEGRAM_BOT_TOKEN, use_context=True)
    dispatcher = updater.dispatcher

    # Add handlers
    dispatcher.add_handler(CommandHandler("start", handlers.start))
    dispatcher.add_handler(CommandHandler("admin", handlers.admin_command))

    # Conversation handler for adding plans
    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(handlers.callback_query_handler, pattern="^add_plan$")],
        states={
            handlers.PLAN_NAME: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_name)],
            handlers.PLAN_PRICE: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_price)],
            handlers.PLAN_MONTHS: [MessageHandler(Filters.text & ~Filters.command, handlers.received_plan_months)],
            handlers.PLAN_HOST: [CallbackQueryHandler(handlers.received_plan_host, pattern="^select_host_")],
        },
        fallbacks=[CommandHandler("cancel", handlers.cancel_plan_creation)],
    )

    dispatcher.add_handler(conv_handler)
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
