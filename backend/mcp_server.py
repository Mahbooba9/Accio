from contextvars import ContextVar
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from mcp.server.fastmcp import FastMCP

from backend import commerce
from backend.database import SessionLocal
from backend.models import User
from backend.security import decode_access_token


_bearer_token: ContextVar[str | None] = ContextVar("mcp_bearer_token", default=None)
mcp = FastMCP("Twiggy Genie", stateless_http=True, json_response=True)


class TypedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RestaurantResult(TypedResult):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    delivery_eta_minutes: int
    distance_km: float
    matching_dish_count: int


class RestaurantSearchResult(TypedResult):
    restaurants: list[RestaurantResult]


class MenuDish(TypedResult):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    available_for_profile: bool


class MenuRestaurant(TypedResult):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    open: bool
    open_hours: str


class MenuResult(TypedResult):
    restaurant: MenuRestaurant
    dishes: list[MenuDish]


class CartLine(TypedResult):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    unit_price: int
    quantity: int
    line_total: int


class CartResult(TypedResult):
    items: list[CartLine]
    subtotal: int
    delivery_fee: int
    total: int
    currency: str


class PreviewResult(CartResult):
    restaurant_name: str
    address: str | None
    requires_reconfirmation: bool
    confirmation_id: str | None
    reconfirmation_id: str | None
    confirmation_expires_in_seconds: int | None


class PlaceResult(TypedResult):
    order_id: str
    status: str
    total: int
    currency: str


class TrackedItem(TypedResult):
    name: str
    quantity: int
    unit_price: int


class TrackResult(TypedResult):
    order_id: str
    status: str
    total: int
    address: str
    restaurant_id: str
    items: list[TrackedItem]
    created_at: str


class CancelResult(TypedResult):
    order_id: str
    status: str


def set_request_token(token: str | None):
    return _bearer_token.set(token)


def reset_request_token(marker) -> None:
    _bearer_token.reset(marker)


def _authenticated_db() -> tuple[Session, User]:
    token = _bearer_token.get()
    if not token:
        raise ValueError("A valid bearer token is required")
    user_id = decode_access_token(token)
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
    except SQLAlchemyError:
        db.close()
        raise
    if user is None:
        db.close()
        raise ValueError("Token user no longer exists")
    return db, user


def _run(operation):
    db, user = _authenticated_db()
    try:
        try:
            result = operation(db, user)
        except HTTPException as exc:
            raise ValueError(str(exc.detail)) from exc
        return result
    finally:
        db.close()


@mcp.tool(structured_output=True)
def search_restaurants(
    city: Annotated[str | None, Field(max_length=100)] = None,
    cuisine: Annotated[str | None, Field(max_length=100)] = None,
    vegetarian: bool = False,
    max_price: Annotated[int | None, Field(ge=1, le=100000)] = None,
    min_rating: Annotated[float | None, Field(ge=0, le=5)] = None,
    max_eta: Annotated[int | None, Field(ge=1, le=240)] = None,
    query: Annotated[str | None, Field(max_length=120)] = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 20,
) -> RestaurantSearchResult:
    """Find restaurants and eligible dishes using profile, cuisine, price, rating, and ETA filters."""
    params = {
        "city": city, "cuisine": cuisine, "vegetarian": vegetarian, "max_price": max_price,
        "min_rating": min_rating, "max_eta": max_eta, "query": query, "limit": limit,
    }
    return RestaurantSearchResult.model_validate(_run(lambda db, user: {"restaurants": commerce.search_restaurants(db, user, params)}))


@mcp.tool(structured_output=True)
def get_menu(restaurant_id: str) -> MenuResult:
    """Get the full restaurant menu, including server-computed dietary eligibility."""
    return MenuResult.model_validate(_run(lambda db, user: commerce.get_menu(db, user, restaurant_id)))


@mcp.tool(structured_output=True)
def add_to_cart(
    dish_id: Annotated[str, Field(pattern=r"^D\d{4}$")],
    quantity: Annotated[int, Field(ge=1, le=99)] = 1,
    replace_quantity: bool = False,
) -> CartResult:
    """Add an eligible, available dish to this user's single-restaurant cart."""
    return CartResult.model_validate(
        _run(lambda db, user: commerce.add_to_cart(db, user, dish_id, quantity, replace_quantity))
    )


@mcp.tool(structured_output=True)
def view_cart() -> CartResult:
    """View the authenticated user's cart and server-calculated totals."""
    return CartResult.model_validate(_run(commerce.view_cart))


@mcp.tool(structured_output=True)
def preview_order(
    address_id: Annotated[int | None, Field(ge=1)] = None,
    user_reconfirmed_over_2000: bool = False,
    reconfirmation_id: Annotated[str | None, Field(min_length=20, max_length=200)] = None,
) -> PreviewResult:
    """Preview cart. Above INR 2000, use the returned reconfirmation ID only after fresh explicit user consent."""
    return PreviewResult.model_validate(
        _run(lambda db, user: commerce.preview_order(
            db, user, address_id, user_reconfirmed_over_2000, reconfirmation_id,
        ))
    )


@mcp.tool(structured_output=True)
def place_order(confirmation_id: Annotated[str, Field(min_length=20, max_length=200)]) -> PlaceResult:
    """Place an order using the unexpired, single-use confirmation ID from preview_order."""
    return PlaceResult.model_validate(_run(lambda db, user: commerce.place_order(db, user, confirmation_id)))


@mcp.tool(structured_output=True)
def track_order(order_id: str) -> TrackResult:
    """Track an order owned by the authenticated user."""
    return TrackResult.model_validate(_run(lambda db, user: commerce.track_order(db, user, order_id)))


@mcp.tool(structured_output=True)
def cancel_order(order_id: str) -> CancelResult:
    """Cancel this user's order while it is still in PLACED or ACCEPTED state."""
    return CancelResult.model_validate(_run(lambda db, user: commerce.cancel_order(db, user, order_id)))
