from tests.conftest import make_init_data, make_login_widget_data


def _create_product(client, admin_headers, **kwargs):
    if "category_id" not in kwargs:
        cat = client.post(
            "/api/categories",
            json={"name": f"Default {kwargs.get('name', 'Widget')}"},
            headers=admin_headers,
        ).json()
        kwargs["category_id"] = cat["slug"]
    payload = {"name": "Widget", "price": 12.5, "stock": 3, "image_url": ""}
    payload.update(kwargs)
    resp = client.post("/api/products", json=payload, headers=admin_headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_admin_login_bad_password(client):
    resp = client.post("/api/auth/admin/login", json={"username": "admin", "password": "nope"})
    assert resp.status_code == 401


def test_product_crud_requires_admin(client):
    assert client.post("/api/products", json={"name": "x", "price": 1}).status_code == 401


def test_category_and_product_flow(client, admin_headers):
    cat = client.post("/api/categories", json={"name": "Gadgets"}, headers=admin_headers).json()
    product = _create_product(client, admin_headers, category_id=cat["id"])
    assert product["category"]["name"] == "Gadgets"

    listing = client.get("/api/products?q=wid").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == product["id"]


def test_telegram_auth_rejects_bad_hash(client):
    resp = client.get("/api/auth/me", headers={"X-Telegram-Init-Data": "user=%7B%7D&hash=bad"})
    assert resp.status_code == 401


def test_telegram_login_widget_rejects_bad_hash(client):
    payload = make_login_widget_data()
    payload["hash"] = "bad"
    resp = client.post("/api/auth/telegram/login", json=payload)
    assert resp.status_code == 401


def test_telegram_login_widget_session_places_telegram_order(client, admin_headers):
    login = client.post(
        "/api/auth/telegram/login",
        json=make_login_widget_data(user_id=77, first_name="Web TG", username="webtg"),
    )
    assert login.status_code == 200, login.text
    session_headers = {"X-Web-Session": login.json()["web_session"]}

    product = _create_product(client, admin_headers, stock=3)
    resp = client.post(
        "/api/orders",
        json={
            "customer_name": "Web Telegram",
            "phone": "12345",
            "address": "1 St",
            "items": [{"product_id": product["id"], "quantity": 1}],
        },
        headers=session_headers,
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    assert order["channel"] == "telegram"
    assert order["web_session"] is None

    listing = client.get("/api/orders", headers=session_headers)
    assert listing.status_code == 200
    assert [row["id"] for row in listing.json()] == [order["id"]]


def test_order_flow_decrements_stock(client, admin_headers, tg_headers):
    product = _create_product(client, admin_headers, stock=3)
    order = client.post(
        "/api/orders",
        json={
            "customer_name": "Test",
            "phone": "12345",
            "address": "1 St",
            "items": [{"product_id": product["id"], "quantity": 2}],
        },
        headers=tg_headers,
    )
    assert order.status_code == 201, order.text
    assert order.json()["total"] == 25.0
    assert client.get(f"/api/products/{product['id']}").json()["stock"] == 1


def test_order_rejects_insufficient_stock(client, admin_headers, tg_headers):
    product = _create_product(client, admin_headers, stock=1)
    resp = client.post(
        "/api/orders",
        json={
            "customer_name": "A",
            "phone": "12345",
            "address": "addr",
            "items": [{"product_id": product["id"], "quantity": 5}],
        },
        headers=tg_headers,
    )
    assert resp.status_code == 409


def test_order_history_isolated_per_user(client, admin_headers):
    product = _create_product(client, admin_headers, stock=10)
    user_a = {"X-Telegram-Init-Data": make_init_data(user_id=1, first_name="A")}
    user_b = {"X-Telegram-Init-Data": make_init_data(user_id=2, first_name="B")}
    body = {
        "customer_name": "A",
        "phone": "12345",
        "address": "addr",
        "items": [{"product_id": product["id"], "quantity": 1}],
    }
    client.post("/api/orders", json=body, headers=user_a)
    assert len(client.get("/api/orders", headers=user_a).json()) == 1
    assert len(client.get("/api/orders", headers=user_b).json()) == 0


def test_web_guest_order_and_session(client, admin_headers):
    """Browser (no initData) checkout: order is created as a web-channel guest
    order and returns a phone-bound session usable for order history."""
    product = _create_product(client, admin_headers, stock=5)
    resp = client.post(
        "/api/orders",
        json={
            "customer_name": "Web Guest",
            "phone": "+855 12 345 678",
            "address": "1 St",
            "items": [{"product_id": product["id"], "quantity": 1}],
        },
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    assert order["channel"] == "web"
    assert order["phone"] == "+85512345678"  # normalized
    assert order["web_session"]

    session_headers = {"X-Web-Session": order["web_session"]}
    listing = client.get("/api/orders", headers=session_headers)
    assert listing.status_code == 200
    assert [o["id"] for o in listing.json()] == [order["id"]]

    detail = client.get(f"/api/orders/{order['id']}", headers=session_headers)
    assert detail.status_code == 200

    # No credentials at all → order history is rejected.
    assert client.get("/api/orders").status_code == 401
    # A different phone's session can't see this order.
    other = client.post(
        "/api/orders",
        json={
            "customer_name": "Other",
            "phone": "999",
            "address": "2 St",
            "items": [{"product_id": product["id"], "quantity": 1}],
        },
    ).json()
    other_headers = {"X-Web-Session": other["web_session"]}
    assert client.get(f"/api/orders/{order['id']}", headers=other_headers).status_code == 404


def test_web_session_isolated_from_telegram_orders(client, admin_headers, tg_headers):
    """A web session for the same phone must NOT expose Telegram users' orders."""
    product = _create_product(client, admin_headers, stock=5)
    body = {
        "customer_name": "TG User",
        "phone": "12345",
        "address": "1 St",
        "items": [{"product_id": product["id"], "quantity": 1}],
    }
    tg_order = client.post("/api/orders", json=body, headers=tg_headers).json()
    assert tg_order["channel"] == "telegram"
    assert "web_session" not in tg_order or tg_order["web_session"] is None

    web_order = client.post("/api/orders", json=body).json()
    session_headers = {"X-Web-Session": web_order["web_session"]}
    ids = [o["id"] for o in client.get("/api/orders", headers=session_headers).json()]
    assert web_order["id"] in ids
    assert tg_order["id"] not in ids


def test_admin_status_update_and_dashboard(client, admin_headers, tg_headers):
    product = _create_product(client, admin_headers, stock=5)
    order = client.post(
        "/api/orders",
        json={
            "customer_name": "Test",
            "phone": "12345",
            "address": "1 St",
            "items": [{"product_id": product["id"], "quantity": 2}],
        },
        headers=tg_headers,
    ).json()

    updated = client.patch(
        f"/api/orders/admin/{order['id']}/status",
        json={"status": "shipped"},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "shipped"

    stats = client.get("/api/admin/dashboard", headers=admin_headers).json()
    assert stats["total_orders"] == 1
    assert stats["total_revenue"] == 25.0
    assert stats["orders_by_status"]["shipped"] == 1
