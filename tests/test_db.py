import os

import pytest

from app.config import settings
from app.database import SupabaseStore


@pytest.mark.skipif(
    os.getenv("RUN_SUPABASE_INTEGRATION") != "1",
    reason="set RUN_SUPABASE_INTEGRATION=1 to check the real Supabase project",
)
def test_supabase_connection():
    store = SupabaseStore(settings.supabase_url, settings.supabase_key)
    for table in ["categories", "products", "orders", "order_items"]:
        rows, _ = store._select(table, limit=1)
        assert isinstance(rows, list)
