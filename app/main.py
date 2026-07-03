import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.bootstrap import create_tables, ensure_admin_user
from app.config import settings
from app.database import SupabaseError
from app.routers import admin, auth, categories, orders, products

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    ensure_admin_user()

    application = None
    if settings.enable_bot and settings.bot_token and "YOUR" not in settings.bot_token:
        from app.bot.bot import build_application, run_polling

        application = build_application()
        await run_polling(application)
    else:
        logger.warning("Telegram bot disabled (enable_bot off or BOT_TOKEN not set).")

    yield

    if application is not None:
        from app.bot.bot import stop_polling

        await stop_polling(application)


app = FastAPI(title="Telegram Shop API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(categories.router, prefix="/api")
app.include_router(products.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(admin.router, prefix="/api")


@app.exception_handler(SupabaseError)
async def supabase_error_handler(_: Request, exc: SupabaseError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/", tags=["health"])
def root():
    return {"name": "Telegram Shop API", "docs": "/docs"}
