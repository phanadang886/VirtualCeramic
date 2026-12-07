import asyncio
from base64 import b64decode
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import store
from app.config import Settings
from app.database import build_engine
from app.models import Base


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'vcraft.sqlite3').as_posix()}"

    async def init_db():
        engine = build_engine(url)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()

    asyncio.run(init_db())
    secret = token_urlsafe(48)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("SECRET_KEY", secret)
    from app.main import create_app

    settings = Settings(database_url=url, secret_key=secret, cookie_secure=False)
    with TestClient(create_app(settings)) as session:
        yield session


@pytest.fixture
def buyer_data():
    return {
        "email": f"buyer-{uuid4().hex}@example.com",
        "password": token_urlsafe(18),
        "name": "Khách thử nghiệm",
        "role": "buyer",
    }


@pytest.fixture
def checkout_data():
    return {
        "items": [
            {"product_id": "binh-men-lam", "variant_id": "gift-box", "quantity": 2}
        ],
        "recipient": "Khách thử nghiệm",
        "phone": "0900000000",
        "address": "12 Đường Gốm, Bát Tràng",
        "shipping_method": "express",
        "payment_method": "cod",
        "discount_code": "menlam10",
    }


def register_buyer(client, buyer_data):
    response = client.post("/api/auth/register", json=buyer_data)
    assert response.status_code == 201
    return response


def test_password_and_session_revocation(client, buyer_data):
    registered = register_buyer(client, buyer_data)
    assert registered.json()["status"] == "active"
    assert "HttpOnly" in registered.headers["set-cookie"]
    assert "SameSite=lax" in registered.headers["set-cookie"]
    assert client.get("/api/auth/me").json()["name"] == buyer_data["name"]
    token = client.cookies.get("access_token")
    assert client.post("/api/auth/logout").status_code == 204
    assert (
        client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 401
    )
    assert client.post("/api/auth/register", json=buyer_data).status_code == 409

    login = {"email": buyer_data["email"], "password": buyer_data["password"]}
    wrong = client.post("/api/auth/login", json={**login, "password": "wrong"})
    assert wrong.status_code == 401
    assert wrong.json()["error"]["details"]["fields"]["password"]
    assert "set-cookie" not in wrong.headers
    assert client.get("/api/auth/me").status_code == 401
    correct = client.post("/api/auth/login", json={**login, "remember": True})
    assert correct.status_code == 200
    assert correct.json()["user"]["name"] == buyer_data["name"]
    assert "Max-Age=3600" in correct.headers["set-cookie"]


def test_registration_roles(client, buyer_data):
    assert (
        client.post(
            "/api/auth/register", json={**buyer_data, "role": "admin"}
        ).status_code
        == 400
    )
    user = {**buyer_data, "role": "artisan"}
    missing = client.post("/api/auth/register", json=user)
    assert "workshop_name" in missing.json()["error"]["details"]["fields"]
    registered = client.post(
        "/api/auth/register", json={**user, "workshop_name": "Xưởng gốm Mẫu"}
    )
    assert registered.status_code == 201
    assert registered.json()["status"] == "pending"
    assert "set-cookie" not in registered.headers
    login = client.post(
        "/api/auth/login", json={"email": user["email"], "password": user["password"]}
    )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "ACCOUNT_PENDING"


def test_login_rate_limit(client, buyer_data):
    register_buyer(client, buyer_data)
    client.post("/api/auth/logout")
    login = {"email": buyer_data["email"], "password": "incorrect"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=login).status_code == 401
    blocked = client.post(
        "/api/auth/login", json={**login, "password": buyer_data["password"]}
    )
    assert blocked.status_code == 429
    assert "set-cookie" not in blocked.headers


def test_server_quote_and_idempotent_cod(client, buyer_data, checkout_data):
    assert client.get("/api/store/catalog").status_code == 200
    assert (
        client.post("/api/store/checkout/quote", json=checkout_data).status_code == 401
    )
    register_buyer(client, buyer_data)
    invalid = client.post(
        "/api/store/checkout/quote", json={**checkout_data, "discount_code": "INVALID"}
    )
    assert invalid.status_code == 400
    assert "discount_code" in invalid.json()["error"]["details"]["fields"]
    quote = client.post("/api/store/checkout/quote", json=checkout_data).json()
    assert quote["subtotal"] == 1_440_000
    assert quote["shipping_fee"] == 45_000
    assert quote["discount"] == 100_000
    assert quote["total"] == 1_385_000

    request = {**checkout_data, "request_id": str(uuid4()), "expected_total": 1}
    assert client.post("/api/store/checkouts", json=request).status_code == 409
    request["expected_total"] = quote["total"]
    result = client.post("/api/store/checkouts", json=request)
    assert result.status_code == 201
    assert result.json()["status"] == "confirmed"
    assert result.json()["payment_status"] == "awaiting_cod"
    assert client.post("/api/store/checkouts", json=request).json() == result.json()
    assert (
        client.post(
            "/api/store/checkouts", json={**request, "recipient": "Tên khác"}
        ).status_code
        == 409
    )


@pytest.mark.parametrize("method", ["bank_qr", "card", "wallet"])
def test_prepaid_requires_correct_code(client, buyer_data, checkout_data, method):
    register_buyer(client, buyer_data)
    request = {
        **checkout_data,
        "payment_method": method,
        "request_id": str(uuid4()),
        "expected_total": 1_385_000,
    }
    created = client.post("/api/store/checkouts", json=request)
    assert created.status_code == 201
    order = created.json()
    assert order["status"] == "awaiting_verification"
    if method == "bank_qr":
        png = b64decode(order["qr_image"].split(",", 1)[1])
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
    else:
        assert "qr_image" not in order
    path = f"/api/store/checkouts/{order['id']}/confirm"
    code = order["demo_code"]
    wrong = "000000" if code != "000000" else "000001"
    assert (
        client.post(path, json={"code": wrong}).json()["error"]["code"]
        == "INVALID_CODE"
    )
    confirmed = client.post(path, json={"code": code})
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["payment_status"] == "demo_paid"
    assert client.post(path, json={"code": code}).json() == confirmed.json()


def test_code_limit_expiry_and_order_ownership(
    client, buyer_data, checkout_data, monkeypatch
):
    register_buyer(client, buyer_data)
    request = {
        **checkout_data,
        "payment_method": "card",
        "request_id": str(uuid4()),
        "expected_total": 1_385_000,
    }
    order = client.post("/api/store/checkouts", json=request).json()
    path = f"/api/store/checkouts/{order['id']}/confirm"
    wrong = "000000" if order["demo_code"] != "000000" else "000001"
    for _ in range(5):
        assert client.post(path, json={"code": wrong}).status_code == 400
    assert client.post(path, json={"code": order["demo_code"]}).status_code == 429

    another = client.post(
        "/api/store/checkouts", json={**request, "request_id": str(uuid4())}
    ).json()
    another_path = f"/api/store/checkouts/{another['id']}/confirm"
    future = store.time() + store.CODE_LIFETIME + 1
    monkeypatch.setattr(store, "time", lambda: future)
    assert (
        client.post(another_path, json={"code": another["demo_code"]}).status_code
        == 410
    )
    client.post("/api/auth/logout")
    register_buyer(client, {**buyer_data, "email": "other-shopper@example.com"})
    assert (
        client.post(another_path, json={"code": another["demo_code"]}).status_code
        == 404
    )
