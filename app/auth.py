import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Depends, Header, HTTPException, status
from jose import JWTError, jwt

from app.config import settings
from app.database import Row, Store, get_store

# Telegram initData stays valid for this long after it was issued.
INIT_DATA_MAX_AGE = timedelta(hours=24)
TELEGRAM_LOGIN_MAX_AGE = timedelta(hours=24)


# ---------------- Admin auth ----------------
def verify_admin_credentials(username: str, password: str) -> bool:
    return hmac.compare_digest(username, settings.admin_username) and hmac.compare_digest(
        password, settings.admin_password
    )


def create_admin_token(username: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": username, "role": "admin", "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def require_admin(authorization: str = Header(default="")) -> str:
    """FastAPI dependency: validates the admin Bearer token, returns the username."""
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    token = authorization.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    if payload.get("role") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not an admin")
    return payload["sub"]


# ---------------- Telegram initData validation ----------------
def _validate_auth_date(raw_auth_date: Any, max_age: timedelta, label: str) -> None:
    try:
        issued = datetime.fromtimestamp(int(raw_auth_date), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"{label} invalid auth_date")
    if datetime.now(timezone.utc) - issued > max_age:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"{label} expired")


def validate_init_data(init_data: str) -> dict:
    """
    Validate Telegram WebApp initData per
    https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
    Returns the parsed fields (with `user` decoded to a dict) on success.
    """
    if not init_data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Empty initData")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "initData missing hash")

    data_check_string = "\n".join(f"{k}={parsed[k]}" for k in sorted(parsed))
    secret_key = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "initData hash mismatch")

    auth_date = parsed.get("auth_date")
    if auth_date:
        _validate_auth_date(auth_date, INIT_DATA_MAX_AGE, "initData")

    if "user" in parsed:
        parsed["user"] = json.loads(parsed["user"])
    return parsed


def upsert_user(store: Store, tg_user: dict) -> Row:
    return store.upsert_user(tg_user)


def _telegram_auth_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def validate_login_widget_data(auth_data: dict[str, Any]) -> dict[str, Any]:
    """
    Validate signed Telegram Login Widget callback data.

    This is the browser login flow, distinct from Mini App initData. Telegram
    signs all returned fields with HMAC-SHA256 using SHA256(bot_token) as the
    secret key.
    """
    if not auth_data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Empty Telegram login data")

    parsed = {key: value for key, value in auth_data.items() if value is not None}
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Telegram login missing hash")
    if "auth_date" not in parsed:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Telegram login missing auth_date")

    data_check_string = "\n".join(
        f"{key}={_telegram_auth_value(parsed[key])}" for key in sorted(parsed)
    )
    secret_key = hashlib.sha256(settings.bot_token.encode()).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, str(received_hash)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Telegram login hash mismatch")

    _validate_auth_date(parsed["auth_date"], TELEGRAM_LOGIN_MAX_AGE, "Telegram login")
    return parsed


def user_from_login_widget_data(auth_data: dict[str, Any]) -> Row:
    data = validate_login_widget_data(auth_data)
    return {
        "id": int(data["id"]),
        "first_name": str(data.get("first_name") or ""),
        "last_name": data.get("last_name"),
        "username": data.get("username"),
    }


def get_current_user(
    x_telegram_init_data: str = Header(default=""),
    store: Store = Depends(get_store),
) -> Row:
    """
    FastAPI dependency for Mini App endpoints. The frontend sends the raw
    Telegram WebApp initData in the `X-Telegram-Init-Data` header on every request.
    """
    data = validate_init_data(x_telegram_init_data)
    tg_user = data.get("user")
    if not tg_user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "initData missing user")
    return upsert_user(store, tg_user)


def get_optional_user(
    x_telegram_init_data: str = Header(default=""),
    x_web_session: str = Header(default=""),
    store: Store = Depends(get_store),
) -> Row | None:
    """
    Like get_current_user, but returns None when no Telegram identity is present
    (plain-web guest). Invalid initData is still rejected; a verified Telegram
    web session is accepted so browser users can place Telegram-linked orders.
    """
    if not x_telegram_init_data:
        tg_user = read_telegram_web_session(x_web_session)
        return upsert_user(store, tg_user) if tg_user else None
    data = validate_init_data(x_telegram_init_data)
    tg_user = data.get("user")
    if not tg_user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "initData missing user")
    return upsert_user(store, tg_user)


# ---------------- Web guest sessions (phone-based) ----------------
# When a browser user places an order, we issue a JWT bound to their phone
# number. The frontend stores it and sends it back in `X-Web-Session` so
# "My orders" works outside Telegram without an account.
WEB_SESSION_ROLE = "web-shopper"
TELEGRAM_WEB_SESSION_ROLE = "telegram-shopper"


def normalize_phone(phone: str) -> str:
    """Canonical phone form: keep digits, preserve a leading '+'."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    plus = "+" if phone.strip().startswith("+") else ""
    return plus + digits


def create_web_session(phone: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.web_session_expire_days)
    payload = {"sub": normalize_phone(phone), "role": WEB_SESSION_ROLE, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def create_telegram_web_session(tg_user: Row) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.web_session_expire_days)
    payload = {
        "sub": str(tg_user["id"]),
        "role": TELEGRAM_WEB_SESSION_ROLE,
        "first_name": tg_user.get("first_name", ""),
        "last_name": tg_user.get("last_name"),
        "username": tg_user.get("username"),
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def read_web_session(token: str) -> str | None:
    """Returns the normalized phone the token was issued for, or None."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except JWTError:
        return None
    if payload.get("role") != WEB_SESSION_ROLE:
        return None
    return payload.get("sub")


def read_telegram_web_session(token: str) -> Row | None:
    """Returns a Telegram user from a verified web-session JWT, or None."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except JWTError:
        return None
    if payload.get("role") != TELEGRAM_WEB_SESSION_ROLE:
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    return {
        "id": user_id,
        "first_name": payload.get("first_name") or "",
        "last_name": payload.get("last_name"),
        "username": payload.get("username"),
    }


@dataclass
class Shopper:
    """Identity of whoever is browsing the shop: a Telegram user OR a web guest."""

    user: Row | None
    phone: str | None  # normalized; set for web guests

    @property
    def channel(self) -> str:
        return "telegram" if self.user else "web"


def get_shopper(
    x_telegram_init_data: str = Header(default=""),
    x_web_session: str = Header(default=""),
    store: Store = Depends(get_store),
) -> Shopper:
    """
    FastAPI dependency for endpoints that need SOME shopper identity
    (e.g. listing "my orders"). Telegram initData wins; otherwise a web
    session token is accepted.
    """
    if x_telegram_init_data:
        data = validate_init_data(x_telegram_init_data)
        tg_user = data.get("user")
        if not tg_user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "initData missing user")
        return Shopper(user=upsert_user(store, tg_user), phone=None)

    tg_user = read_telegram_web_session(x_web_session)
    if tg_user:
        return Shopper(user=upsert_user(store, tg_user), phone=None)

    phone = read_web_session(x_web_session)
    if phone:
        return Shopper(user=None, phone=phone)

    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
