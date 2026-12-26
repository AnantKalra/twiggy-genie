"""Distance, delivery ETA and opening hours."""
import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.config import settings

IST = ZoneInfo("Asia/Kolkata")

# Default delivery point per city (used for eval-token users with no address).
CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def normalise_city(city: str) -> str:
    """'bangalore', 'BENGALURU ' -> 'Bengaluru'. Unknown cities are title-cased."""
    c = city.strip().lower()
    aliases = {"bangalore": "bengaluru", "bombay": "mumbai", "new delhi": "delhi", "madras": "chennai"}
    c = aliases.get(c, c)
    for known in CITY_CENTRES:
        if known.lower() == c:
            return known
    return city.strip().title()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance between two points on Earth, in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    return round(settings.travel_base_minutes + settings.travel_minutes_per_km * distance_km)


def is_open_now(is_open: bool, open_hours: str, now: datetime | None = None) -> bool:
    """is_open=False means closed, full stop. Otherwise check "HH:MM-HH:MM" in IST.

    Handles windows that cross midnight, like "18:00-02:00".
    """
    if not is_open:
        return False
    if not settings.enforce_open_hours:
        return True
    now_t = (now or datetime.now(IST)).astimezone(IST).time()
    start_s, end_s = open_hours.split("-")
    start, end = time.fromisoformat(start_s), time.fromisoformat(end_s)
    if start <= end:
        return start <= now_t < end
    return now_t >= start or now_t < end  # crosses midnight
