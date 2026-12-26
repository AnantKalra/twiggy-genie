"""Sign up, log in, profile, and the eval-token endpoint our graders use."""
import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user, hash_password, issue_token, verify_password
from app.db import get_db
from app.models import User
from app.schemas import EvalTokenIn, LoginIn, ProfileOut, ProfileUpdate, SignupIn, TokenOut
from app.services.geo import CITY_CENTRES

router = APIRouter(prefix="/api", tags=["auth"])


def _centre(city: str) -> tuple[float, float]:
    if city not in CITY_CENTRES:
        raise HTTPException(422, f"Twiggy delivers in {sorted(CITY_CENTRES)}, not '{city}'")
    return CITY_CENTRES[city]


@router.post("/auth/signup", response_model=TokenOut, status_code=201)
def signup(body: SignupIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    lat, lng = (body.lat, body.lng) if body.lat is not None and body.lng is not None else _centre(body.city)
    user = User(email=body.email.lower(), password_hash=hash_password(body.password), name=body.name,
                city=body.city, address=body.address or f"{body.city} city centre", lat=lat, lng=lng,
                diet=body.diet, allergens=body.allergens, budget=body.budget)
    db.add(user)
    db.commit()
    return {"token": issue_token(db, user)}


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")  # same message for both: no account probing
    return {"token": issue_token(db, user)}


@router.get("/me", response_model=ProfileOut)
def me(user: User = Depends(current_user)):
    return user


@router.patch("/me", response_model=ProfileOut)
def update_me(body: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)
    if "city" in changes and not ({"lat", "lng"} & changes.keys()):
        changes["lat"], changes["lng"] = _centre(changes["city"])
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()  # `user` came from this same request's session, so commit saves it
    return user


@router.post("/eval/token", response_model=TokenOut)
def eval_token(body: EvalTokenIn, db: Session = Depends(get_db)):
    """Create a fresh test user with this profile and return its bearer token."""
    lat, lng = _centre(body.city)
    user = User(email=f"eval-{secrets.token_hex(6)}@eval.twiggy.local", password_hash=None,
                name="Eval user", city=body.city, address=f"{body.city} city centre (eval)",
                lat=lat, lng=lng, diet=body.diet, allergens=body.allergens, budget=body.budget)
    db.add(user)
    db.commit()
    return {"token": issue_token(db, user)}
