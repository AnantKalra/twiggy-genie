"""The FastAPI app: creates tables, seeds data on first start, and plugs in all routes.

Run locally:  uv run uvicorn app.main:app --reload
Then open:    http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import auth_routes, catalog_routes, order_routes
from app.services.errors import ServiceError
from scripts.seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()  # creates tables + loads the dataset if it isn't loaded yet
    yield


app = FastAPI(title="Twiggy Genie", version="0.1.0", lifespan=lifespan)
app.include_router(auth_routes.router)
app.include_router(catalog_routes.router)
app.include_router(order_routes.router)


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError):
    """Any business-rule refusal becomes JSON like {"error": "ALLERGEN_CONFLICT", "message": "..."}."""
    return JSONResponse(status_code=exc.status, content=exc.to_dict())


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
