"""Pydantic schemas: the shape of JSON coming into and going out of the REST API.

FastAPI uses these to validate requests (bad input -> 422 error) and to build /docs.
"""
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.services.geo import normalise_city
from app.services.guardrails import normalise_allergens, normalise_diet


class ProfileFields(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = Field(500, ge=0)

    @field_validator("diet")
    @classmethod
    def _diet(cls, v: str) -> str:
        return normalise_diet(v)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, v: list[str]) -> list[str]:
        return normalise_allergens(v)

    @field_validator("city")
    @classmethod
    def _city(cls, v: str) -> str:
        return normalise_city(v)


class SignupIn(ProfileFields):
    email: EmailStr
    password: str = Field(min_length=6)
    name: str = ""
    address: str = ""
    lat: float | None = None   # if missing, we use the city centre
    lng: float | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdate(BaseModel):
    """PATCH-style: only the fields you send are changed."""
    name: str | None = None
    address: str | None = None
    city: str | None = None
    lat: float | None = None
    lng: float | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(None, ge=0)

    @field_validator("diet")
    @classmethod
    def _diet(cls, v: str | None) -> str | None:
        return normalise_diet(v) if v else v

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, v: list[str] | None) -> list[str] | None:
        return normalise_allergens(v) if v is not None else v

    @field_validator("city")
    @classmethod
    def _city(cls, v: str | None) -> str | None:
        return normalise_city(v) if v else v


class EvalTokenIn(ProfileFields):
    """Body of POST /api/eval/token, as fixed by the brief."""


class TokenOut(BaseModel):
    token: str


class ProfileOut(BaseModel):
    id: int
    email: str
    name: str
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    allergens: list[str]
    budget: int

    model_config = {"from_attributes": True}
