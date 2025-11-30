import logging
from ipaddress import ip_address, ip_network

from flask import Flask, request

from src.shop_bot.bot.handlers import process_successful_payment

# Yookassa trusted IP addresses for webhook notifications
# https://yookassa.ru/docs/guides/using-api/webhooks
YOOKASSA_TRUSTED_IPS = [
    ip_network("185.71.76.0/27"),
    ip_network("185.71.77.0/27"),
    ip_network("77.75.153.0/25"),
    ip_network("77.75.154.128/25"),
    ip_network("2a02:5180:0:1509::/64"),
    ip_network("2a02:5180:0:2259::/64"),
    ip_network("2a02:5180:0:1533::/64"),
    ip_network("2a02:5180:0:2269::/64"),
]


def create_webhook_app(bot_context):
    """Creates and configures the Flask app for webhooks."""
    flask_app = Flask(__name__)
    # Suppress verbose Flask logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @flask_app.route("/yookassa-webhook", methods=["POST"])
    def yookassa_webhook_handler():
        """
        Handles incoming webhooks from YooKassa.
        """
        # It's crucial to verify that the request comes from a trusted IP.
        # This is a basic security measure to prevent fake notifications.
        remote_ip = ip_address(request.remote_addr)
        if not any(remote_ip in network for network in YOOKASSA_TRUSTED_IPS):
            logging.warning(f"Untrusted IP {remote_ip} tried to access webhook.")
            return "Forbidden", 403

        try:
            event_json = request.json
            if not event_json:
                logging.error("Received empty JSON in webhook.")
                return "Bad Request", 400

            event_type = event_json.get("event")
            payment_object = event_json.get("object")

            # We are only interested in successful payment events
            if event_type == "payment.succeeded":
                metadata = payment_object.get("metadata")
                if not metadata:
                    logging.error("No metadata found in successful payment webhook.")
                    return "Bad Request", 400

                logging.info(f"Received successful payment webhook for user: {metadata.get('username')}")

                # The core logic is in process_successful_payment
                process_successful_payment(bot_context, metadata)

                return "OK", 200 # Acknowledge receipt to YooKassa
            else:
                logging.info(f"Received non-succeeded payment event: {event_type}. Ignoring.")
                return "OK", 200

        except Exception as e:
            logging.error(f"Error processing YooKassa webhook: {e}")
            return "Internal Server Error", 500

    return flask_app
