import json
import logging
from ipaddress import ip_address, ip_network
import requests

import datetime
from flask import Flask, request, render_template, jsonify

from src.shop_bot.database import SessionLocal, CaptchaSession
from src.shop_bot.bot.handlers import _finalize_key_creation, process_successful_payment
from src.shop_bot.modules import remnawave_api
from config import CAPTCHA_SITE_KEY, CAPTCHA_SECRET_KEY, CAPTCHA_VERIFY_URL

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

            if event_type == "payment.succeeded":
                metadata = payment_object.get("metadata")
                if not metadata:
                    logging.error("No metadata found in successful payment webhook.")
                    return "Bad Request", 400

                logging.info(f"Received successful payment webhook for user: {metadata.get('username')}")
                process_successful_payment(bot_context, metadata)
                return "OK", 200
            else:
                logging.info(f"Received non-succeeded payment event: {event_type}. Ignoring.")
                return "OK", 200

        except Exception as e:
            logging.error(f"Error processing YooKassa webhook: {e}")
            return "Internal Server Error", 500

    @flask_app.route("/cryptobot-webhook", methods=["POST"])
    def cryptobot_webhook_handler():
        """
        Handles incoming webhooks from CryptoBot.
        """
        try:
            update_json = request.json
            if not update_json or update_json["update_type"] != "invoice_paid":
                return "OK", 200

            payload_str = update_json.get("payload")
            if not payload_str:
                logging.error("No payload found in CryptoBot webhook.")
                return "Bad Request", 400

            metadata = json.loads(payload_str)

            logging.info(f"Received successful CryptoBot payment for user: {metadata.get('username')}")
            process_successful_payment(bot_context, metadata)
            return "OK", 200

        except Exception as e:
            logging.error(f"Error processing CryptoBot webhook: {e}")
            return "Internal Server Error", 500

    @flask_app.route("/captcha/<session_id>")
    def captcha_page(session_id):
        """Displays the CAPTCHA widget page."""
        return render_template(
            "captcha.html", site_key=CAPTCHA_SITE_KEY, session_id=session_id
        )

    @flask_app.route("/verify-captcha", methods=["POST"])
    def verify_captcha():
        """Verifies the CAPTCHA token from the frontend."""
        data = request.json
        token = data.get("token")
        session_id = data.get("session_id")

        # Verify the token with the CAPTCHA API
        response = requests.post(
            CAPTCHA_VERIFY_URL,
            json={"token": token, "secretKey": CAPTCHA_SECRET_KEY},
        )
        result = response.json()

        if result.get("success"):
            db = SessionLocal()
            session = db.query(CaptchaSession).filter(CaptchaSession.id == session_id).first()
            if not session:
                return jsonify({"success": False, "error": "Session not found"}), 404

            try:
                original_request = json.loads(session.original_request)
                api_kwargs = {
                    "host_name": original_request["host_name"],
                    "email": original_request["email"],
                    "days_to_add": original_request.get("days_to_add"),
                    "expire_at": datetime.datetime.fromisoformat(original_request["expire_at"]) if original_request.get("expire_at") else None
                }

                response_data = remnawave_api.create_or_update_key_on_host(**api_kwargs)

                _finalize_key_creation(
                    context=bot_context,
                    db=db,
                    user_email=original_request["email"],
                    response_data=response_data,
                    original_request=original_request,
                    api_kwargs=api_kwargs
                )
                db.delete(session)
                db.commit()
                return jsonify({"success": True})

            except Exception as e:
                logging.error(f"Error during post-captcha finalization: {e}")
                return jsonify({"success": False, "error": "An internal error occurred"}), 500
            finally:
                db.close()
        else:
            return jsonify({"success": False}), 400

    return flask_app
