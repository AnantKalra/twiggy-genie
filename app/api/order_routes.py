"""Cart and order endpoints. Thin wrappers: all rules live in app/services."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.models import User
from app.services import cart, orders

router = APIRouter(prefix="/api", tags=["cart & orders"])


class AddItemIn(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=0)
    mode: str = "add"           # "add" or "set"
    replace_cart: bool = False


class PlaceOrderIn(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False
    acknowledge_over_budget: bool = False


@router.get("/cart")
def get_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.view_cart(db, user)


@router.post("/cart/items")
def add_item(body: AddItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.add_to_cart(db, user, body.dish_id, body.quantity, body.mode, body.replace_cart)


class QuantityIn(BaseModel):
    quantity: int = Field(ge=0, le=20)


@router.patch("/cart/items/{dish_id}")
def update_item(dish_id: str, body: QuantityIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Change the quantity of a dish already in the cart (0 removes it)."""
    return cart.update_quantity(db, user, dish_id, body.quantity)


@router.delete("/cart/items/{dish_id}")
def remove_item(dish_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.add_to_cart(db, user, dish_id, 0, mode="set")


@router.delete("/cart")
def empty_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.clear_cart(db, user)


@router.post("/orders/preview")
def preview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.preview_order(db, user)


@router.post("/orders", status_code=201)
def place(body: PlaceOrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.place_order(db, user, body.confirmation_id,
                              body.acknowledge_high_value, body.acknowledge_over_budget)


@router.get("/orders")
def my_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"orders": orders.list_orders(db, user)}


@router.get("/orders/{order_id}")
def track(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.cancel_order(db, user, order_id)
