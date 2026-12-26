"""The user's cart. One restaurant per cart. Guardrails run on every add."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CartItem, Dish, Restaurant, User
from app.services import geo
from app.services.catalog import distance_and_travel
from app.services.errors import Conflict, Forbidden, NotFound, ServiceError
from app.services.guardrails import check_dish

MAX_QTY_PER_ITEM = 20


def _items(db: Session, user: User) -> list[CartItem]:
    return list(db.scalars(select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.id)))


def view_cart(db: Session, user: User) -> dict:
    items = _items(db, user)
    if not items:
        return {"items": [], "restaurant": None, "subtotal": 0, "item_count": 0}
    r: Restaurant = items[0].dish.restaurant
    _, travel = distance_and_travel(user, r)
    return {
        "restaurant": {"restaurant_id": r.id, "name": r.name,
                       "open_now": geo.is_open_now(r.is_open, r.open_hours)},
        "items": [{"dish_id": i.dish_id, "name": i.dish.name, "price": i.dish.price,
                   "quantity": i.quantity, "line_total": i.dish.price * i.quantity,
                   "veg_type": i.dish.veg_type, "spice_level": i.dish.spice_level,
                   "allergens": i.dish.allergens} for i in items],
        "subtotal": sum(i.dish.price * i.quantity for i in items),
        "item_count": sum(i.quantity for i in items),
        "eta_minutes": max(i.dish.prep_minutes for i in items) + travel,
    }


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1,
                mode: str = "add", replace_cart: bool = False) -> dict:
    """mode="add": add `quantity` more. mode="set": set the quantity exactly (0 removes the dish).
    replace_cart=True empties a cart from another restaurant first."""
    if mode not in ("add", "set"):
        raise ServiceError("INVALID_INPUT", "mode must be 'add' or 'set'")
    if quantity < 0 or (mode == "add" and quantity == 0):
        raise ServiceError("INVALID_INPUT", "quantity must be at least 1 (use mode='set' with 0 to remove)")

    dish = db.get(Dish, dish_id.strip().upper())
    if not dish:
        raise NotFound("DISH_NOT_FOUND", f"Dish '{dish_id}' does not exist. Use get_menu to find dish ids.")
    items = _items(db, user)
    existing = next((i for i in items if i.dish_id == dish.id), None)

    if mode == "set" and quantity == 0:  # removal is always allowed
        if existing:
            db.delete(existing)
            db.commit()
        return view_cart(db, user)

    # --- guardrails (code, not prompt) ---
    v = check_dish(user.diet, user.allergens, name=dish.name, veg_type=dish.veg_type,
                   jain_friendly=dish.jain_friendly, allergens=dish.allergens)
    if v:
        raise Forbidden(v.code, v.message + " Not added. Suggest a safe alternative instead.")
    r = dish.restaurant
    if not geo.is_open_now(r.is_open, r.open_hours):
        raise ServiceError("RESTAURANT_CLOSED", f"{r.name} is closed right now ({r.open_hours} IST). "
                           "Pick an open restaurant.")
    other = [i for i in items if i.dish.restaurant_id != r.id]
    if other:
        if not replace_cart:
            raise Conflict("CART_HAS_OTHER_RESTAURANT",
                           f"The cart has items from {other[0].dish.restaurant.name}. Ask the user whether to "
                           "start a new cart, then call again with replace_cart=true.")
        for i in items:
            db.delete(i)
        existing = None

    new_qty = quantity if mode == "set" else (existing.quantity if existing else 0) + quantity
    if new_qty > MAX_QTY_PER_ITEM:
        raise ServiceError("QUANTITY_TOO_HIGH", f"At most {MAX_QTY_PER_ITEM} of one dish per order.")
    if existing:
        existing.quantity = new_qty
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_qty))
    db.commit()
    return view_cart(db, user)


def update_quantity(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    """Set the exact quantity of a dish that is already in the cart (0 removes it)."""
    if not any(i.dish_id == dish_id.strip().upper() for i in _items(db, user)):
        raise NotFound("NOT_IN_CART", f"Dish '{dish_id}' is not in the cart. Use view_cart to see what is.")
    return add_to_cart(db, user, dish_id, quantity, mode="set")


def clear_cart(db: Session, user: User) -> dict:
    for i in _items(db, user):
        db.delete(i)
    db.commit()
    return view_cart(db, user)

