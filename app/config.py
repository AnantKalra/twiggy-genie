"""App settings, read from environment variables (or a local .env file).

Keeping settings here means no secret or URL is hard-coded anywhere else.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Local default is a SQLite file; on Render we set DATABASE_URL to Neon Postgres.
    database_url: str = f"sqlite:///{ROOT / 'twiggy.db'}"
    data_dir: Path = ROOT / "Data" / "twiggy_genie_v1"

    # Business rules
    high_value_limit: int = 2000          # orders above this need a second "yes"
    confirmation_ttl_minutes: int = 10    # how long a preview_order id stays valid
    enforce_open_hours: bool = True       # also check open_hours, not just is_open
    sim_speed: float = 1.0                # >1 makes the order simulator run faster (demos)

    # Delivery ETA model: travel = base + per_km * distance
    travel_base_minutes: float = 3.0
    travel_minutes_per_km: float = 2.0    # about 30 km/h in city traffic


settings = Settings()
