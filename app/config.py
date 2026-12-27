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

    # LLM for Genie (any OpenAI-compatible endpoint: Gemini, Groq, OpenRouter...)
    gemini_api_key: str = ""
    llm_api_key: str = ""                 # overrides gemini_api_key if set
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_model: str = "gemini-3.1-flash-lite"
    llm_fallback_model: str = "gemini-flash-lite-latest"   # used if the main model is down/overloaded
    llm_timeout_seconds: float = 40.0
    # Reference paid-tier prices (USD per 1M tokens) used to report eval cost honestly.
    llm_price_in_per_m: float = 0.10
    llm_price_out_per_m: float = 0.40
    max_agent_steps: int = 8              # max LLM<->tool rounds per user message

    # Where Genie reaches our own MCP server. Render sets PORT; locally uvicorn uses 8000.
    port: int = 8000
    self_url: str = ""                          # set explicitly on serverless hosts, e.g. https://x.vercel.app
    vercel_project_production_url: str = ""     # Vercel system env var (no https:// prefix)

    @property
    def mcp_url(self) -> str:
        base = self.self_url or (f"https://{self.vercel_project_production_url}"
                                 if self.vercel_project_production_url else f"http://127.0.0.1:{self.port}")
        return base.rstrip("/") + "/mcp"

    @property
    def api_key(self) -> str:
        return self.llm_api_key or self.gemini_api_key


settings = Settings()
