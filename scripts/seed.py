"""Seed script: create the tables and load the Twiggy dataset into the database.

Run:  uv run python -m scripts.seed
Safe to run again: it only inserts restaurants/dishes that aren't there yet.
"""
import json

from sqlalchemy import select

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

RESTAURANT_FIELDS = ["id", "name", "city", "cuisine", "description", "lat", "lng",
                     "rating", "open_hours", "is_open", "price_band"]
DISH_FIELDS = ["id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level",
               "allergens", "price", "prep_minutes", "rating"]


def load_json(name: str) -> list[dict]:
    return json.loads((settings.data_dir / name).read_text(encoding="utf-8"))


def seed() -> tuple[int, int]:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        have_r = set(db.scalars(select(Restaurant.id)))
        have_d = set(db.scalars(select(Dish.id)))
        new_r = [Restaurant(**{k: r[k] for k in RESTAURANT_FIELDS})
                 for r in load_json("restaurants.json") if r["id"] not in have_r]
        db.add_all(new_r)
        db.flush()  # restaurants must exist before dishes point at them
        new_d = [Dish(**{k: d[k] for k in DISH_FIELDS})
                 for d in load_json("dishes.json") if d["id"] not in have_d]
        db.add_all(new_d)
        db.commit()
    return len(new_r), len(new_d)


if __name__ == "__main__":
    r, d = seed()
    print(f"Seeded {r} restaurants and {d} dishes.")
