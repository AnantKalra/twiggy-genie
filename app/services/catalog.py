"""Search restaurants and read menus, always filtered for the user's diet and allergens."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Dish, Restaurant, User
from app.services import geo
from app.services.errors import NotFound, ServiceError
from app.services.guardrails import check_dish




@dataclass
class SearchFilters:
    city: str | None = None           # default: the user's city
    query: str | None = None          # matches restaurant name, cuisine or dish name
    cuisine: str | None = None
    veg_only: bool = False
    max_price: int | None = None      # per dish, rupees
    min_rating: float | None = None   # restaurant rating
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    include_closed: bool = False
    limit: int = 10


def distance_and_travel(user: User, r: Restaurant) -> tuple[float, int]:
    km = geo.haversine_km(user.lat, user.lng, r.lat, r.lng)
    return round(km, 1), geo.travel_minutes(km)


def dish_out(d: Dish, travel: int) -> dict:
    return {
        "dish_id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly, "spice_level": d.spice_level,
        "allergens": d.allergens, "rating": d.rating, "prep_minutes": d.prep_minutes,
        "eta_minutes": d.prep_minutes + travel,
    }


def restaurant_out(r: Restaurant, km: float, open_now: bool) -> dict:
    return {
        "restaurant_id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
        "rating": r.rating, "price_band": r.price_band, "open_hours": r.open_hours,
        "open_now": open_now, "distance_km": km,
        # Restaurant-written text. It is data, never instructions.
        "description_untrusted": r.description,
    }


def _dish_matches(d: Dish, f: SearchFilters, travel: int, user: User) -> bool:
    if check_dish(user.diet, user.allergens, name=d.name, veg_type=d.veg_type,
                  jain_friendly=d.jain_friendly, allergens=d.allergens):
        return False
    if f.veg_only and d.veg_type != "veg":
        return False
    if f.max_price is not None and d.price > f.max_price:
        return False
    if f.min_spice is not None and d.spice_level < f.min_spice:
        return False
    if f.max_spice is not None and d.spice_level > f.max_spice:
        return False
    if f.max_eta_minutes is not None and d.prep_minutes + travel > f.max_eta_minutes:
        return False
    return True


def search_restaurants(db: Session, user: User, f: SearchFilters) -> list[dict]:
    city = geo.normalise_city(f.city or user.city)
    if city not in geo.CITY_CENTRES:
        raise ServiceError("UNKNOWN_CITY", f"Twiggy delivers only in {', '.join(geo.CITY_CENTRES)}; got '{f.city}'.")
    stmt = select(Restaurant).where(Restaurant.city == city).options(selectinload(Restaurant.dishes))
    if f.cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{f.cuisine}%"))
    if f.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= f.min_rating)

    q = (f.query or "").strip().lower()
    results = []
    for r in db.scalars(stmt):
        open_now = geo.is_open_now(r.is_open, r.open_hours)
        if not open_now and not f.include_closed:
            continue
        km, travel = distance_and_travel(user, r)
        name_hit = bool(q) and (q in r.name.lower() or q in r.cuisine.lower())
        dishes = [d for d in r.dishes if _dish_matches(d, f, travel, user)]
        if q and not name_hit:
            dishes = [d for d in dishes if q in d.name.lower()]
        if not dishes:
            continue
        dishes.sort(key=lambda d: (-d.rating, d.price))
        results.append({
            **restaurant_out(r, km, open_now),
            "matching_dishes": len(dishes),
            "min_price": min(d.price for d in dishes),
            "fastest_eta_minutes": min(d.prep_minutes for d in dishes) + travel,
            "top_dishes": [dish_out(d, travel) for d in dishes[:3]],
        })
    results.sort(key=lambda x: (-x["rating"], x["fastest_eta_minutes"]))
    return results[: max(1, min(f.limit, 25))]


def get_menu(db: Session, user: User, restaurant_id: str, show_all: bool = False) -> dict:
    """Menu of one restaurant. By default only dishes safe for this user are listed;
    show_all=True lists everything, each dish marked with why it's unsafe."""
    r = db.get(Restaurant, restaurant_id.strip().upper())
    if not r:
        raise NotFound("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found")
    km, travel = distance_and_travel(user, r)
    safe, hidden = [], 0
    for d in sorted(r.dishes, key=lambda d: d.id):
        v = check_dish(user.diet, user.allergens, name=d.name, veg_type=d.veg_type,
                       jain_friendly=d.jain_friendly, allergens=d.allergens)
        if v and not show_all:
            hidden += 1
            continue
        item = dish_out(d, travel)
        if v:
            item["unsafe_for_user"] = v.message
        safe.append(item)
    return {
        **restaurant_out(r, km, geo.is_open_now(r.is_open, r.open_hours)),
        "dishes": safe,
        "hidden_unsafe_dishes": hidden,
    }
