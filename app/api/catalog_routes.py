"""Restaurant search and menus (login required: results depend on the user's profile)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.models import User
from app.services import catalog

router = APIRouter(prefix="/api/restaurants", tags=["catalog"])


@router.get("")
def search(
    city: str | None = None,
    q: str | None = Query(None, description="restaurant, cuisine or dish name"),
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = Query(None, ge=1, le=5),
    max_spice: int | None = Query(None, ge=1, le=5),
    include_closed: bool = False,
    limit: int = Query(10, ge=1, le=25),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = catalog.SearchFilters(city=city, query=q, cuisine=cuisine, veg_only=veg_only,
                              max_price=max_price, min_rating=min_rating,
                              max_eta_minutes=max_eta_minutes, min_spice=min_spice,
                              max_spice=max_spice, include_closed=include_closed, limit=limit)
    return {"results": catalog.search_restaurants(db, user, f)}


@router.get("/{restaurant_id}/menu")
def menu(restaurant_id: str, show_all: bool = False,
         user: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.get_menu(db, user, restaurant_id, show_all)
