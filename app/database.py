from typing import Any, Protocol
from uuid import uuid4

import httpx
from fastapi import HTTPException, status

from app.config import settings
from app.models import OrderStatus
from app.utils import slugify

Row = dict[str, Any]


class SupabaseError(RuntimeError):
    pass


class Store(Protocol):
    def upsert_user(self, tg_user: Row) -> Row: ...
    def list_categories(self) -> list[Row]: ...
    def get_category(self, category_id: str) -> Row | None: ...
    def get_category_by_slug(self, slug: str) -> Row | None: ...
    def create_category(self, data: Row) -> Row: ...
    def delete_category(self, category_id: str) -> None: ...
    def list_products(
        self,
        *,
        q: str | None,
        category_id: str | None,
        include_inactive: bool,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]: ...
    def get_product(self, product_id: str, *, include_inactive: bool = False) -> Row | None: ...
    def get_product_by_name(self, name: str) -> Row | None: ...
    def create_product(self, data: Row) -> Row: ...
    def update_product(self, product_id: str, data: Row) -> Row | None: ...
    def delete_product(self, product_id: str) -> None: ...
    def create_order(
        self,
        *,
        wanted: dict[str, int],
        user: Row | None,
        customer_name: str,
        phone: str,
        address: str,
        note: str | None,
    ) -> Row: ...
    def list_orders(
        self,
        *,
        user_id: str | int | None = None,
        phone: str | None = None,
        order_status: OrderStatus | None = None,
    ) -> list[Row]: ...
    def get_order(self, order_id: int) -> Row | None: ...
    def update_order_status(self, order_id: int, order_status: OrderStatus) -> Row | None: ...
    def dashboard_stats(self) -> Row: ...


class SupabaseStore:
    product_select = "*,category_info:categories(id,name,slug)"
    order_select = "*,items:order_items(id,product_id,name,price,quantity,line_total)"

    def __init__(self, supabase_url: str, api_key: str) -> None:
        if not supabase_url or not api_key:
            raise SupabaseError(
                "Supabase is not configured. Set SUPABASE_URL and "
                "SUPABASE_SERVICE_KEY or SUPABASE_API_KEY."
            )
        self.rest_url = f"{supabase_url.rstrip('/')}/rest/v1"
        self.api_key = api_key
        self.client = httpx.Client(timeout=30)

    def _headers(self, prefer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        prefer: str | None = None,
    ) -> tuple[Any, httpx.Response]:
        resp = self.client.request(
            method,
            f"{self.rest_url}/{table}",
            params=params,
            json=json,
            headers=self._headers(prefer),
        )
        if resp.status_code >= 400:
            try:
                body = resp.json()
            except ValueError:
                body = {}
            message = body.get("message") or resp.text
            if body.get("code") == "42P01":
                message = (
                    f"{message}. Create the Supabase tables first by running "
                    "backend/supabase_schema.sql in the Supabase SQL editor."
                )
            raise SupabaseError(f"Supabase {method} {table} failed: {message}")
        if resp.status_code == 204 or not resp.content:
            return None, resp
        return resp.json(), resp

    @staticmethod
    def _one(data: Any) -> Row | None:
        if isinstance(data, list) and data:
            return data[0]
        return None

    @staticmethod
    def _count(resp: httpx.Response, fallback: int = 0) -> int:
        content_range = resp.headers.get("content-range", "")
        if "/" not in content_range:
            return fallback
        total = content_range.rsplit("/", 1)[-1]
        return fallback if total == "*" else int(total)

    def _select(
        self,
        table: str,
        *,
        select: str = "*",
        filters: dict[str, str] | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
        count: bool = False,
    ) -> tuple[list[Row], int | None]:
        params: dict[str, Any] = {"select": select}
        if filters:
            params.update(filters)
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        data, resp = self._request(
            "GET",
            table,
            params=params,
            prefer="count=exact" if count else None,
        )
        rows = data or []
        total = self._count(resp, len(rows)) if count else None
        return rows, total

    def _count_rows(self, table: str, filters: dict[str, str] | None = None) -> int:
        _, total = self._select(table, select="id", filters=filters, limit=1, count=True)
        return int(total or 0)

    def upsert_user(self, tg_user: Row) -> Row:
        return {
            "id": tg_user["id"],
            "first_name": tg_user.get("first_name", ""),
            "last_name": tg_user.get("last_name"),
            "username": tg_user.get("username"),
        }

    def list_categories(self) -> list[Row]:
        rows, _ = self._select("categories", order="name.asc")
        return rows

    def get_category(self, category_id: str) -> Row | None:
        rows, _ = self._select("categories", filters={"id": f"eq.{category_id}"}, limit=1)
        return self._one(rows)

    def get_category_by_slug(self, slug: str) -> Row | None:
        rows, _ = self._select("categories", filters={"slug": f"eq.{slug}"}, limit=1)
        return self._one(rows)

    def create_category(self, data: Row) -> Row:
        payload = data.copy()
        payload.setdefault("id", payload["slug"])
        rows, _ = self._request(
            "POST",
            "categories",
            json=payload,
            prefer="return=representation",
        )
        return self._one(rows) or payload

    def delete_category(self, category_id: str) -> None:
        self._request("DELETE", "categories", params={"id": f"eq.{category_id}"})

    def _normalize_product(self, row: Row | None) -> Row | None:
        if row is None:
            return None
        row = row.copy()
        category_slug = row.get("category")
        category = row.pop("category_info", None)
        row["category_id"] = category_slug
        row["category"] = category if isinstance(category, dict) else None
        row.setdefault("brand", None)
        row.setdefault("description", "")
        row.setdefault("image_url", "")
        row.setdefault("stock", 0)
        row.setdefault("created_at", None)
        return row

    def list_products(
        self,
        *,
        q: str | None,
        category_id: str | None,
        include_inactive: bool,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        filters: dict[str, str] = {}
        if category_id:
            filters["category"] = f"eq.{category_id}"
        if q:
            filters["name"] = f"ilike.*{q.strip()}*"
        rows, total = self._select(
            "products",
            select=self.product_select,
            filters=filters,
            order="name.asc",
            limit=page_size,
            offset=(page - 1) * page_size,
            count=True,
        )
        return [self._normalize_product(row) or row for row in rows], int(total or 0)

    def get_product(self, product_id: str, *, include_inactive: bool = False) -> Row | None:
        rows, _ = self._select(
            "products",
            select=self.product_select,
            filters={"id": f"eq.{product_id}"},
            limit=1,
        )
        return self._normalize_product(self._one(rows))

    def get_product_by_name(self, name: str) -> Row | None:
        rows, _ = self._select(
            "products",
            select=self.product_select,
            filters={"name": f"eq.{name}"},
            limit=1,
        )
        return self._normalize_product(self._one(rows))

    def _product_payload(self, data: Row, *, create: bool) -> Row:
        payload = data.copy()
        category_slug = payload.pop("category_id", None)
        if category_slug is not None:
            payload["category"] = category_slug
        if create:
            payload.setdefault("id", f"{slugify(str(payload.get('name', 'product')))}-{uuid4().hex[:8]}")
            payload.setdefault("brand", None)
            payload.setdefault("description", "")
            payload.setdefault("image_url", "")
            payload.setdefault("stock", 0)
        if payload.get("image_url") is None:
            payload["image_url"] = ""
        if payload.get("description") is None:
            payload["description"] = ""
        return payload

    def create_product(self, data: Row) -> Row:
        payload = self._product_payload(data, create=True)
        if not payload.get("category"):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Category is required")
        rows, _ = self._request(
            "POST",
            "products",
            json=payload,
            prefer="return=representation",
        )
        created = self._one(rows) or payload
        return self.get_product(str(created["id"]), include_inactive=True) or created

    def update_product(self, product_id: str, data: Row) -> Row | None:
        payload = self._product_payload(data, create=False)
        if payload.get("category") is None and "category" in payload:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Category is required")
        rows, _ = self._request(
            "PATCH",
            "products",
            params={"id": f"eq.{product_id}"},
            json=payload,
            prefer="return=representation",
        )
        if not rows:
            return None
        return self.get_product(product_id, include_inactive=True) or self._one(rows)

    def delete_product(self, product_id: str) -> None:
        self._request("DELETE", "products", params={"id": f"eq.{product_id}"})

    def _products_by_id(self, product_ids: list[str]) -> dict[str, Row]:
        if not product_ids:
            return {}
        quoted = ",".join(f'"{pid}"' for pid in product_ids)
        rows, _ = self._select(
            "products",
            select="id,name,price,stock,image_url",
            filters={"id": f"in.({quoted})"},
        )
        return {str(row["id"]): row for row in rows}

    def _restore_stock(self, snapshots: list[tuple[str, int]]) -> None:
        for product_id, stock in snapshots:
            try:
                self._request(
                    "PATCH",
                    "products",
                    params={"id": f"eq.{product_id}"},
                    json={"stock": stock},
                )
            except SupabaseError:
                pass

    @staticmethod
    def _order_identity(user: Row | None, phone: str) -> str:
        if user:
            return str(user["id"])
        return f"web:{phone}"

    def _normalize_order(self, row: Row | None) -> Row | None:
        if row is None:
            return None
        row = row.copy()
        identity = str(row.get("telegram_user_id") or "")
        is_web = identity.startswith("web:")
        phone = identity.removeprefix("web:") if is_web else ""
        items = []
        for item in row.get("items") or []:
            normalized = item.copy()
            normalized["product_name"] = normalized.get("name", "")
            normalized.setdefault("image_url", None)
            items.append(normalized)
        row["items"] = items
        row["user_id"] = None if is_web else identity
        row["channel"] = "web" if is_web else "telegram"
        row["customer_name"] = row.get("first_name") or row.get("username") or ("Web customer" if is_web else "Telegram user")
        row["phone"] = phone
        row["address"] = ""
        row["note"] = None
        return row

    def create_order(
        self,
        *,
        wanted: dict[str, int],
        user: Row | None,
        customer_name: str,
        phone: str,
        address: str,
        note: str | None,
    ) -> Row:
        products = self._products_by_id(list(wanted))
        order_items: list[Row] = []
        total = 0.0
        for product_id, qty in wanted.items():
            product = products.get(product_id)
            if not product:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, f"Product {product_id} is unavailable"
                )
            stock = int(product.get("stock") or 0)
            if stock < qty:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Not enough stock for '{product['name']}' (have {stock}, need {qty})",
                )
            line_price = float(product["price"])
            line_total = round(line_price * qty, 2)
            total += line_total
            order_items.append(
                {
                    "product_id": product_id,
                    "name": product["name"],
                    "price": line_price,
                    "quantity": qty,
                    "line_total": line_total,
                }
            )

        stock_snapshots: list[tuple[str, int]] = []
        for product_id, qty in wanted.items():
            current_stock = int(products[product_id]["stock"])
            rows, _ = self._request(
                "PATCH",
                "products",
                params={"id": f"eq.{product_id}", "stock": f"eq.{current_stock}"},
                json={"stock": current_stock - qty},
                prefer="return=representation",
            )
            if not rows:
                self._restore_stock(stock_snapshots)
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Product stock changed while creating the order. Please try again.",
                )
            stock_snapshots.append((product_id, current_stock))

        order_payload = {
            "telegram_user_id": self._order_identity(user, phone),
            "username": user.get("username") if user else None,
            "first_name": user.get("first_name") if user else customer_name,
            "status": OrderStatus.received.value,
            "total": round(total, 2),
        }
        try:
            rows, _ = self._request(
                "POST",
                "orders",
                json=order_payload,
                prefer="return=representation",
            )
            order = self._one(rows)
            if not order:
                raise SupabaseError("Supabase did not return the created order.")

            items = [item | {"order_id": order["id"]} for item in order_items]
            self._request(
                "POST",
                "order_items",
                json=items,
                prefer="return=representation",
            )
        except Exception:
            self._restore_stock(stock_snapshots)
            if "order" in locals() and order:
                self._request("DELETE", "orders", params={"id": f"eq.{order['id']}"})
            raise

        created = self.get_order(int(order["id"]))
        if not created:
            raise SupabaseError("Created order could not be loaded.")
        if not user:
            created["phone"] = phone
        created["customer_name"] = customer_name
        created["address"] = address
        created["note"] = note
        return created

    def list_orders(
        self,
        *,
        user_id: str | int | None = None,
        phone: str | None = None,
        order_status: OrderStatus | None = None,
    ) -> list[Row]:
        filters: dict[str, str] = {}
        if user_id is not None:
            filters["telegram_user_id"] = f"eq.{user_id}"
        elif phone is not None:
            filters["telegram_user_id"] = f"eq.web:{phone}"
        if order_status is not None:
            filters["status"] = f"eq.{order_status.value}"
        rows, _ = self._select(
            "orders",
            select=self.order_select,
            filters=filters,
            order="created_at.desc",
        )
        return [self._normalize_order(row) or row for row in rows]

    def get_order(self, order_id: int) -> Row | None:
        rows, _ = self._select(
            "orders",
            select=self.order_select,
            filters={"id": f"eq.{order_id}"},
            limit=1,
        )
        return self._normalize_order(self._one(rows))

    def update_order_status(self, order_id: int, order_status: OrderStatus) -> Row | None:
        rows, _ = self._request(
            "PATCH",
            "orders",
            params={"id": f"eq.{order_id}"},
            json={"status": order_status.value},
            prefer="return=representation",
        )
        if not rows:
            return None
        return self.get_order(order_id)

    def dashboard_stats(self) -> Row:
        orders_by_status = {
            order_status.value: self._count_rows(
                "orders", {"status": f"eq.{order_status.value}"}
            )
            for order_status in OrderStatus
        }
        revenue_rows, _ = self._select(
            "orders",
            select="total",
            filters={"status": f"neq.{OrderStatus.cancelled.value}"},
            limit=10000,
        )
        return {
            "total_orders": self._count_rows("orders"),
            "total_revenue": sum(float(row["total"]) for row in revenue_rows),
            "pending_orders": orders_by_status.get(OrderStatus.received.value, 0),
            "total_products": self._count_rows("products"),
            "orders_by_status": orders_by_status,
        }


_store: Store | None = None
_store_override: Store | None = None


def get_store() -> Store:
    if _store_override is not None:
        return _store_override
    global _store
    if _store is None:
        _store = SupabaseStore(settings.supabase_url, settings.supabase_key)
    return _store


def set_store_override(store: Store | None) -> None:
    global _store_override
    _store_override = store
