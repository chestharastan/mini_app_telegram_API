import logging

logger = logging.getLogger("bootstrap")


def create_tables() -> None:
    """
    SUPABASE_URL + API key connects through Supabase's REST API, which cannot
    create tables. Run backend/supabase_schema.sql once in Supabase SQL editor.
    """
    logger.info("Using Supabase REST API; table creation is handled in Supabase.")


def ensure_admin_user() -> None:
    """Admin credentials are read from ADMIN_USERNAME and ADMIN_PASSWORD."""
    logger.info("Admin login is configured from environment variables.")
