from fastapi import APIRouter, Depends

from app.auth import require_admin
from app.database import Store, get_store
from app.schemas import DashboardStats

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard", response_model=DashboardStats)
def dashboard(store: Store = Depends(get_store), _: str = Depends(require_admin)):
    return DashboardStats(**store.dashboard_stats())
