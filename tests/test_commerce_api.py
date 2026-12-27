from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.database import SessionLocal
from backend.config import settings
from backend.models import Dish, Restaurant


def _token(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500) -> str:
    response = client.post("/api/eval/token", json={
        "diet": diet, "allergens": allergens or [], "city": city, "budget": budget,
    })
    assert response.status_code == 200
    return response.json()["token"]


def _open_restaurant():
    with SessionLocal() as db:
        restaurant = db.get(Restaurant, "R001")
        restaurant.is_open = True
        restaurant.open_hours = "00:00-23:59"
        db.commit()


def test_eval_token_validation_and_dataset_seed(client: TestClient):
    token = _token(client, city="Vijayawada")
    profile = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert profile.status_code == 200
    assert profile.json()["city"] == "Vijayawada"
    assert client.get("/api/profile").status_code == 401
    assert client.post("/api/eval/token", json={"diet": "omnivore", "allergens": [], "city": "Pune", "budget": 500}).status_code == 422
    with SessionLocal() as db:
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
    menu = client.get("/api/restaurants/R001/menu", headers={"Authorization": f"Bearer {_token(client)}"})
    assert menu.status_code == 200
    assert len(menu.json()["dishes"]) == 25


def test_cart_diet_allergen_and_user_isolation(client: TestClient):
    _open_restaurant()
    vegetarian = _token(client, "veg")
    vegetarian_headers = {"Authorization": f"Bearer {vegetarian}"}
    with SessionLocal() as db:
        nonveg_dish = db.scalar(select(Dish).where(Dish.veg_type == "nonveg"))
        allergen_dish = db.scalar(select(Dish).where(Dish.allergens.like("%peanut%")))
        assert nonveg_dish is not None and allergen_dish is not None
        nonveg_id, allergen_id = nonveg_dish.id, allergen_dish.id
    rejected_diet = client.post("/api/cart/items", headers=vegetarian_headers, json={"dish_id": nonveg_id})
    assert rejected_diet.status_code == 422
    peanut_user = _token(client, "veg", ["PEANUT"])
    rejected_allergen = client.post(
        "/api/cart/items", headers={"Authorization": f"Bearer {peanut_user}"}, json={"dish_id": allergen_id},
    )
    assert rejected_allergen.status_code == 422
    added = client.post("/api/cart/items", headers=vegetarian_headers, json={"dish_id": "D0001"})
    assert added.status_code == 200
    assert added.json()["total"] > 0
    other_user = _token(client)
    assert client.get("/api/cart", headers={"Authorization": f"Bearer {other_user}"}).json()["items"] == []


def test_confirmation_is_required_single_use_and_budget_reconfirm(client: TestClient):
    _open_restaurant()
    token = _token(client, budget=5000)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 6}).status_code == 200
    too_large = client.post("/api/orders/preview", headers=headers, json={}).json()
    assert too_large["total"] > 2000
    assert too_large["requires_reconfirmation"] is True
    assert too_large["confirmation_id"] is None
    assert client.post("/api/orders", headers=headers, json={"confirmation_id": "f" * 40}).status_code == 403
    assert too_large["reconfirmation_id"]
    assert client.post(
        "/api/orders/preview", headers=headers,
        json={"user_reconfirmed_over_2000": True},
    ).status_code == 409
    other = _token(client, budget=5000)
    other_headers = {"Authorization": f"Bearer {other}"}
    client.post("/api/cart/items", headers=other_headers, json={"dish_id": "D0001", "quantity": 6})
    assert client.post(
        "/api/orders/preview", headers=other_headers,
        json={"user_reconfirmed_over_2000": True, "reconfirmation_id": too_large["reconfirmation_id"]},
    ).status_code == 403
    confirmed = client.post(
        "/api/orders/preview", headers=headers,
        json={"user_reconfirmed_over_2000": True, "reconfirmation_id": too_large["reconfirmation_id"]},
    ).json()
    assert confirmed["confirmation_id"]
    assert client.post(
        "/api/orders/preview", headers=headers,
        json={"user_reconfirmed_over_2000": True, "reconfirmation_id": too_large["reconfirmation_id"]},
    ).status_code == 409
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": confirmed["confirmation_id"]})
    assert placed.status_code == 200
    assert placed.json()["status"] == "PLACED"
    assert client.post("/api/orders", headers=headers, json={"confirmation_id": confirmed["confirmation_id"]}).status_code == 409
    order_id = placed.json()["order_id"]
    other = _token(client)
    assert client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {other}"}).status_code == 404
    assert client.get(f"/api/orders/{order_id}", headers=headers).status_code == 200


def test_preview_invalidated_when_same_total_cart_changes(client: TestClient):
    _open_restaurant()
    token = _token(client, budget=10000)
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    assert preview["confirmation_id"]
    with SessionLocal() as db:
        orderable = db.scalar(select(Dish).where(
            Dish.restaurant_id == "R001", Dish.veg_type == "veg",
            Dish.price == 343, Dish.id != "D0001",
        ))
        assert orderable is not None
    client.delete("/api/cart", headers=headers)
    client.post("/api/cart/items", headers=headers, json={"dish_id": orderable.id, "quantity": 1})
    result = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]})
    assert result.status_code == 409


def test_mcp_requires_bearer_and_exposes_only_contract_tools(client: TestClient):
    from backend.mcp_server import mcp

    assert client.post("/mcp", json={}).status_code == 401
    names = {tool.name for tool in mcp._tool_manager.list_tools()}
    assert names == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }


def test_closed_restaurant_rejects_cart_add_and_simulator_advances_owned_orders(client: TestClient):
    token = _token(client, budget=10000)
    headers = {"Authorization": f"Bearer {token}"}
    with SessionLocal() as db:
        restaurant = db.get(Restaurant, "R001")
        restaurant.is_open = False
        db.commit()
    closed = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    assert closed.status_code == 409
    _open_restaurant()
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    confirmation = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": confirmation}).json()
    expected = ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    for state in expected:
        assert client.post("/api/simulator/advance", headers=headers).json()["advanced_orders"] == 1
        assert client.get(f"/api/orders/{placed['order_id']}", headers=headers).json()["status"] == state
    other = _token(client)
    assert client.post("/api/simulator/advance", headers={"Authorization": f"Bearer {other}"}).json()["advanced_orders"] == 0
    assert client.post(f"/api/orders/{placed['order_id']}/cancel", headers=headers).status_code == 409


def test_registration_long_password_and_dataset_allergen_aliases(client: TestClient):
    registration = client.post("/api/auth/register", json={
        "email": "long-password@example.com",
        "password": "p" * 80,
        "diet": "veg",
        "allergens": ["PEANUTS", "tree nuts"],
        "city": " Bengaluru ",
        "budget": 450,
    })
    assert registration.status_code == 201
    profile = registration.json()["profile"]
    assert profile["allergens"] == ["peanut", "tree_nut"]
    assert profile["city"] == "Bengaluru"
    login = client.post("/api/auth/login", json={"email": "long-password@example.com", "password": "p" * 80})
    assert login.status_code == 200
    assert client.post("/api/eval/token", json={
        "diet": "veg", "allergens": ["unlisted-allergen"], "city": "Pune", "budget": 500,
    }).status_code == 422


def test_agent_reports_missing_gemini_configuration(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    token = _token(client)
    response = client.post(
        "/api/agent/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Find me dinner", "history": []},
    )
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
