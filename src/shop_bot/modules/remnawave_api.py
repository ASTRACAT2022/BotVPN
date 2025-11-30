import datetime
import logging
from typing import Dict, Optional

import requests
from sqlalchemy.orm import Session

from src.shop_bot.database import Host

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class RemnawaveAPIError(Exception):
    """Custom exception for Remnawave API errors."""

    pass


def _get_host_config(db: Session, host_name: str) -> Host:
    """Retrieve the host configuration from the database."""
    host = db.query(Host).filter(Host.name == host_name, Host.is_active == True).first()
    if not host:
        raise ValueError(f"Active host '{host_name}' not found in the database.")
    return host


def _make_request(
    method: str, url: str, api_token: str, json_data: Optional[Dict] = None
) -> Dict:
    """Helper function to make authenticated requests to the API."""
    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    try:
        response = requests.request(method, url, headers=headers, json=json_data, timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.HTTPError as e:
        logger.error(f"HTTP Error: {e.response.status_code} - {e.response.text}")
        raise RemnawaveAPIError(
            f"API request failed: {e.response.status_code} - {e.response.text}"
        ) from e
    except requests.exceptions.RequestException as e:
        logger.error(f"Request failed: {e}")
        raise RemnawaveAPIError(f"Could not connect to Remnawave API: {e}") from e


def ensure_user(
    db: Session, host_name: str, email: str, squad_uuid: str, expire_at: datetime.datetime
) -> Dict:
    """
    Create or update a user on the Remnawave panel.
    This function is idempotent.
    """
    host = _get_host_config(db, host_name)
    api_url = f"{host.api_url.rstrip('/')}/api/users"
    api_token = host.api_token

    payload = {
        "email": email,
        "squad": squad_uuid,
        "expireAt": expire_at.isoformat(),
        "note": f"Managed by ShopBot",
    }

    logger.info(f"Ensuring user {email} on host {host_name} with expiry {expire_at}")
    return _make_request("POST", api_url, api_token, json_data=payload)


def get_user_by_email(db: Session, host_name: str, email: str) -> Optional[Dict]:
    """Get user information by email."""
    host = _get_host_config(db, host_name)
    api_url = f"{host.api_url.rstrip('/')}/api/users"
    api_token = host.api_token

    try:
        users = _make_request("GET", api_url, api_token)
        for user in users.get("items", []):
            if user.get("email") == email:
                return user
        return None
    except RemnawaveAPIError:
        return None


def delete_user_on_host(db: Session, host_name: str, user_uuid: str) -> bool:
    """Delete a user from a specific host by their UUID."""
    host = _get_host_config(db, host_name)
    api_url = f"{host.api_url.rstrip('/')}/api/users/{user_uuid}"
    api_token = host.api_token

    logger.info(f"Deleting user {user_uuid} from host {host_name}")
    try:
        _make_request("DELETE", api_url, api_token)
        return True
    except RemnawaveAPIError:
        return False


def create_or_update_key_on_host(
    db: Session,
    host_name: str,
    email: str,
    days_to_add: Optional[int] = None,
    expire_at: Optional[datetime.datetime] = None,
) -> Dict:
    """
    Wrapper function to create a new key or extend an existing one.
    Calculates the new expiry date and calls ensure_user.
    """
    host = _get_host_config(db, host_name)
    squad_uuid = host.squad_uuid

    if not expire_at:
        # Check if user exists to extend their subscription
        existing_user = get_user_by_email(db, host_name, email)
        if existing_user and "expireAt" in existing_user:
            current_expiry = datetime.datetime.fromisoformat(existing_user["expireAt"])
            # If subscription is in the past, start from now
            start_date = max(datetime.datetime.utcnow(), current_expiry)
        else:
            start_date = datetime.datetime.utcnow()

        if not days_to_add:
            raise ValueError("Either days_to_add or expire_at must be provided.")

        new_expire_at = start_date + datetime.timedelta(days=days_to_add)
    else:
        new_expire_at = expire_at

    return ensure_user(db, host_name, email, squad_uuid, new_expire_at)
