"""Seed Supabase with sample categories and products.

Usage (from the backend/ dir, with .env configured):
    python -m app.seed
"""
import logging

from app.bootstrap import create_tables, ensure_admin_user
from app.database import get_store
from app.utils import slugify

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seed")

CATEGORIES = ["Electronics", "Apparel", "Home & Kitchen", "Accessories"]

PRODUCTS = [
    (
        "Wireless Earbuds",
        "Electronics",
        39.99,
        50,
        "Bluetooth 5.3 earbuds with charging case and 24h battery life.",
    ),
    (
        "Smart Watch",
        "Electronics",
        79.00,
        30,
        "Fitness tracking, heart-rate monitor, and notifications.",
    ),
    (
        "USB-C Fast Charger",
        "Electronics",
        19.50,
        100,
        "65W GaN charger, charges phones and laptops.",
    ),
    (
        "Cotton T-Shirt",
        "Apparel",
        14.99,
        200,
        "100% organic cotton, unisex fit, multiple colors.",
    ),
    (
        "Denim Jacket",
        "Apparel",
        49.99,
        40,
        "Classic blue denim jacket, durable and stylish.",
    ),
    (
        "Ceramic Coffee Mug",
        "Home & Kitchen",
        9.99,
        150,
        "350ml ceramic mug, microwave and dishwasher safe.",
    ),
    (
        "Non-stick Frying Pan",
        "Home & Kitchen",
        24.99,
        60,
        "28cm non-stick pan with heat-resistant handle.",
    ),
    (
        "Leather Wallet",
        "Accessories",
        29.99,
        80,
        "Genuine leather bifold wallet with RFID protection.",
    ),
    (
        "Canvas Backpack",
        "Accessories",
        34.50,
        45,
        "Water-resistant 20L backpack with laptop compartment.",
    ),
]


def run() -> None:
    create_tables()
    ensure_admin_user()
    store = get_store()

    cat_by_name: dict[str, str] = {}
    for name in CATEGORIES:
        slug = slugify(name)
        category = store.get_category_by_slug(slug)
        if category is None:
            category = store.create_category({"id": slug, "name": name, "slug": slug})
        cat_by_name[name] = category["slug"]

    for name, cat_name, price, stock, desc in PRODUCTS:
        if store.get_product_by_name(name):
            continue
        store.create_product(
            {
                "name": name,
                "description": desc,
                "price": price,
                "stock": stock,
                "category_id": cat_by_name[cat_name],
                "image_url": "",
            }
        )
    logger.info("Seed complete: %d categories, %d products.", len(CATEGORIES), len(PRODUCTS))


if __name__ == "__main__":
    run()
