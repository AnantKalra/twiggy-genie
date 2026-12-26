"""API tests: auth, per-user profiles, search filters and menus."""


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_eval_token_creates_user_with_profile(client, make_user):
    h = make_user(diet="jain", allergens=["gluten"], city="Delhi", budget=700)
    me = client.get("/api/me", headers=h).json()
    assert (me["diet"], me["allergens"], me["city"], me["budget"]) == ("jain", ["gluten"], "Delhi", 700)


def test_requires_token(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_signup_login_and_update_profile(client):
    body = {"email": "asha@example.com", "password": "secret123", "city": "Mumbai",
            "diet": "veg", "allergens": ["dairy"], "budget": 400, "address": "Andheri"}
    assert client.post("/api/auth/signup", json=body).status_code == 201
    assert client.post("/api/auth/signup", json=body).status_code == 409  # duplicate
    bad = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
    assert bad.status_code == 401
    token = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "secret123"}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    me = client.patch("/api/me", headers=h, json={"budget": 650}).json()
    assert me["budget"] == 650 and me["diet"] == "veg"


def test_search_never_returns_unsafe_dishes(client, make_user):
    h = make_user(diet="veg", allergens=["peanut"])
    results = client.get("/api/restaurants", headers=h, params={"limit": 25}).json()["results"]
    assert results
    for r in results:
        assert r["city"] == "Bengaluru"
        for d in r["top_dishes"]:
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


def test_search_filters(client, make_user):
    h = make_user(diet="nonveg")
    params = {"max_price": 300, "min_spice": 4, "max_eta_minutes": 40, "limit": 25}
    for r in client.get("/api/restaurants", headers=h, params=params).json()["results"]:
        for d in r["top_dishes"]:
            assert d["price"] <= 300 and d["spice_level"] >= 4 and d["eta_minutes"] <= 40


def test_closed_restaurants_hidden_unless_asked(client, make_user):
    # R013 has is_open=false in the dataset
    menu = client.get("/api/restaurants/R013/menu", headers=make_user(diet="nonveg")).json()
    assert menu["open_now"] is False
    h = make_user(diet="nonveg", city=menu["city"])

    def ids(params):
        return {r["restaurant_id"] for r in
                client.get("/api/restaurants", headers=h, params={"limit": 25, **params}).json()["results"]}

    assert "R013" not in ids({})
    assert "R013" in ids({"include_closed": True, "cuisine": menu["cuisine"]})


def test_menu_hides_unsafe_dishes_by_default(client, make_user):
    h = make_user(diet="veg", allergens=["gluten"])
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    assert menu["restaurant_id"] == "R001" and menu["hidden_unsafe_dishes"] > 0
    assert all(d["veg_type"] == "veg" and "gluten" not in d["allergens"] for d in menu["dishes"])
    full = client.get("/api/restaurants/R001/menu", headers=h, params={"show_all": True}).json()
    assert len(full["dishes"]) == 25
    assert any("unsafe_for_user" in d for d in full["dishes"])


def test_unknown_restaurant_404(client, make_user):
    assert client.get("/api/restaurants/R999/menu", headers=make_user()).status_code == 404


def test_unknown_city_is_an_error_not_empty_results(client, make_user):
    r = client.get("/api/restaurants", headers=make_user(), params={"city": "Gotham"})
    assert r.status_code == 400 and r.json()["error"] == "UNKNOWN_CITY"
    # aliases still work
    ok = client.get("/api/restaurants", headers=make_user(), params={"city": "bangalore"})
    assert ok.status_code == 200 and ok.json()["results"]
