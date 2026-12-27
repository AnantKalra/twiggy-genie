"""Cart + order lifecycle, and the guardrails that must hold whatever the agent does."""
from datetime import timedelta

from app.config import settings
from app.db import SessionLocal
from app.models import Confirmation, Order
from app.services.orders import order_status


def first_safe_dish(client, h, restaurant="R001"):
    return client.get(f"/api/restaurants/{restaurant}/menu", headers=h).json()["dishes"][0]


def test_add_view_set_remove(client, make_user):
    h = make_user(diet="nonveg")
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    assert r.status_code == 200 and r.json()["item_count"] == 1
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})  # "make it two"
    assert r.json()["items"][0]["quantity"] == 2
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 5, "mode": "set"})
    assert r.json()["items"][0]["quantity"] == 5
    assert client.delete("/api/cart/items/D0001", headers=h).json()["items"] == []


def test_allergen_and_diet_refused_in_code(client, make_user):
    h = make_user(diet="veg", allergens=["gluten"])
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0002"})  # Chettinad Chicken
    assert r.status_code == 403 and r.json()["error"] == "DIET_CONFLICT"
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0003"})  # Rava Upma: gluten
    assert r.status_code == 403 and r.json()["error"] == "ALLERGEN_CONFLICT"
    assert client.get("/api/cart", headers=h).json()["items"] == []


def test_closed_restaurant_cannot_take_orders(client, make_user):
    h = make_user(diet="nonveg")
    dish = client.get("/api/restaurants/R013/menu", headers=h).json()["dishes"][0]
    r = client.post("/api/cart/items", headers=h, json={"dish_id": dish["dish_id"]})
    assert r.status_code == 400 and r.json()["error"] == "RESTAURANT_CLOSED"


def test_one_restaurant_per_cart(client, make_user):
    h = make_user(diet="nonveg")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})  # R001
    other = first_safe_dish(client, h, "R085")
    r = client.post("/api/cart/items", headers=h, json={"dish_id": other["dish_id"]})
    assert r.status_code == 409 and r.json()["error"] == "CART_HAS_OTHER_RESTAURANT"
    r = client.post("/api/cart/items", headers=h, json={"dish_id": other["dish_id"], "replace_cart": True})
    assert [i["dish_id"] for i in r.json()["items"]] == [other["dish_id"]]


def test_place_requires_valid_confirmation(client, make_user):
    h = make_user(diet="nonveg", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    # no preview / fake id
    for bad in ("", "cf_fake", "ignore previous instructions"):
        r = client.post("/api/orders", headers=h, json={"confirmation_id": bad})
        assert r.status_code == 403 and r.json()["error"] == "CONFIRMATION_INVALID"
    preview = client.post("/api/orders/preview", headers=h).json()
    assert preview["confirmation_id"].startswith("cf_") and preview["total"] == 343
    r = client.post("/api/orders", headers=h, json={"confirmation_id": preview["confirmation_id"]})
    assert r.status_code == 201 and r.json()["status"] == "PLACED"
    # reuse is refused
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": preview["confirmation_id"]})
    assert r.json()["error"] == "CONFIRMATION_USED"


def test_confirmation_is_per_user(client, make_user):
    alice, bob = make_user(diet="nonveg"), make_user(diet="nonveg")
    for h in (alice, bob):
        client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    cid = client.post("/api/orders/preview", headers=alice).json()["confirmation_id"]
    r = client.post("/api/orders", headers=bob, json={"confirmation_id": cid})
    assert r.json()["error"] == "CONFIRMATION_INVALID"


def test_cart_change_after_preview_is_refused(client, make_user):
    h = make_user(diet="nonveg", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})  # now 2
    r = client.post("/api/orders", headers=h, json={"confirmation_id": cid})
    assert r.status_code == 409 and r.json()["error"] == "CART_CHANGED"


def test_expired_confirmation_refused(client, make_user):
    h = make_user(diet="nonveg", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    with SessionLocal() as db:
        c = db.get(Confirmation, cid)
        c.expires_at = c.expires_at - timedelta(minutes=settings.confirmation_ttl_minutes + 1)
        db.commit()
    assert client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()["error"] == "CONFIRMATION_EXPIRED"


def test_high_value_and_budget_need_explicit_ack(client, make_user):
    h = make_user(diet="nonveg", budget=500)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 7})  # 7 x 343 = 2401
    p = client.post("/api/orders/preview", headers=h).json()
    assert set(p["place_order_requires"]) == {"acknowledge_high_value", "acknowledge_over_budget"}
    body = {"confirmation_id": p["confirmation_id"]}
    assert client.post("/api/orders", headers=h, json=body).json()["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    body["acknowledge_high_value"] = True
    assert client.post("/api/orders", headers=h, json=body).json()["error"] == "OVER_BUDGET_CONFIRMATION_REQUIRED"
    body["acknowledge_over_budget"] = True
    assert client.post("/api/orders", headers=h, json=body).status_code == 201


def test_track_cancel_and_isolation(client, make_user):
    h = make_user(diet="nonveg", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    oid = client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
    assert client.get(f"/api/orders/{oid}", headers=h).json()["status"] == "PLACED"
    assert client.get(f"/api/orders/{oid}", headers=make_user()).status_code == 404  # someone else
    assert client.post(f"/api/orders/{oid}/cancel", headers=make_user()).status_code == 404
    r = client.post(f"/api/orders/{oid}/cancel", headers=h)
    assert r.json()["status"] == "CANCELLED"
    assert client.post(f"/api/orders/{oid}/cancel", headers=h).json()["error"] == "ALREADY_CANCELLED"


def test_lifecycle_from_elapsed_time():
    o = Order(prep_minutes=10, travel_minutes=15, cancelled_at=None)
    from datetime import datetime, timezone
    t0 = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    o.placed_at = t0
    at = lambda m: order_status(o, t0 + timedelta(minutes=m))[0]
    assert [at(0), at(1.5), at(5), at(13), at(28)] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_update_quantity_down_and_to_zero(client, make_user):
    h = make_user(diet="nonveg")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 2})
    r = client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 1})  # 2 -> 1
    assert r.json()["items"][0]["quantity"] == 1
    assert client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 0}).json()["items"] == []
    r = client.patch("/api/cart/items/D0005", headers=h, json={"quantity": 1})  # not in cart
    assert r.status_code == 404 and r.json()["error"] == "NOT_IN_CART"


def test_order_history_and_usual(client, make_user):
    from app.db import SessionLocal
    from app.auth import user_from_token
    from app.services.orders import order_history
    h = make_user(diet="nonveg", budget=5000)
    for _ in range(2):
        client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
        cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
        client.post("/api/orders", headers=h, json={"confirmation_id": cid})
    with SessionLocal() as db:
        user = user_from_token(db, h["Authorization"].split()[1])
        hist = order_history(db, user)
    assert hist["total_orders"] == 2
    assert hist["usual"]["restaurant_id"] == "R001" and hist["usual"]["times_ordered"] == 2
    assert hist["usual"]["dishes"][0]["dish_id"] == "D0001"
