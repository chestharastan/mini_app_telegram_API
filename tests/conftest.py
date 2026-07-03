import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlencode

# Configure the app for tests BEFORE importing it. The real Supabase integration
# check intentionally reads backend/.env instead of these dummy values.
if os.getenv("RUN_SUPABASE_INTEGRATION") != "1":
    os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
    os.environ.setdefault("SUPABASE_SERVICE_KEY", "test-service-key")
os.environ.setdefault("BOT_TOKEN", "123:TESTTOKEN")
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("ADMIN_USERNAME", "admin")
os.environ.setdefault("ADMIN_PASSWORD", "secret")
os.environ.setdefault("ENABLE_BOT", "false")

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import set_store_override
from app.main import app
from app.models import OrderStatus


class InMemoryStore:
    def __init__(self):
        self.categories = {}
        self.products = {}
        self.orders = {}
        self.order_items = {}
        self.counters = {
            "categories": 1,
            "products": 1,
            "orders": 1,
            "order_items": 1,
        }

    def _now(self):
        return datetime.now(timezone.utc).isoformat()

    def _next_id(self, table):
        value = self.counters[table]
        self.counters[table] += 1
        return value

    def upsert_user(self, tg_user):
        return {
            "id": tg_user["id"],
            "first_name": tg_user.get("first_name", ""),
            "last_name": tg_user.get("last_name"),
            "username": tg_user.get("username"),
        }

    def list_categories(self):
        return sorted((row.copy() for row in self.categories.values()), key=lambda row: row["name"])

    def get_category(self, category_id):
        row = self.categories.get(category_id)
        return row.copy() if row else None

    def get_category_by_slug(self, slug):
        return next(
            (row.copy() for row in self.categories.values() if row["slug"] == slug),
            None,
        )

    def create_category(self, data):
        row = {"id": data.get("id") or data["slug"], **data}
        self.categories[row["id"]] = row
        return row.copy()

    def delete_category(self, category_id):
        self.categories.pop(category_id, None)
        for product in self.products.values():
            if product.get("category") == category_id:
                product["category"] = None

    def _category_for(self, category_slug):
        if category_slug is None:
            return None
        category = next(
            (row for row in self.categories.values() if row["slug"] == category_slug),
            None,
        )
        if not category:
            category = self.categories.get(category_slug)
        if not category:
            return None
        return {key: category[key] for key in ("id", "name", "slug")}

    def _product_row(self, product):
        row = product.copy()
        row["category_id"] = row.get("category")
        row["category"] = self._category_for(row.get("category"))
        row.setdefault("created_at", None)
        return row

    def list_products(self, *, q, category_id, include_inactive, page, page_size):
        rows = list(self.products.values())
        if category_id is not None:
            rows = [row for row in rows if row.get("category") == category_id]
        if q:
            needle = q.strip().lower()
            rows = [row for row in rows if needle in row["name"].lower()]
        rows = sorted(rows, key=lambda row: (row["name"], row["id"]))
        total = len(rows)
        start = (page - 1) * page_size
        return [self._product_row(row) for row in rows[start : start + page_size]], total

    def get_product(self, product_id, *, include_inactive=False):
        row = self.products.get(product_id)
        if not row:
            return None
        return self._product_row(row)

    def get_product_by_name(self, name):
        row = next((row for row in self.products.values() if row["name"] == name), None)
        return self._product_row(row) if row else None

    def create_product(self, data):
        category = data.get("category_id") or data.get("category")
        row = {
            "id": data.get("id") or f"product-{self._next_id('products')}",
            "brand": None,
            "description": "",
            "stock": 0,
            "image_url": "",
            **data,
            "category": category,
        }
        row.pop("category_id", None)
        self.products[row["id"]] = row
        return self._product_row(row)

    def update_product(self, product_id, data):
        row = self.products.get(product_id)
        if not row:
            return None
        data = data.copy()
        if "category_id" in data:
            data["category"] = data.pop("category_id")
        row.update(data)
        return self._product_row(row)

    def delete_product(self, product_id):
        self.products.pop(product_id, None)
        for item in self.order_items.values():
            if item.get("product_id") == product_id:
                item["product_id"] = None

    def create_order(self, *, wanted, user, customer_name, phone, address, note):
        order_items = []
        total = 0.0
        for product_id, qty in wanted.items():
            product = self.products.get(product_id)
            if not product:
                from fastapi import HTTPException, status

                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, f"Product {product_id} is unavailable"
                )
            if product["stock"] < qty:
                from fastapi import HTTPException, status

                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Not enough stock for '{product['name']}' "
                    f"(have {product['stock']}, need {qty})",
                )
            total += float(product["price"]) * qty
            order_items.append(
                {
                    "product_id": product_id,
                    "name": product["name"],
                    "price": float(product["price"]),
                    "quantity": qty,
                    "line_total": round(float(product["price"]) * qty, 2),
                }
            )

        for product_id, qty in wanted.items():
            self.products[product_id]["stock"] -= qty

        identity = str(user["id"]) if user else f"web:{phone}"
        order = {
            "id": self._next_id("orders"),
            "telegram_user_id": identity,
            "username": user.get("username") if user else None,
            "first_name": user.get("first_name") if user else customer_name,
            "status": OrderStatus.received.value,
            "total": round(total, 2),
            "created_at": self._now(),
        }
        self.orders[order["id"]] = order
        for item in order_items:
            item_row = {"id": self._next_id("order_items"), "order_id": order["id"], **item}
            self.order_items[item_row["id"]] = item_row
        return self.get_order(order["id"])

    def _order_row(self, order):
        row = order.copy()
        identity = str(row["telegram_user_id"])
        is_web = identity.startswith("web:")
        row["user_id"] = None if is_web else identity
        row["channel"] = "web" if is_web else "telegram"
        row["customer_name"] = row.get("first_name") or row.get("username") or "Customer"
        row["phone"] = identity.removeprefix("web:") if is_web else ""
        row["address"] = ""
        row["note"] = None
        row["items"] = [
            {
                "id": item["id"],
                "product_id": item["product_id"],
                "product_name": item["name"],
                "price": item["price"],
                "quantity": item["quantity"],
            }
            for item in sorted(self.order_items.values(), key=lambda item: item["id"])
            if item["order_id"] == order["id"]
        ]
        return row

    def list_orders(self, *, user_id=None, phone=None, order_status=None):
        rows = list(self.orders.values())
        if user_id is not None:
            rows = [row for row in rows if str(row["telegram_user_id"]) == str(user_id)]
        elif phone is not None:
            rows = [row for row in rows if row["telegram_user_id"] == f"web:{phone}"]
        if order_status is not None:
            rows = [row for row in rows if row["status"] == order_status.value]
        rows = sorted(rows, key=lambda row: (row["created_at"], row["id"]), reverse=True)
        return [self._order_row(row) for row in rows]

    def get_order(self, order_id):
        row = self.orders.get(order_id)
        return self._order_row(row) if row else None

    def update_order_status(self, order_id, order_status):
        row = self.orders.get(order_id)
        if not row:
            return None
        row["status"] = order_status.value
        return self._order_row(row)

    def dashboard_stats(self):
        orders_by_status = {status.value: 0 for status in OrderStatus}
        total_revenue = 0.0
        for order in self.orders.values():
            orders_by_status[order["status"]] += 1
            if order["status"] != OrderStatus.cancelled.value:
                total_revenue += float(order["total"])
        return {
            "total_orders": len(self.orders),
            "total_revenue": total_revenue,
            "pending_orders": orders_by_status[OrderStatus.received.value],
            "total_products": len(self.products),
            "orders_by_status": orders_by_status,
        }


@pytest.fixture()
def client():
    store = InMemoryStore()
    set_store_override(store)
    with TestClient(app) as c:
        yield c
    set_store_override(None)


@pytest.fixture()
def admin_headers(client):
    resp = client.post(
        "/api/auth/admin/login", json={"username": "admin", "password": "secret"}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def make_init_data(user_id: int = 42, first_name: str = "Test") -> str:
    fields = {
        "auth_date": "9999999999",
        "user": json.dumps({"id": user_id, "first_name": first_name}),
    }
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def _telegram_auth_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def make_login_widget_data(
    user_id: int = 42,
    first_name: str = "Test",
    username: str | None = "tester",
    **overrides,
) -> dict:
    fields = {
        "id": user_id,
        "first_name": first_name,
        "username": username,
        "auth_date": 9999999999,
    }
    fields.update({key: value for key, value in overrides.items() if value is not None})
    fields = {key: value for key, value in fields.items() if value is not None}
    dcs = "\n".join(f"{key}={_telegram_auth_value(fields[key])}" for key in sorted(fields))
    secret = hashlib.sha256(settings.bot_token.encode()).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return fields


@pytest.fixture()
def tg_headers():
    return {"X-Telegram-Init-Data": make_init_data()}
