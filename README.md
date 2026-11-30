# Telegram Mini App Shop: API

FastAPI + Supabase backend for a shop that runs inside Telegram as a Mini App. Customers browse products and place orders in Telegram. The shop owner manages products, categories and orders from an admin panel and gets new-order alerts from the bot.

Frontend: [mini_app_telegram_UI](https://github.com/chestharastan/mini_app_telegram_UI).

## Features

- **Telegram login:** validates Telegram WebApp `initData` (HMAC check) so customers are signed in automatically
- **Products and categories:** CRUD, with product images stored in a Supabase Storage bucket
- **Orders:** customers place and track orders; admins update the status
- **Bot notifications:** `/start` opens the shop; the bot messages the customer when an order is placed or its status changes, and alerts the admin about new orders
- **Admin panel auth:** username/password login with JWT tokens
- **Dashboard:** order and sales stats for the admin panel
- **Tests:** API and database tests with pytest

## Tech

Python · FastAPI · Supabase (Postgres + Storage) · python-telegram-bot · Pydantic · JWT (python-jose)

## API

| Area | Routes |
|---|---|
| Auth | `POST /auth/telegram/login`, `POST /auth/admin/login`, `GET /auth/me` |
| Products | `GET /products`, `GET /products/{id}`, `POST /products`, `PATCH /products/{id}`, `DELETE /products/{id}`, `POST /products/upload-image` |
| Categories | `GET /categories`, `POST /categories`, `DELETE /categories/{id}` |
| Orders | `POST /orders`, `GET /orders`, `GET /orders/{id}`, `GET /orders/admin/all`, `PATCH /orders/admin/{id}/status` |
| Admin | `GET /admin/dashboard` |

Interactive docs: `http://localhost:8000/docs`.

## Setup

1. Create a Supabase project and run `supabase_schema.sql` in the SQL editor (creates `categories`, `products`, `orders`, `order_items`).
2. Create a Storage bucket for product images (default name `product-images`).
3. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
4. Copy `.env.example` to `.env` and fill it in.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Set `ENABLE_BOT=false` to run the API without a real bot token.

### Environment variables

| Variable | What it is |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET` | Supabase project, server key and image bucket |
| `BOT_TOKEN` | Telegram bot token |
| `ADMIN_CHAT_ID` | Telegram chat that receives new-order alerts |
| `WEBAPP_URL` | Deployed frontend URL (opened by the `/start` button) |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | First admin login |
| `JWT_SECRET`, `JWT_EXPIRE_MINUTES` | Admin token signing |
| `CORS_ORIGINS` | Allowed frontend origins, comma-separated |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Deploy

Runs on any host that keeps a Python process alive (the bot uses long polling), for example Render. Deploy the frontend to Vercel and set `WEBAPP_URL` and `CORS_ORIGINS` to its URL.
