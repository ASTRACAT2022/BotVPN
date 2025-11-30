import logging
from apscheduler.schedulers.background import BackgroundScheduler
from src.shop_bot.backup import create_backup

logger = logging.getLogger(__name__)

def start_scheduler(bot):
    """
    Initializes and starts the background scheduler for automated tasks.
    """
    scheduler = BackgroundScheduler()
    # Schedule the backup job to run every 7 days
    scheduler.add_job(
        create_backup,
        'interval',
        days=7,
        id='weekly_backup',
        replace_existing=True,
        args=[bot]
    )
    scheduler.start()
    logger.info("Scheduler started. Weekly backups are now enabled.")
