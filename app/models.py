import enum


class OrderStatus(str, enum.Enum):
    received = "received"
    pending = "pending"
    processing = "processing"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"
