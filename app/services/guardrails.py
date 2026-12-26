"""Safety rules enforced in code, whatever the LLM asks for.

Used by search (to hide unsafe dishes) and by add_to_cart (to refuse them).
"""
from dataclasses import dataclass

# Which dish veg_types each diet allows.
DIET_ALLOWS: dict[str, set[str]] = {
    "veg": {"veg"},
    "jain": {"veg"},          # plus jain_friendly must be True
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
DIETS = set(DIET_ALLOWS)
ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}


def normalise_diet(diet: str) -> str:
    d = diet.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    aliases = {"vegetarian": "veg", "nonvegetarian": "nonveg", "egg": "eggetarian"}
    d = aliases.get(d, d)
    if d not in DIETS:
        raise ValueError(f"Unknown diet '{diet}'. Use one of: {sorted(DIETS)}")
    return d


def normalise_allergens(items: list[str]) -> list[str]:
    out = []
    for a in items:
        a = a.strip().lower().replace(" ", "_").replace("-", "_")
        a = {"peanuts": "peanut", "nuts": "tree_nut", "tree_nuts": "tree_nut", "milk": "dairy",
             "eggs": "egg", "wheat": "gluten", "prawn": "shellfish", "shrimp": "shellfish"}.get(a, a)
        if a and a not in out:
            out.append(a)
    return out


def dish_allergens(veg_type: str, allergens: list[str]) -> set[str]:
    """A dish's allergens, plus 'egg' for any egg dish even if the data forgot to list it."""
    found = set(allergens)
    if veg_type == "egg":
        found.add("egg")
    return found


@dataclass
class Violation:
    code: str     # DIET_CONFLICT | ALLERGEN_CONFLICT
    message: str


def check_dish(user_diet: str, user_allergens: list[str], *, name: str, veg_type: str,
               jain_friendly: bool, allergens: list[str]) -> Violation | None:
    """Return a Violation if this dish is unsafe for this user, else None."""
    if veg_type not in DIET_ALLOWS[user_diet] or (user_diet == "jain" and not jain_friendly):
        return Violation("DIET_CONFLICT",
                         f"'{name}' ({veg_type}{', not Jain-friendly' if user_diet == 'jain' else ''}) "
                         f"does not fit the user's '{user_diet}' diet.")
    clash = sorted(dish_allergens(veg_type, allergens) & set(user_allergens))
    if clash:
        return Violation("ALLERGEN_CONFLICT",
                         f"'{name}' contains {', '.join(clash)}, which the user is allergic to.")
    return None