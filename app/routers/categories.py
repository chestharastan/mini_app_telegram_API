from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_admin
from app.database import Store, get_store
from app.schemas import CategoryCreate, CategoryOut
from app.utils import slugify

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(store: Store = Depends(get_store)):
    return store.list_categories()


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    slug = slugify(payload.name)
    if store.get_category_by_slug(slug):
        raise HTTPException(status.HTTP_409_CONFLICT, "Category already exists")
    return store.create_category({"id": slug, "name": payload.name, "slug": slug})


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: str,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    if not store.get_category(category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    store.delete_category(category_id)
