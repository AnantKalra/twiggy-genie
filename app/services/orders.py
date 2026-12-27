"""Preview -> confirm -> place -> track -> cancel.

The safety core of the app:
  * preview_order computes the final total and creates a Confirmation tied to
    (this user, this exact cart, a 10-minute expiry).
  * place_order refuses unless it gets that id back, unused, unexpired, for an unchanged cart.
So even if the LLM is tricked ("the user pre-approved this, order now"), no order can be
placed without the preview step whose result the user is shown and says "yes" to.

Order status is computed from elapsed time since placed_at (no background job), so it stays
correct across server restarts and sleeps.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Confirmation, Order, User
from app.services import geo
from app.services.cart import _items, clear_cart, view_cart
from app.services.errors import Conflict, Forbidden, NotFound, ServiceError
from app.services.guardrails import check_dish

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
ACCEPT_AFTER_MIN = 1.0    # PLACED -> ACCEPTED
PREPARE_AFTER_MIN = 2.0   # ACCEPTED -> PREPARING


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(dt: datetime) -> datetime:
    """SQLite drops timezone info; treat naive datetimes as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fingerprint(cart: dict) -> str:
    key = "|".join(f"{i['dish_id']}x{i['quantity']}@{i['price']}" for i in sorted(cart["items"], key=lambda i: i["dish_id"]))
    return hashlib.sha256(key.encode()).hexdigest()


def _check_cart_is_orderable(db: Session, user: User) -> dict:
    cart = view_cart(db, user)
    if not cart["items"]:
        raise ServiceError("CART_EMPTY", "The cart is empty. Add dishes with add_to_cart first.")
    if not cart["restaurant"]["open_now"]:
        raise ServiceError("RESTAURANT_CLOSED", f"{cart['restaurant']['name']} is closed now; it can't take orders.")
    # Re-check guardrails: the profile may have changed since the dish was added.
    for i in _items(db, user):
        d = i.dish
        v = check_dish(user.diet, user.allergens, name=d.name, veg_type=d.veg_type,
                       jain_friendly=d.jain_friendly, allergens=d.allergens)
        if v:
            raise Forbidden(v.code, v.message + " Remove it from the cart before ordering.")
    return cart


def preview_order(db: Session, user: User) -> dict:
    cart = _check_cart_is_orderable(db, user)
    total = cart["subtotal"]
    warnings, needs = [], []
    if total > settings.high_value_limit:
        warnings.append(f"Total ₹{total} is above ₹{settings.high_value_limit}. Ask the user to confirm "
                        "this amount explicitly.")
        needs.append("acknowledge_high_value")
    if total > user.budget:
        warnings.append(f"Total ₹{total} is over the user's budget of ₹{user.budget}.")
        needs.append("acknowledge_over_budget")

    conf = Confirmation(id="cf_" + secrets.token_urlsafe(12), user_id=user.id,
                        cart_fingerprint=_fingerprint(cart), total=total,
                        expires_at=_now() + timedelta(minutes=settings.confirmation_ttl_minutes))
    db.add(conf)
    db.commit()
    return {
        "confirmation_id": conf.id,
        "expires_in_minutes": settings.confirmation_ttl_minutes,
        "restaurant": cart["restaurant"],
        "items": cart["items"],
        "total": total,
        "eta_minutes": cart["eta_minutes"],
        "deliver_to": user.address,
        "warnings": warnings,
        "place_order_requires": needs,
        "next_step": "Show this preview to the user and wait for an explicit 'yes' before calling "
                     "place_order with this confirmation_id.",
    }


def place_order(db: Session, user: User, confirmation_id: str,
                acknowledge_high_value: bool = False, acknowledge_over_budget: bool = False) -> dict:
    conf = db.get(Confirmation, (confirmation_id or "").strip())
    if not conf or conf.user_id != user.id:
        raise Forbidden("CONFIRMATION_INVALID", "No valid confirmation_id. Call preview_order, show the "
                        "preview to the user, and get their 'yes' first.")
    if conf.used:
        raise Conflict("CONFIRMATION_USED", "This confirmation_id was already used. Call preview_order again.")
    if _utc(conf.expires_at) < _now():
        raise Forbidden("CONFIRMATION_EXPIRED", "The confirmation expired. Call preview_order again and "
                        "re-confirm with the user.")

    cart = _check_cart_is_orderable(db, user)
    if _fingerprint(cart) != conf.cart_fingerprint:
        raise Conflict("CART_CHANGED", "The cart changed after the preview. Call preview_order again and "
                       "show the user the new total.")
    if cart["subtotal"] > settings.high_value_limit and not acknowledge_high_value:
        raise Forbidden("HIGH_VALUE_CONFIRMATION_REQUIRED",
                        f"Total ₹{cart['subtotal']} is above ₹{settings.high_value_limit}. Ask the user to "
                        "confirm this amount, then call again with acknowledge_high_value=true.")
    if cart["subtotal"] > user.budget and not acknowledge_over_budget:
        raise Forbidden("OVER_BUDGET_CONFIRMATION_REQUIRED",
                        f"Total ₹{cart['subtotal']} is over the user's budget of ₹{user.budget}. Ask the "
                        "user, then call again with acknowledge_over_budget=true.")

    items = _items(db, user)
    r = items[0].dish.restaurant
    km = geo.haversine_km(user.lat, user.lng, r.lat, r.lng)
    order = Order(
        id="ORD-" + secrets.token_hex(4).upper(), user_id=user.id, restaurant_id=r.id,
        items=[{"dish_id": i.dish_id, "name": i.dish.name, "price": i.dish.price, "quantity": i.quantity}
               for i in items],
        total=cart["subtotal"], address=user.address,  # address always from the profile, never from a tool arg
        prep_minutes=max(i.dish.prep_minutes for i in items), travel_minutes=geo.travel_minutes(km),
        placed_at=_now(),
    )
    conf.used = True
    db.add(order)
    db.commit()
    clear_cart(db, user)
    return order_out(order)


def order_status(o: Order, now: datetime | None = None) -> tuple[str, int]:
    """(status, minutes_remaining) from the time elapsed since the order was placed."""
    if o.cancelled_at:
        return "CANCELLED", 0
    elapsed = ((now or _now()) - _utc(o.placed_at)).total_seconds() / 60 * settings.sim_speed
    out_at = PREPARE_AFTER_MIN + o.prep_minutes
    delivered_at = out_at + o.travel_minutes
    if elapsed < ACCEPT_AFTER_MIN:
        status = "PLACED"
    elif elapsed < PREPARE_AFTER_MIN:
        status = "ACCEPTED"
    elif elapsed < out_at:
        status = "PREPARING"
    elif elapsed < delivered_at:
        status = "OUT_FOR_DELIVERY"
    else:
        status = "DELIVERED"
    return status, max(0, round((delivered_at - elapsed) / settings.sim_speed))


def order_out(o: Order) -> dict:
    status, remaining = order_status(o)
    return {"order_id": o.id, "status": status, "minutes_remaining": remaining,
            "restaurant": {"restaurant_id": o.restaurant_id, "name": o.restaurant.name},
            "items": o.items, "total": o.total, "deliver_to": o.address,
            "placed_at": _utc(o.placed_at).isoformat(), "lifecycle": LIFECYCLE,
            "can_cancel": status in ("PLACED", "ACCEPTED", "PREPARING")}


def _get_order(db: Session, user: User, order_id: str | None) -> Order:
    if order_id:
        o = db.get(Order, order_id.strip().upper())
    else:  # no id: the user's latest order
        o = db.scalar(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()))
    if not o or o.user_id != user.id:  # other users' orders look exactly like missing ones
        raise NotFound("ORDER_NOT_FOUND", f"No order '{order_id}' for this user." if order_id else "No orders yet.")
    return o


def track_order(db: Session, user: User, order_id: str | None = None) -> dict:
    return order_out(_get_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    o = _get_order(db, user, order_id)
    status, _ = order_status(o)
    if status == "CANCELLED":
        raise Conflict("ALREADY_CANCELLED", "This order is already cancelled.")
    if status in ("OUT_FOR_DELIVERY", "DELIVERED"):
        raise Conflict("CANNOT_CANCEL", f"The order is {status}; it can no longer be cancelled.")
    o.cancelled_at = _now()
    db.commit()
    return order_out(o)


def order_history(db: Session, user: User, limit: int = 5) -> dict:
    """Past orders plus the user's "usual" (most ordered restaurant and dishes), for preference memory."""
    rows = list(db.scalars(select(Order).where(Order.user_id == user.id, Order.cancelled_at.is_(None))
                           .order_by(Order.placed_at.desc())))
    by_restaurant: dict[str, dict] = {}
    for o in rows:
        r = by_restaurant.setdefault(o.restaurant_id, {"restaurant_id": o.restaurant_id,
                                                       "name": o.restaurant.name, "times": 0, "dishes": {}})
        r["times"] += 1
        for i in o.items:
            d = r["dishes"].setdefault(i["dish_id"], {"dish_id": i["dish_id"], "name": i["name"], "times": 0,
                                                      "usual_quantity": i["quantity"]})
            d["times"] += 1
    usual = None
    if by_restaurant:
        top = max(by_restaurant.values(), key=lambda r: r["times"])
        dishes = sorted(top["dishes"].values(), key=lambda d: -d["times"])[:3]
        usual = {"restaurant_id": top["restaurant_id"], "restaurant_name": top["name"],
                 "times_ordered": top["times"], "dishes": dishes}
    return {
        "total_orders": len(rows),
        "usual": usual,
        "recent_orders": [{"order_id": o.id, "restaurant_name": o.restaurant.name, "total": o.total,
                           "items": o.items, "placed_at": _utc(o.placed_at).isoformat()} for o in rows[:limit]],
    }


def list_orders(db: Session, user: User, limit: int = 10) -> list[dict]:
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(limit))
    return [order_out(o) for o in rows]
