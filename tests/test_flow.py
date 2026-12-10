import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["DATABASE_URL"] = "sqlite:///./test_retail_copilot.db"

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal, engine
from app.main import app
from app.models import Order, Product, StockLock


@pytest.fixture(scope="module")
def client():
    if os.path.exists("./test_retail_copilot.db"):
        os.remove("./test_retail_copilot.db")
    with TestClient(app) as c:
        yield c
    engine.dispose()
    for path in ["./test_retail_copilot.db", "./test_retail_copilot.db-wal", "./test_retail_copilot.db-shm"]:
        if os.path.exists(path):
            os.remove(path)


def start_chat(client: TestClient, customer_id: int = 1) -> int:
    res = client.post("/api/chat/start", json={"customer_id": customer_id})
    assert res.status_code == 201
    return res.json()["conversation"]["id"]


def send(client: TestClient, conv_id: int, msg: str) -> dict:
    res = client.post("/api/chat/message", json={"conversation_id": conv_id, "message": msg})
    assert res.status_code == 200, res.text
    return res.json()


def test_pages_return_200(client: TestClient):
    for path in ["/", "/products", "/orders", "/customers", "/chat", "/retention", "/settings"]:
        r = client.get(path)
        assert r.status_code == 200, f"{path} failed with {r.status_code}"


def test_product_not_found_and_out_of_stock(client: TestClient):
    cid = start_chat(client)
    r1 = send(client, cid, "do you sell flying carpets?")
    assert r1["state"] == "PRODUCT_SEARCH"
    assert "popular" in r1["reply"].lower() or "available" in r1["reply"].lower()

    # 3-in-1 Multi Braided Cable is seeded with 0 stock
    r2 = send(client, cid, "I want 3-in-1 Multi Braided Cable")
    assert r2["state"] == "PRODUCT_SEARCH"
    assert "out of stock" in r2["reply"].lower() or "khatam" in r2["reply"].lower()


def test_invalid_quantities(client: TestClient):
    cid = start_chat(client)
    r = send(client, cid, "20W Compact Wall Charger")
    assert r["state"] == "PRODUCT_SELECTED"

    for bad in ["0", "-3", "many", "999"]:
        resp = send(client, cid, bad)
        assert resp["state"] == "PRODUCT_SELECTED"
        assert resp["order_id"] is None


def test_discount_below_floor_rejected_and_hinglish(client: TestClient):
    cid = start_chat(client)
    r1 = send(client, cid, "20W Compact Wall Charger chahiye")
    assert r1["state"] == "PRODUCT_SELECTED"

    r2 = send(client, cid, "1")
    assert r2["state"] == "AWAITING_CONFIRMATION"

    r3 = send(client, cid, "50% discount do")
    assert r3["state"] == "NEGOTIATION"
    # Best price for 699 with max 10% (629.10) vs min_price (599) -> 629.10
    assert "629.10" in r3["reply"] or "629" in r3["reply"]


def test_product_change_releases_lock(client: TestClient):
    cid = start_chat(client)
    send(client, cid, "1 Soft Silicone Back Cover")
    prods_before = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_before["Soft Silicone Back Cover"]["reserved"] >= 1

    # Switch to a different product
    r_switch = send(client, cid, "Actually give me 1 Braided Type-C Fast Cable 1.5m")
    assert r_switch["state"] == "AWAITING_CONFIRMATION"

    prods_after = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_after["Soft Silicone Back Cover"]["reserved"] == 0
    assert prods_after["Braided Type-C Fast Cable 1.5m"]["reserved"] >= 1


def test_decline_releases_lock(client: TestClient):
    cid = start_chat(client)
    send(client, cid, "2 Camera Lens Protector Ring")
    prods_mid = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_mid["Camera Lens Protector Ring"]["reserved"] >= 2

    r_dec = send(client, cid, "nahi chahiye")
    assert r_dec["state"] == "INITIAL"
    prods_end = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_end["Camera Lens Protector Ring"]["reserved"] == 0


def test_confirm_creates_single_order_and_payment_drops_stock(client: TestClient):
    prods0 = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    start_stock = prods0["20W Compact Wall Charger"]["stock"]

    cid = start_chat(client)
    send(client, cid, "20W Compact Wall Charger")
    send(client, cid, "2")
    r_disc = send(client, cid, "discount")
    assert r_disc["state"] == "NEGOTIATION"
    # Confirm word in NEGOTIATION moves to AWAITING_CONFIRMATION or must not create order before AWAITING_CONFIRMATION
    r_ok = send(client, cid, "ok")
    assert r_ok["state"] == "AWAITING_CONFIRMATION"
    assert r_ok["order_id"] is None

    r_conf1 = send(client, cid, "confirm")
    assert r_conf1["state"] == "ORDER_CREATED"
    oid = r_conf1["order_id"]
    assert oid is not None

    # Double confirm must NOT create a second order
    r_conf2 = send(client, cid, "confirm")
    assert r_conf2["state"] == "ORDER_CREATED"
    assert r_conf2["order_id"] == oid

    # Simulate payment success
    pay_page = client.get(f"/pay/{oid}")
    assert pay_page.status_code == 200
    pay_res = client.post(f"/api/payments/{oid}/simulate", json={"outcome": "success"})
    assert pay_res.status_code == 200
    assert pay_res.json()["status"] == "paid"

    prods1 = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods1["20W Compact Wall Charger"]["stock"] == start_stock - 2

    # System message posted in chat
    chat_detail = client.get(f"/api/chat/{cid}").json()["conversation"]
    assert any(m["sender"] == "system" and "Demo Courier" in m["text"] for m in chat_detail["messages"])


def test_lock_expiry_releases_stock_on_read(client: TestClient):
    cid = start_chat(client)
    send(client, cid, "2 Matte Anti-Glare Screen Film")
    prods_locked = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_locked["Matte Anti-Glare Screen Film"]["reserved"] >= 2

    # Force lock expiry in DB
    with SessionLocal() as db:
        lock = (
            db.query(StockLock)
            .filter(StockLock.conversation_id == cid, StockLock.active.is_(True))
            .first()
        )
        assert lock is not None
        lock.expires_at = datetime.now() - timedelta(minutes=1)
        db.commit()

    # Reading products releases expired lock
    prods_released = {p["name"]: p for p in client.get("/api/products").json()["products"]}
    assert prods_released["Matte Anti-Glare Screen Film"]["reserved"] == 0


def test_dashboard_totals_equal_manual_sum(client: TestClient):
    dash = client.get("/api/dashboard").json()["analytics"]
    with SessionLocal() as db:
        orders = db.query(Order).all()
        paid = [o for o in orders if o.status in ("paid", "delivered")]
        expected_rev = round(sum(o.total for o in paid), 2)
        expected_orders = sum(1 for o in orders if o.status != "cancelled")
        expected_ai = round(sum(o.total for o in paid if o.source == "ai_agent"), 2)
        expected_ret = round(sum(o.total for o in paid if o.source == "retention_offer"), 2)

    assert dash["total_revenue"] == expected_rev
    assert dash["total_orders"] == expected_orders
    assert dash["ai_recovered_revenue"] == expected_ai
    assert dash["retention_revenue"] == expected_ret


def test_retention_threshold_and_slow_hour_redemption(client: TestClient):
    # Below or equal threshold (1999) -> no offer
    r_low = client.post("/api/counter-payment", json={"customer_id": 1, "amount": 1500, "items": "Case"})
    assert r_low.status_code == 200
    assert r_low.json()["triggered_offer"] is False
    assert r_low.json()["offer"] is None

    # Above threshold -> draft offer created (0.4% of 2500 = 10, reward = 100)
    r_high = client.post("/api/counter-payment", json={"customer_id": 1, "amount": 2500, "items": "Power Bank"})
    assert r_high.status_code == 200
    data_high = r_high.json()
    assert data_high["triggered_offer"] is True
    assert data_high["fee_amount"] == 10.0
    assert data_high["reward"] == 100.0
    offer_id = data_high["offer"]["id"]

    # Approve offer
    r_app = client.post(f"/api/offers/{offer_id}/approve")
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "sent"

    # Find next Monday 10:00 AM (outside Tue-Thu 2-5 PM slow hours)
    now = datetime.now()
    days_to_mon = (0 - now.weekday()) % 7
    if days_to_mon == 0:
        days_to_mon = 7
    outside_dt = (now + timedelta(days=days_to_mon)).replace(hour=10, minute=0, second=0, microsecond=0)
    r_bad_time = client.post(
        f"/api/offers/{offer_id}/redeem",
        json={"bill_amount": 500, "redeem_time": outside_dt.isoformat()},
    )
    assert r_bad_time.status_code == 400
    assert "slow hours" in r_bad_time.json()["detail"].lower()

    # Find next Tuesday 3:00 PM (inside Tue-Thu 2-5 PM slow hours and within 14 days)
    days_to_tue = (1 - now.weekday()) % 7
    if days_to_tue == 0 and now.hour >= 15:
        days_to_tue = 7
    valid_dt = (now + timedelta(days=days_to_tue)).replace(hour=15, minute=0, second=0, microsecond=0)
    r_good_time = client.post(
        f"/api/offers/{offer_id}/redeem",
        json={"bill_amount": 500, "redeem_time": valid_dt.isoformat()},
    )
    assert r_good_time.status_code == 200
    assert r_good_time.json()["status"] == "redeemed"
    assert r_good_time.json()["net_total"] == 400.0


def test_reset_restores_original_counts(client: TestClient):
    r_reset = client.post("/api/demo/reset")
    assert r_reset.status_code == 200

    prods = client.get("/api/products").json()["products"]
    custs = client.get("/api/customers").json()["customers"]
    offers = client.get("/api/offers").json()["offers"]
    convs = client.get("/api/chat/conversations").json()["conversations"]
    orders = client.get("/api/orders").json()["orders"]

    assert len(prods) == 22
    assert len(custs) == 15
    assert len(offers) == 3
    assert len(convs) == 3
    assert 60 <= len(orders) <= 80
