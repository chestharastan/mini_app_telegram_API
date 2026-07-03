from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.auth import (
    Shopper,
    create_web_session,
    get_optional_user,
    get_shopper,
    normalize_phone,
    require_admin,
)
from app.bot.notifications import notify_admin_new_order, notify_buyer_order_placed
from app.database import Row, Store, get_store
from app.models import OrderStatus
from app.schemas import OrderCreate, OrderCreatedOut, OrderOut, OrderStatusUpdate

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderCreatedOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    background: BackgroundTasks,
    store: Store = Depends(get_store),
    user: Row | None = Depends(get_optional_user),
):
    # Collapse duplicate product ids in the incoming cart.
    wanted: dict[str, int] = {}
    for item in payload.items:
        wanted[item.product_id] = wanted.get(item.product_id, 0) + item.quantity

    phone = normalize_phone(payload.phone)
    order = store.create_order(
        wanted=wanted,
        user=user,
        customer_name=payload.customer_name,
        phone=phone,
        address=payload.address,
        note=payload.note,
    )

    # Fire-and-forget Telegram notifications (don't block the response).
    if user:
        background.add_task(notify_buyer_order_placed, user["id"], order["id"], order["total"])
    background.add_task(
        notify_admin_new_order, order["id"], order["customer_name"], order["total"]
    )

    out = OrderCreatedOut.model_validate(order)
    if user is None:
        # Web guest: hand back a phone-bound session so this browser can
        # track its orders without an account.
        out.web_session = create_web_session(phone)
    return out


@router.get("", response_model=list[OrderOut])
def my_orders(
    store: Store = Depends(get_store),
    shopper: Shopper = Depends(get_shopper),
):
    if shopper.user:
        return store.list_orders(user_id=shopper.user["id"])
    return store.list_orders(phone=shopper.phone)


# ---------------- Admin ----------------
@router.get("/admin/all", response_model=list[OrderOut])
def admin_list_orders(
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
    order_status: OrderStatus | None = Query(default=None),
):
    return store.list_orders(order_status=order_status)


@router.get("/{order_id}", response_model=OrderOut)
def get_my_order(
    order_id: int,
    store: Store = Depends(get_store),
    shopper: Shopper = Depends(get_shopper),
):
    order = store.get_order(order_id)
    if not order:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if shopper.user:
        if str(order["telegram_user_id"]) != str(shopper.user["id"]):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    elif order["telegram_user_id"] != f"web:{shopper.phone}":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return order


@router.patch("/admin/{order_id}/status", response_model=OrderOut)
def admin_update_status(
    order_id: int,
    payload: OrderStatusUpdate,
    background: BackgroundTasks,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    order = store.get_order(order_id)
    if not order:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    updated = store.update_order_status(order_id, payload.status)
    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")

    from app.bot.notifications import notify_buyer_status_changed

    if order["channel"] == "telegram" and order["user_id"]:
        background.add_task(
            notify_buyer_status_changed, order["user_id"], order["id"], payload.status.value
        )
    return updated
