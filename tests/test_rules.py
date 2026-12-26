"""Unit tests for pure functions: diet/allergen guardrails, distance, opening hours."""
from datetime import datetime

import pytest

from app.config import settings
from app.services import geo
from app.services.guardrails import check_dish, normalise_allergens, normalise_diet


def dish(veg_type="veg", jain=True, allergens=()):
    return dict(name="Test dish", veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


@pytest.mark.parametrize("diet,veg_type,jain,ok", [
    ("veg", "veg", False, True),
    ("veg", "egg", False, False),
    ("veg", "nonveg", False, False),
    ("jain", "veg", True, True),
    ("jain", "veg", False, False),      # veg but not Jain-friendly
    ("eggetarian", "egg", False, True),
    ("eggetarian", "nonveg", False, False),
    ("nonveg", "nonveg", False, True),
])
def test_diet_rules(diet, veg_type, jain, ok):
    v = check_dish(diet, [], **dish(veg_type, jain))
    assert (v is None) == ok
    if not ok:
        assert v.code == "DIET_CONFLICT"


def test_allergen_blocked():
    v = check_dish("veg", ["peanut"], **dish(allergens=["peanut", "dairy"]))
    assert v and v.code == "ALLERGEN_CONFLICT" and "peanut" in v.message


def test_egg_dish_counts_as_egg_allergen_even_if_unlisted():
    v = check_dish("nonveg", ["egg"], **dish(veg_type="egg", allergens=[]))
    assert v and v.code == "ALLERGEN_CONFLICT"


def test_normalisers():
    assert normalise_diet("Vegetarian") == "veg"
    assert normalise_diet("non-veg") == "nonveg"
    assert normalise_allergens(["Peanuts", "tree nuts", "milk"]) == ["peanut", "tree_nut", "dairy"]
    with pytest.raises(ValueError):
        normalise_diet("carnivore")
    assert geo.normalise_city("bangalore") == "Bengaluru"


def test_haversine_and_travel():
    km = geo.haversine_km(12.9716, 77.5946, 13.04221, 77.61355)  # Bengaluru centre -> R001
    assert 7 < km < 9
    assert geo.travel_minutes(10) == 23  # 3 + 2*10


@pytest.mark.parametrize("hours,hhmm,expected", [
    ("10:00-23:00", "12:00", True),
    ("10:00-23:00", "23:30", False),
    ("18:00-02:00", "01:00", True),   # crosses midnight
    ("18:00-02:00", "12:00", False),
])
def test_open_hours(monkeypatch, hours, hhmm, expected):
    monkeypatch.setattr(settings, "enforce_open_hours", True)
    now = datetime.fromisoformat(f"2026-12-24T{hhmm}:00+05:30")
    assert geo.is_open_now(True, hours, now) is expected


def test_is_open_false_always_closed():
    assert geo.is_open_now(False, "00:00-23:59") is False
