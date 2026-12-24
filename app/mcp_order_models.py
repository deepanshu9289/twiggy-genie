
from typing import Literal

from pydantic import BaseModel, Field


# ==========================================
# DELIVERY ADDRESS SUMMARY
# ==========================================


class MCPDeliveryAddress(BaseModel):

    label: str

    address_line1: str

    address_line2: str

    landmark: str

    city: str

    state: str

    postal_code: str


# ==========================================
# DELIVERY ESTIMATE
# ==========================================


class MCPDeliveryEstimate(BaseModel):

    restaurant_id: str

    restaurant: str

    distance_km: float

    estimated_road_km: float

    prep_minutes: int

    travel_minutes: int

    eta_minutes: int

    estimate_type: str

    live_traffic: bool


# ==========================================
# ORDER PREVIEW ITEM
# ==========================================


class MCPPreviewItem(BaseModel):

    dish_id: str

    dish_name: str

    restaurant_id: str

    restaurant: str

    quantity: int

    unit_price: int

    line_total: int

    diet: str

    allergens: list[str]

    spice_level: int

    prep_minutes: int


# ==========================================
# ORDER PREVIEW RESPONSE
# ==========================================


class MCPOrderPreview(BaseModel):

    confirmation_id: str

    confirmation_stage: str

    created_at: int

    expires_at: int

    status: Literal[
        "AWAITING_CONFIRMATION"
    ]

    order_placed: Literal[False]

    items: list[MCPPreviewItem]

    total_items: int

    total_quantity: int

    total_price: int

    currency: str

    pricing_scope: str

    delivery_address: MCPDeliveryAddress

    delivery_estimates: list[
        MCPDeliveryEstimate
    ]

    eta_minutes: int

    requires_additional_confirmation: bool

    platform: str

    order_mode: Literal["simulation"]

    allergen_notice: str


# ==========================================
# ORDER PLACEMENT RESPONSE
# ==========================================


class MCPOrderPlacement(BaseModel):

    order_id: str | None = None

    confirmation_id: str | None = None

    confirmation_stage: str | None = None

    expires_at: int | None = None

    status: Literal[
        "PLACED",
        "AWAITING_ADDITIONAL_CONFIRMATION"
    ]

    order_placed: bool

    total_price: int

    currency: str

    pricing_scope: str

    items: list[MCPPreviewItem]

    eta_minutes: int

    delivery_address: (
        MCPDeliveryAddress | None
    ) = None

    delivery_estimates: list[
        MCPDeliveryEstimate
    ] = Field(
        default_factory=list
    )

    platform: str

    order_mode: Literal["simulation"]

    requires_additional_confirmation: bool

    created_at: str | int | None = None

    updated_at: str | None = None

    message: str


# ==========================================
# HISTORICAL ORDER ITEM
# ==========================================


class MCPHistoricalOrderItem(BaseModel):

    dish_id: str

    restaurant_id: str

    dish_name: str

    restaurant_name: str

    quantity: int

    unit_price: int

    line_total: int


# ==========================================
# STATUS HISTORY EVENT
# ==========================================


class MCPOrderStatusEvent(BaseModel):

    status: str

    created_at: str


# ==========================================
# ORDER TRACKING RESPONSE
# ==========================================


class MCPTrackedOrder(BaseModel):

    order_id: str

    status: Literal[
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
        "CANCELLED"
    ]

    items: list[MCPHistoricalOrderItem]

    total_items: int

    total_quantity: int

    total_price: int

    currency: str

    pricing_scope: str

    delivery_address: MCPDeliveryAddress

    delivery_estimates: list[
        MCPDeliveryEstimate
    ]

    eta_minutes: int

    estimate_type: str

    live_traffic: bool

    platform: str

    order_mode: Literal["simulation"]

    simulation_schedule: dict[str, int]

    status_history: list[
        MCPOrderStatusEvent
    ]

    can_cancel: bool

    is_terminal: bool

    created_at: str

    updated_at: str


# ==========================================
# ORDER HISTORY RESPONSE
# ==========================================


class MCPOrderHistory(BaseModel):

    total_orders: int

    returned_orders: int

    limit: int

    offset: int

    orders: list[MCPTrackedOrder]
