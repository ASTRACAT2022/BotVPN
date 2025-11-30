import os
import subprocess
import logging
from datetime import datetime
from urllib.parse import urlparse
from config import DATABASE_URL, ADMIN_TELEGRAM_IDS

logger = logging.getLogger(__name__)

BACKUP_DIR = "backups"

def create_backup(bot=None):
    """
    Creates a backup of the PostgreSQL database using pg_dump.
    """
    if not DATABASE_URL.startswith("postgresql"):
        logger.warning("Backup is only supported for PostgreSQL. Skipping.")
        return None

    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_file = os.path.join(BACKUP_DIR, f"backup_{timestamp}.sql.gz")

    parsed_url = urlparse(DATABASE_URL)
    user = parsed_url.username
    password = parsed_url.password
    host = parsed_url.hostname
    dbname = parsed_url.path.lstrip('/')

    os.environ['PGPASSWORD'] = password

    command = [
        "pg_dump",
        "-U", user,
        "-h", host,
        "-d", dbname,
        "-F", "c", # custom format
        "-b",      # include blobs
        "-v",      # verbose
        "--compress=9" # gzip compression level
    ]

    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout, stderr = process.communicate()

        if process.returncode != 0:
            logger.error(f"Backup failed. Error: {stderr.decode('utf-8')}")
            return None

        with open(backup_file, "wb") as f:
            f.write(stdout)

        logger.info(f"Successfully created backup: {backup_file}")

        if bot:
            for admin_id in ADMIN_TELEGRAM_IDS:
                try:
                    with open(backup_file, "rb") as f:
                        bot.send_document(
                            chat_id=admin_id,
                            document=f,
                            filename=os.path.basename(backup_file),
                            caption="✅ Еженедельный бэкап базы данных успешно создан.",
                        )
                except Exception as e:
                    logger.error(f"Failed to send backup to admin {admin_id}: {e}")
            os.remove(backup_file)

        return backup_file
    except Exception as e:
        logger.error(f"An error occurred during backup: {e}")
        return None
    finally:
        # Unset the password from environment variables
        if 'PGPASSWORD' in os.environ:
            del os.environ['PGPASSWORD']

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_backup()
