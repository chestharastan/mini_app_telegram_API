from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import OrderStatus


# ---------- Category ----------
class CategoryBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class CategoryCreate(CategoryBase):
    pass


class CategoryOut(CategoryBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str


# ---------- Product ----------
class ProductBase(BaseModel):
    brand: str | None = None
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    price: float = Field(ge=0)
    stock: int = Field(default=0, ge=0)
    image_url: str = ""
    category_id: str | None = None


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    brand: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    price: float | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)
    image_url: str | None = None
    category_id: str | None = None


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    category: CategoryOut | None = None
    created_at: datetime | None = None


class ProductList(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int


# ---------- Orders ----------
class CartItemIn(BaseModel):
    product_id: str
    quantity: int = Field(ge=1)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=3, max_length=40)
    address: str = Field(min_length=1)
    note: str | None = None
    items: list[CartItemIn] = Field(min_length=1)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: str | None
    product_name: str
    price: float
    quantity: int


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_name: str
    phone: str
    address: str
    note: str | None
    status: OrderStatus
    total: float
    channel: str = "telegram"
    created_at: datetime
    items: list[OrderItemOut]


class OrderCreatedOut(OrderOut):
    # Issued for web guests so the browser can list its orders later.
    web_session: str | None = None


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


# ---------- Auth ----------
class TelegramAuthIn(BaseModel):
    init_data: str


class TelegramLoginIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None
    auth_date: int
    hash: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    first_name: str
    last_name: str | None
    username: str | None


class AdminLoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TelegramSessionOut(BaseModel):
    web_session: str
    user: UserOut


# ---------- Admin dashboard ----------
class DashboardStats(BaseModel):
    total_orders: int
    total_revenue: float
    pending_orders: int
    total_products: int
    orders_by_status: dict[str, int]


class ImageUploadOut(BaseModel):
    image_url: str
