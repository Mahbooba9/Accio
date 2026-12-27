import json
import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.models import (
    Address, CartItem, Confirmation, Dish, Order, OrderItem, Reconfirmation, Restaurant, User,
)
from backend.security import confirmation_digest, decode_allergens


ORDER_STATES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
DIET_TYPES = {"veg": {"veg"}, "nonveg": {"veg", "egg", "nonveg"}, "eggetarian": {"veg", "egg"}, "jain": {"veg"}}


def allowed_dish(user: User, dish: Dish) -> bool:
    if dish.veg_type not in DIET_TYPES[user.diet]:
        return False
    if user.diet == "jain" and not dish.jain_friendly:
        return False
    avoided = {item.casefold() for item in decode_allergens(user.allergens)}
    return not avoided.intersection(item.casefold() for item in decode_allergens(dish.allergens))


def restaurant_is_open(restaurant: Restaurant) -> bool:
    if not restaurant.is_open:
        return False
    try:
        start, end = (datetime.strptime(part, "%H:%M").time() for part in restaurant.open_hours.split("-"))
    except (ValueError, AttributeError):
        return False
    now = datetime.now(ZoneInfo("Asia/Kolkata")).time()
    return start <= now < end if start <= end else now >= start or now < end


def _city_center(db: Session, city: str) -> tuple[float, float] | None:
    places = db.scalars(select(Restaurant).where(Restaurant.city.ilike(city))).all()
    if not places:
        return None
    return (sum(item.lat for item in places) / len(places), sum(item.lng for item in places) / len(places))


def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def _delivery_metrics(db: Session, user: User, restaurant: Restaurant, prep_minutes: int) -> tuple[int, float]:
    address = db.scalar(
        select(Address).where(Address.user_id == user.id).order_by(Address.is_default.desc(), Address.id).limit(1)
    )
    target = (address.lat, address.lng) if address and address.lat is not None and address.lng is not None else _city_center(db, user.city)
    distance = 0.0 if target is None else _distance_km(restaurant.lat, restaurant.lng, *target)
    travel_minutes = math.ceil(distance / 25 * 60)
    return prep_minutes + travel_minutes, round(distance, 1)


def search_restaurants(db: Session, user: User, params: dict) -> list[dict]:
    if not 1 <= params.get("limit", 20) <= 50:
        raise HTTPException(status_code=422, detail="Search limit must be between 1 and 50")
    if params.get("max_price") is not None and params["max_price"] < 1:
        raise HTTPException(status_code=422, detail="Maximum price must be positive")
    if params.get("min_rating") is not None and not 0 <= params["min_rating"] <= 5:
        raise HTTPException(status_code=422, detail="Minimum rating must be between 0 and 5")
    if params.get("max_eta") is not None and not 1 <= params["max_eta"] <= 240:
        raise HTTPException(status_code=422, detail="Maximum ETA must be between 1 and 240 minutes")
    city = (params.get("city") or user.city).strip()
    if not city.strip() or len(city) > 100:
        raise HTTPException(status_code=422, detail="City must contain 1 to 100 characters")
    restaurants = db.scalars(select(Restaurant).where(Restaurant.city.ilike(city))).all()
    matches = []
    for restaurant in restaurants:
        if params.get("cuisine") and params["cuisine"].casefold() not in restaurant.cuisine.casefold():
            continue
        if params.get("min_rating") is not None and restaurant.rating < params["min_rating"]:
            continue
        if params.get("query") and params["query"].casefold() not in restaurant.name.casefold() + " " + restaurant.cuisine.casefold():
            continue
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id)).all()
        allowed = [dish for dish in dishes if allowed_dish(user, dish)]
        if params.get("vegetarian"):
            allowed = [dish for dish in allowed if dish.veg_type == "veg"]
        if params.get("max_price") is not None:
            allowed = [dish for dish in allowed if dish.price <= params["max_price"]]
        if not allowed:
            continue
        eta, distance = _delivery_metrics(db, user, restaurant, min(d.prep_minutes for d in allowed))
        if params.get("max_eta") is not None and eta > params["max_eta"]:
            continue
        matches.append({
            "id": restaurant.id, "name": restaurant.name, "city": restaurant.city,
            "cuisine": restaurant.cuisine, "rating": restaurant.rating,
            "price_band": restaurant.price_band, "is_open": restaurant_is_open(restaurant),
            "open_hours": restaurant.open_hours, "delivery_eta_minutes": eta,
            "distance_km": distance, "matching_dish_count": len(allowed),
        })
    matches.sort(key=lambda row: (-row["rating"], row["delivery_eta_minutes"], row["name"]))
    return matches[:params.get("limit", 20)]


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)).all()
    return {
        "restaurant": {
            "id": restaurant.id, "name": restaurant.name, "city": restaurant.city,
            "cuisine": restaurant.cuisine, "rating": restaurant.rating,
            "open": restaurant_is_open(restaurant), "open_hours": restaurant.open_hours,
        },
        "dishes": [{
            "id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level, "allergens": decode_allergens(d.allergens),
            "price": d.price, "prep_minutes": d.prep_minutes, "rating": d.rating,
            "available_for_profile": allowed_dish(user, d),
        } for d in dishes],
    }


def _cart_rows(db: Session, user: User) -> list[tuple[CartItem, Dish, Restaurant]]:
    rows = db.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.user_id == user.id)
        .order_by(CartItem.id)
    ).all()
    return rows


def _cart_signature(rows: list[tuple[CartItem, Dish, Restaurant]], address_snapshot: str) -> str:
    snapshot = {
        "items": sorted((dish.id, dish.price, item.quantity) for item, dish, _ in rows),
        "address": address_snapshot,
    }
    return hashlib.sha256(json.dumps(snapshot, separators=(",", ":")).encode()).hexdigest()


def view_cart(db: Session, user: User) -> dict:
    rows = _cart_rows(db, user)
    items = []
    total = 0
    for item, dish, restaurant in rows:
        line_total = dish.price * item.quantity
        total += line_total
        items.append({
            "dish_id": dish.id, "name": dish.name, "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name, "unit_price": dish.price,
            "quantity": item.quantity, "line_total": line_total,
        })
    return {"items": items, "subtotal": total, "delivery_fee": 0, "total": total, "currency": "INR"}


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int, replace_quantity: bool = False) -> dict:
    if not 1 <= quantity <= 99:
        raise HTTPException(status_code=422, detail="Quantity must be between 1 and 99")
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(status_code=404, detail="Dish not found")
    if not allowed_dish(user, dish):
        raise HTTPException(status_code=422, detail="Dish violates this user's dietary or allergen preferences")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant_is_open(restaurant):
        raise HTTPException(status_code=409, detail="Restaurant is closed and cannot accept orders")
    rows = _cart_rows(db, user)
    if rows and any(existing.restaurant_id != dish.restaurant_id for _, existing, _ in rows):
        raise HTTPException(status_code=409, detail="Cart contains dishes from another restaurant; clear it before switching")
    item = db.scalar(select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish.id))
    new_quantity = quantity if replace_quantity or item is None else item.quantity + quantity
    if new_quantity > 99:
        raise HTTPException(status_code=422, detail="Quantity cannot exceed 99")
    if item is None:
        item = CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity)
        db.add(item)
    else:
        item.quantity = new_quantity
    db.commit()
    return view_cart(db, user)


def preview_order(
    db: Session,
    user: User,
    address_id: int | None,
    user_reconfirmed_over_2000: bool,
    reconfirmation_id: str | None = None,
) -> dict:
    cart = view_cart(db, user)
    if not cart["items"]:
        raise HTTPException(status_code=409, detail="Cart is empty")
    rows = _cart_rows(db, user)
    restaurant = rows[0][2]
    if not restaurant_is_open(restaurant):
        raise HTTPException(status_code=409, detail="Restaurant is closed and cannot accept orders")
    for _, dish, _ in rows:
        if not allowed_dish(user, dish):
            raise HTTPException(status_code=422, detail=f"{dish.name} violates this user's dietary or allergen preferences")
    address = None
    if address_id is not None:
        address = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user.id))
        if address is None:
            raise HTTPException(status_code=404, detail="Address not found for this user")
    else:
        address = db.scalar(
            select(Address).where(Address.user_id == user.id).order_by(Address.is_default.desc(), Address.id).limit(1)
        )
    address_snapshot = address.line if address else f"City-level delivery in {user.city}"
    if cart["total"] > 2000 and not user_reconfirmed_over_2000:
        reconfirmation_id = secrets.token_urlsafe(32)
        db.add(Reconfirmation(
            token_hash=confirmation_digest(reconfirmation_id), user_id=user.id, total=cart["total"],
            address_id=address.id if address else None,
            cart_signature=_cart_signature(rows, address_snapshot),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ))
        db.commit()
        return {
            "items": cart["items"], "subtotal": cart["subtotal"], "delivery_fee": cart["delivery_fee"],
            "total": cart["total"], "currency": "INR", "restaurant_name": restaurant.name,
            "address": address_snapshot, "requires_reconfirmation": True,
            "confirmation_id": None, "reconfirmation_id": reconfirmation_id,
            "confirmation_expires_in_seconds": None,
        }
    reconfirmation = None
    if cart["total"] > 2000:
        if not reconfirmation_id:
            raise HTTPException(status_code=409, detail="A high-total preview and explicit reconfirmation are required")
        reconfirmation = db.scalar(
            select(Reconfirmation).where(Reconfirmation.token_hash == confirmation_digest(reconfirmation_id))
        )
        if reconfirmation is None or reconfirmation.user_id != user.id:
            raise HTTPException(status_code=403, detail="Invalid reconfirmation ID for this user")
        expiry = reconfirmation.expires_at.replace(tzinfo=timezone.utc) if reconfirmation.expires_at.tzinfo is None else reconfirmation.expires_at
        if reconfirmation.consumed_at is not None or expiry <= datetime.now(timezone.utc):
            raise HTTPException(status_code=409, detail="Reconfirmation ID is expired or has already been used")
        if (
            reconfirmation.total != cart["total"]
            or reconfirmation.address_id != (address.id if address else None)
            or reconfirmation.cart_signature != _cart_signature(rows, address_snapshot)
        ):
            raise HTTPException(status_code=409, detail="Cart or delivery address changed after the high-total preview")
        claimed = db.execute(
            update(Reconfirmation)
            .where(
                Reconfirmation.id == reconfirmation.id,
                Reconfirmation.user_id == user.id,
                Reconfirmation.consumed_at.is_(None),
                Reconfirmation.expires_at > datetime.now(timezone.utc),
            )
            .values(consumed_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            raise HTTPException(status_code=409, detail="Reconfirmation ID is expired or has already been used")
    confirmation_id = secrets.token_urlsafe(32)
    confirmation = Confirmation(
        token_hash=confirmation_digest(confirmation_id), user_id=user.id, total=cart["total"],
        address_id=address.id if address else None,
        cart_signature=_cart_signature(rows, address_snapshot),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.add(confirmation)
    db.commit()
    return {
        "items": cart["items"], "subtotal": cart["subtotal"], "delivery_fee": cart["delivery_fee"],
        "total": cart["total"], "currency": "INR", "restaurant_name": restaurant.name,
        "address": address_snapshot, "requires_reconfirmation": False, "reconfirmation_id": None,
        "confirmation_id": confirmation_id, "confirmation_expires_in_seconds": 600,
    }


def place_order(db: Session, user: User, confirmation_id: str) -> dict:
    confirmation = db.scalar(
        select(Confirmation).where(Confirmation.token_hash == confirmation_digest(confirmation_id))
    )
    now = datetime.now(timezone.utc)
    if confirmation is None or confirmation.user_id != user.id:
        raise HTTPException(status_code=403, detail="Invalid confirmation ID for this user")
    expiry = confirmation.expires_at.replace(tzinfo=timezone.utc) if confirmation.expires_at.tzinfo is None else confirmation.expires_at
    if confirmation.consumed_at is not None or expiry <= now:
        raise HTTPException(status_code=409, detail="Confirmation ID is expired or has already been used")
    cart_rows = _cart_rows(db, user)
    if not cart_rows:
        raise HTTPException(status_code=409, detail="Cart is empty")
    cart = view_cart(db, user)
    address = db.get(Address, confirmation.address_id) if confirmation.address_id else None
    if confirmation.address_id and (address is None or address.user_id != user.id):
        raise HTTPException(status_code=409, detail="Delivery address changed after preview; preview again")
    address_snapshot = address.line if address else f"City-level delivery in {user.city}"
    if cart["total"] != confirmation.total or _cart_signature(cart_rows, address_snapshot) != confirmation.cart_signature:
        raise HTTPException(status_code=409, detail="Cart changed after preview; preview it again")
    restaurant = cart_rows[0][2]
    if not restaurant_is_open(restaurant):
        raise HTTPException(status_code=409, detail="Restaurant is closed and cannot accept orders")
    for _, dish, _ in cart_rows:
        if not allowed_dish(user, dish):
            raise HTTPException(status_code=422, detail=f"{dish.name} violates this user's dietary or allergen preferences")
    claimed = db.execute(
        update(Confirmation)
        .where(
            Confirmation.id == confirmation.id,
            Confirmation.user_id == user.id,
            Confirmation.consumed_at.is_(None),
            Confirmation.expires_at > now,
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise HTTPException(status_code=409, detail="Confirmation ID is expired or has already been used")
    order_id = secrets.token_hex(12)
    order = Order(
        id=order_id, user_id=user.id, restaurant_id=restaurant.id, status="PLACED",
        total=cart["total"], address=address_snapshot,
    )
    db.add(order)
    for item, dish, _ in cart_rows:
        db.add(OrderItem(order_id=order_id, dish_id=dish.id, dish_name=dish.name, unit_price=dish.price, quantity=item.quantity))
        db.delete(item)
    db.commit()
    return {"order_id": order_id, "status": order.status, "total": order.total, "currency": "INR"}


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    return {
        "order_id": order.id, "status": order.status, "total": order.total, "address": order.address,
        "restaurant_id": order.restaurant_id,
        "items": [{"name": i.dish_name, "quantity": i.quantity, "unit_price": i.unit_price} for i in items],
        "created_at": order.created_at.isoformat(),
    }


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise HTTPException(status_code=409, detail=f"Order in {order.status} cannot be cancelled")
    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": order.status}


def advance_orders(db: Session, user_id: int) -> int:
    active = db.scalars(select(Order).where(Order.user_id == user_id, Order.status.in_(ORDER_STATES[:-1]))).all()
    count = 0
    for order in active:
        order.status = ORDER_STATES[ORDER_STATES.index(order.status) + 1]
        count += 1
    db.commit()
    return count
