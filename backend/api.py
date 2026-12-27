import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import commerce
from backend.agent import run_agent
from backend.database import get_db
from backend.models import Address, CartItem, Order, User
from backend.schemas import AddressInput, AddCartInput, ChatInput, LoginInput, PlaceOrderInput, PreviewInput, ProfileInput, RegisterInput, SearchInput
from backend.security import bearer, create_access_token, decode_allergens, get_current_user, hash_password, normalize_allergens, verify_password


router = APIRouter(prefix="/api")


def _profile(user: User) -> dict:
    return {
        "id": user.id, "email": user.email, "diet": user.diet, "allergens": decode_allergens(user.allergens),
        "city": user.city, "budget": user.default_budget,
    }


@router.post("/eval/token")
def eval_token(profile: ProfileInput, db: Session = Depends(get_db)):
    user = User(
        email=f"eval-{secrets.token_urlsafe(15)}@twiggy.test", password_hash=hash_password(secrets.token_urlsafe(24)),
        diet=profile.diet, allergens=json.dumps(normalize_allergens(profile.allergens)),
        city=profile.city.strip(), default_budget=profile.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user.id)}


@router.post("/auth/register", status_code=201)
def register(payload: RegisterInput, db: Session = Depends(get_db)):
    email = payload.email.strip().casefold()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="A valid email address is required")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(
        email=email, password_hash=hash_password(payload.password), diet=payload.diet,
        allergens=json.dumps(normalize_allergens(payload.allergens)),
        city=payload.city.strip(), default_budget=payload.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user.id), "profile": _profile(user)}


@router.post("/auth/login")
def login(payload: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().casefold()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"token": create_access_token(user.id), "profile": _profile(user)}


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    return _profile(user)


@router.put("/profile")
def update_profile(payload: ProfileInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.diet = payload.diet
    user.allergens = json.dumps(normalize_allergens(payload.allergens))
    user.city = payload.city.strip()
    user.default_budget = payload.budget
    db.commit()
    return _profile(user)


@router.get("/addresses")
def list_addresses(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Address).where(Address.user_id == user.id).order_by(Address.is_default.desc(), Address.id)).all()
    return [{"id": a.id, "label": a.label, "line": a.line, "city": a.city, "lat": a.lat, "lng": a.lng, "is_default": a.is_default} for a in rows]


@router.post("/addresses", status_code=201)
def add_address(payload: AddressInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if payload.is_default:
        for existing in db.scalars(select(Address).where(Address.user_id == user.id)).all():
            existing.is_default = False
    address = Address(user_id=user.id, **payload.model_dump())
    db.add(address)
    db.commit()
    db.refresh(address)
    return {"id": address.id, **payload.model_dump()}


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(address_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    address = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user.id))
    if address is None:
        raise HTTPException(status_code=404, detail="Address not found")
    db.delete(address)
    db.commit()
    return Response(status_code=204)


@router.put("/addresses/{address_id}/default")
def make_default_address(address_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    address = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user.id))
    if address is None:
        raise HTTPException(status_code=404, detail="Address not found")
    for existing in db.scalars(select(Address).where(Address.user_id == user.id)).all():
        existing.is_default = existing.id == address.id
    db.commit()
    return {"id": address.id, "is_default": True}


@router.post("/restaurants/search")
def restaurant_search(payload: SearchInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"restaurants": commerce.search_restaurants(db, user, payload.model_dump())}


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.get_menu(db, user, restaurant_id)


@router.get("/cart")
def cart(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.view_cart(db, user)


@router.post("/cart/items")
def add_cart_item(payload: AddCartInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.add_to_cart(db, user, payload.dish_id, payload.quantity, payload.replace_quantity)


@router.delete("/cart/items/{dish_id}")
def remove_cart_item(dish_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")
    db.delete(item)
    db.commit()
    return commerce.view_cart(db, user)


@router.delete("/cart")
def clear_cart(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return commerce.view_cart(db, user)


@router.post("/orders/preview")
def order_preview(payload: PreviewInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.preview_order(
        db, user, payload.address_id, payload.user_reconfirmed_over_2000, payload.reconfirmation_id,
    )


@router.post("/orders")
def create_order(payload: PlaceOrderInput, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.place_order(db, user, payload.confirmation_id)


@router.get("/orders")
def list_orders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())).all()
    return [commerce.track_order(db, user, order.id) for order in orders]


@router.get("/orders/{order_id}")
def get_order(order_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return commerce.cancel_order(db, user, order_id)


@router.post("/simulator/advance")
def simulate_orders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"advanced_orders": commerce.advance_orders(db, user.id)}


@router.post("/agent/chat")
async def agent_chat(
    payload: ChatInput,
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await run_agent(
        payload.message,
        [turn.model_dump() for turn in payload.history],
        [call.model_dump() for call in payload.tool_context],
        db,
        user,
        credentials.credentials,
    )
