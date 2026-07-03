from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import (
    create_admin_token,
    create_telegram_web_session,
    get_current_user,
    upsert_user,
    user_from_login_widget_data,
    verify_admin_credentials,
)
from app.config import settings
from app.database import Row, Store, get_store
from app.schemas import AdminLoginIn, TelegramLoginIn, TelegramSessionOut, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=UserOut)
def me(user: Row = Depends(get_current_user)):
    """Validate Telegram initData and return / upsert the current user."""
    return user


@router.post("/telegram/login", response_model=TelegramSessionOut)
def telegram_login(payload: TelegramLoginIn, store: Store = Depends(get_store)):
    """Validate Telegram Login Widget data and issue a browser session."""
    tg_user = user_from_login_widget_data(payload.model_dump(exclude_none=True))
    user = upsert_user(store, tg_user)
    return TelegramSessionOut(web_session=create_telegram_web_session(user), user=user)


@router.post("/admin/login", response_model=TokenOut)
def admin_login(payload: AdminLoginIn):
    if not verify_admin_credentials(payload.username, payload.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return TokenOut(access_token=create_admin_token(settings.admin_username))
