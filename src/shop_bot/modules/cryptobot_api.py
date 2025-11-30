import json
import logging
from typing import Dict, Optional

import requests

from config import CRYPTOBOT_TOKEN

logger = logging.getLogger(__name__)

API_URL = "https://pay.crypt.bot/api/"


class CryptoBotAPIError(Exception):
    """Custom exception for CryptoBot API errors."""
    pass


def _make_request(endpoint: str, params: Optional[Dict] = None) -> Dict:
    """Helper function to make authenticated requests to the CryptoBot API."""
    headers = {"Crypto-Pay-API-Token": CRYPTOBOT_TOKEN}
    try:
        response = requests.get(API_URL + endpoint, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get("ok"):
            return data["result"]
        else:
            raise CryptoBotAPIError(f"API Error: {data.get('error')}")
    except requests.exceptions.RequestException as e:
        logger.error(f"CryptoBot API request failed: {e}")
        raise CryptoBotAPIError(f"Could not connect to CryptoBot API: {e}") from e


def create_invoice(
    asset: str, amount: float, description: str, metadata: Dict
) -> Optional[Dict]:
    """
    Creates a new invoice in CryptoBot.
    """
    params = {
        "asset": asset,
        "amount": amount,
        "description": description,
        "payload": json.dumps(metadata),  # Custom data, will be returned in webhook
    }
    try:
        return _make_request("createInvoice", params)
    except CryptoBotAPIError as e:
        logger.error(f"Failed to create CryptoBot invoice: {e}")
        return None


def get_invoices(invoice_ids: str) -> Optional[Dict]:
    """
    Retrieves information about one or more invoices.
    """
    params = {"invoice_ids": invoice_ids}
    try:
        return _make_request("getInvoices", params)
    except CryptoBotAPIError:
        return None
