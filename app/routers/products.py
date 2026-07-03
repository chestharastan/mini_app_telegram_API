from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status

from app.auth import require_admin
from app.database import Store, get_store
from app.schemas import (
    ImageUploadOut,
    ProductCreate,
    ProductList,
    ProductOut,
    ProductUpdate,
)
from app.storage import upload_product_image

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=ProductList)
def list_products(
    store: Store = Depends(get_store),
    q: str | None = Query(default=None, description="Search in product name"),
    category_id: str | None = None,
    include_inactive: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    items, total = store.list_products(
        q=q,
        category_id=category_id,
        include_inactive=include_inactive,
        page=page,
        page_size=page_size,
    )
    return ProductList(items=items, total=total, page=page, page_size=page_size)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, store: Store = Depends(get_store)):
    product = store.get_product(product_id)
    if not product:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


# ---------------- Admin ----------------
def _resolve_category_slug(store: Store, category_id: str | None) -> str:
    if not category_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Category is required")
    category = store.get_category_by_slug(category_id) or store.get_category(category_id)
    if not category:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Category does not exist")
    return category["slug"]


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    data = payload.model_dump()
    data["category_id"] = _resolve_category_slug(store, data.get("category_id"))
    return store.create_product(data)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    if not store.get_product(product_id, include_inactive=True):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    data = payload.model_dump(exclude_unset=True)
    if "category_id" in data:
        data["category_id"] = _resolve_category_slug(store, data["category_id"])
    updated = store.update_product(product_id, data)
    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return updated


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: str,
    store: Store = Depends(get_store),
    _: str = Depends(require_admin),
):
    if not store.get_product(product_id, include_inactive=True):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    store.delete_product(product_id)


@router.post("/upload-image", response_model=ImageUploadOut)
async def upload_image(
    file: UploadFile,
    _: str = Depends(require_admin),
):
    url = await upload_product_image(file)
    return ImageUploadOut(image_url=url)
