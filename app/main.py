from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent import handle_chat_message
from app.db import Base, SessionLocal, engine, get_db
from app.models import Conversation, Customer, Message, Offer, Order, Outbox, Product, StockLock
from app.seed import seed_database
from app.services import (
    approve_offer,
    build_slow_hours_label,
    cancel_order,
    compute_analytics,
    create_winback_offer,
    format_offer_validity,
    get_merchant,
    record_counter_payment,
    redeem_offer,
    reject_offer,
    release_expired_locks,
    simulate_payment,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db, force=False)
    finally:
        db.close()
    yield


app = FastAPI(title="Retail Revenue Copilot", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Request Schemas ---
class ProductCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    description: str = Field(..., min_length=2)
    category: str = Field(..., min_length=2, max_length=80)
    price: float = Field(..., gt=0)
    cost: float = Field(..., ge=0)
    min_price: float = Field(..., gt=0)
    stock: int = Field(..., ge=0)
    aliases: str = ""


class StockUpdate(BaseModel):
    stock: int = Field(..., ge=0)


class ChatStart(BaseModel):
    customer_id: int


class ChatMessageIn(BaseModel):
    conversation_id: int
    message: str = Field(..., min_length=1)


class PaymentSimulateIn(BaseModel):
    outcome: str


class CounterPaymentIn(BaseModel):
    customer_id: int
    amount: float = Field(..., gt=0)
    items: str = "Counter Purchase"
    product_id: Optional[int] = None
    qty: int = Field(1, ge=1)


class WinbackIn(BaseModel):
    customer_id: int


class RedeemIn(BaseModel):
    bill_amount: float = Field(..., gt=0)
    redeem_time: Optional[str] = None


class SettingsUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    address: str = Field(..., min_length=2, max_length=255)
    slow_days: str = Field(..., min_length=1)
    slow_start_hour: int = Field(..., ge=0, le=23)
    slow_end_hour: int = Field(..., ge=1, le=24)
    max_discount_percent: float = Field(..., ge=0, le=50)
    payment_threshold: float = Field(..., ge=0)
    fee_rate: float = Field(..., ge=0, le=10)
    currency_symbol: str = Field(..., min_length=1, max_length=12)
    currency_code: str = Field(..., min_length=2, max_length=12)
    locale: str = Field(..., min_length=2, max_length=24)


def serialize_merchant(m) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "address": m.address,
        "slow_hours": m.slow_hours,
        "slow_days": m.slow_days,
        "slow_start_hour": m.slow_start_hour,
        "slow_end_hour": m.slow_end_hour,
        "max_discount_percent": m.max_discount_percent,
        "payment_threshold": m.payment_threshold,
        "fee_rate": m.fee_rate,
        "currency_symbol": m.currency_symbol,
        "currency_code": m.currency_code,
        "locale": m.locale,
    }


def serialize_conversation(db: Session, conv: Conversation) -> dict:
    lock_info = None
    if conv.lock_id:
        lock = db.get(StockLock, conv.lock_id)
        if lock and lock.active:
            rem = max(0, int((lock.expires_at - datetime.now()).total_seconds()))
            lock_info = {
                "id": lock.id,
                "product_id": lock.product_id,
                "qty": lock.qty,
                "expires_at": lock.expires_at.isoformat(),
                "remaining_seconds": rem,
            }

    order_info = None
    if conv.order_id:
        ord_obj = db.get(Order, conv.order_id)
        if ord_obj:
            order_info = {
                "id": ord_obj.id,
                "status": ord_obj.status,
                "total": ord_obj.total,
                "is_simulated": ord_obj.is_simulated,
                "pay_url": f"/pay/{ord_obj.id}",
            }

    return {
        "id": conv.id,
        "customer_id": conv.customer_id,
        "customer_name": conv.customer.name if conv.customer else "Guest",
        "title": conv.title,
        "state": conv.state,
        "product_id": conv.product_id,
        "product_name": conv.product.name if conv.product else None,
        "qty": conv.qty,
        "quoted_price": conv.quoted_price,
        "discount_step": conv.discount_step,
        "lang": conv.lang,
        "is_sample": conv.is_sample,
        "lock": lock_info,
        "order": order_info,
        "order_id": conv.order_id,
        "updated_at": conv.updated_at.isoformat(),
        "messages": [
            {
                "id": m.id,
                "sender": m.sender,
                "text": m.text,
                "created_at": m.created_at.isoformat(),
            }
            for m in conv.messages
        ],
    }


# --- Page Routes ---
@app.get("/")
@app.get("/products")
@app.get("/orders")
@app.get("/customers")
@app.get("/chat")
@app.get("/retention")
@app.get("/settings")
def serve_app():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/pay/{order_id}")
def serve_pay_page(order_id: int):
    return FileResponse(STATIC_DIR / "pay.html")


# --- API Routes ---
@app.get("/api/dashboard")
def api_dashboard(db: Session = Depends(get_db)):
    merchant = get_merchant(db)
    analytics = compute_analytics(db)
    return {"merchant": serialize_merchant(merchant), "analytics": analytics}


@app.get("/api/products")
def api_products(db: Session = Depends(get_db)):
    release_expired_locks(db)
    products = db.query(Product).order_by(Product.id.asc()).all()
    return {
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "category": p.category,
                "price": p.price,
                "cost": p.cost,
                "min_price": p.min_price,
                "stock": p.stock,
                "reserved": p.reserved,
                "available": max(0, p.stock - p.reserved),
                "aliases": p.aliases,
            }
            for p in products
        ]
    }


@app.post("/api/products", status_code=201)
def api_create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    if payload.min_price > payload.price:
        raise HTTPException(status_code=400, detail="Minimum price cannot exceed selling price.")
    existing = db.query(Product).filter(Product.name.ilike(payload.name.strip())).first()
    if existing:
        raise HTTPException(status_code=400, detail="A product with this name already exists.")

    product = Product(
        name=payload.name.strip(),
        description=payload.description.strip(),
        category=payload.category.strip(),
        price=round(payload.price, 2),
        cost=round(payload.cost, 2),
        min_price=round(payload.min_price, 2),
        stock=payload.stock,
        reserved=0,
        aliases=payload.aliases.strip(),
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return {
        "product": {
            "id": product.id,
            "name": product.name,
            "description": product.description,
            "category": product.category,
            "price": product.price,
            "cost": product.cost,
            "min_price": product.min_price,
            "stock": product.stock,
            "reserved": product.reserved,
            "available": product.stock,
            "aliases": product.aliases,
        }
    }


@app.patch("/api/products/{product_id}/stock")
def api_update_stock(product_id: int, payload: StockUpdate, db: Session = Depends(get_db)):
    release_expired_locks(db)
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    if payload.stock < product.reserved:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot set stock below currently reserved quantity ({product.reserved}).",
        )
    product.stock = payload.stock
    db.commit()
    db.refresh(product)
    return {
        "id": product.id,
        "stock": product.stock,
        "reserved": product.reserved,
        "available": max(0, product.stock - product.reserved),
    }


@app.get("/api/orders")
def api_orders(
    status: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(Order)
    if status and status != "all":
        q = q.filter(Order.status == status)
    if source and source != "all":
        q = q.filter(Order.source == source)
    orders = q.order_by(Order.created_at.desc(), Order.id.desc()).all()
    return {
        "orders": [
            {
                "id": o.id,
                "customer_id": o.customer_id,
                "customer_name": o.customer.name if o.customer else "Walk-in",
                "customer_phone": o.customer.phone if o.customer else "",
                "channel": o.channel,
                "source": o.source,
                "status": o.status,
                "total": o.total,
                "discount": o.discount,
                "is_simulated": o.is_simulated,
                "created_at": o.created_at.isoformat(),
                "items": [
                    {
                        "id": it.id,
                        "product_id": it.product_id,
                        "product_name": it.product_name,
                        "qty": it.qty,
                        "unit_price": it.unit_price,
                        "line_total": it.line_total,
                    }
                    for it in o.items
                ],
                "delivery": {
                    "partner": o.delivery.partner,
                    "eta": o.delivery.eta,
                    "status": o.delivery.status,
                }
                if o.delivery
                else None,
            }
            for o in orders
        ]
    }


@app.post("/api/orders/{order_id}/cancel")
def api_cancel_order(order_id: int, db: Session = Depends(get_db)):
    try:
        order = cancel_order(db, order_id)
        return {"id": order.id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/customers")
def api_customers(db: Session = Depends(get_db)):
    now = datetime.now()
    cutoff = now - timedelta(days=30)
    customers = db.query(Customer).order_by(Customer.id.asc()).all()
    orders = db.query(Order).all()

    stats = {}
    for o in orders:
        st = stats.setdefault(o.customer_id, {"spend": 0.0, "visits": 0, "paid_orders": 0})
        if o.status != "cancelled":
            st["visits"] += 1
        if o.status in ("paid", "delivered"):
            st["spend"] = round(st["spend"] + o.total, 2)
            st["paid_orders"] += 1

    result = []
    for c in customers:
        st = stats.get(c.id, {"spend": 0.0, "visits": 0, "paid_orders": 0})
        result.append({
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "last_visit": c.last_visit.isoformat(),
            "spend": st["spend"],
            "visits": st["visits"],
            "paid_orders": st["paid_orders"],
            "is_repeat": st["paid_orders"] > 1,
            "is_inactive": c.last_visit <= cutoff,
            "days_since_visit": max(0, (now - c.last_visit).days),
        })
    return {"customers": result}


@app.get("/api/customers/inactive")
def api_inactive_customers(db: Session = Depends(get_db)):
    now = datetime.now()
    cutoff = now - timedelta(days=30)
    customers = (
        db.query(Customer)
        .filter(Customer.last_visit <= cutoff)
        .order_by(Customer.last_visit.asc())
        .all()
    )
    return {
        "customers": [
            {
                "id": c.id,
                "name": c.name,
                "phone": c.phone,
                "last_visit": c.last_visit.isoformat(),
                "days_inactive": max(0, (now - c.last_visit).days),
            }
            for c in customers
        ]
    }


@app.get("/api/chat/conversations")
def api_chat_conversations(db: Session = Depends(get_db)):
    release_expired_locks(db)
    convs = db.query(Conversation).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).all()
    return {"conversations": [serialize_conversation(db, c) for c in convs]}


@app.post("/api/chat/start", status_code=201)
def api_chat_start(payload: ChatStart, db: Session = Depends(get_db)):
    release_expired_locks(db)
    customer = db.get(Customer, payload.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    merchant = get_merchant(db)
    now = datetime.now()
    conv = Conversation(
        customer_id=customer.id,
        title=f"Chat with {customer.name}",
        state="INITIAL",
        lang="en",
        reply_counter=0,
        is_sample=False,
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.flush()
    db.add(Message(
        conversation_id=conv.id,
        sender="agent",
        text=f"Welcome to {merchant.name}, {customer.name}! Which mobile accessory can I help you find today?",
        created_at=now,
    ))
    db.commit()
    db.refresh(conv)
    return {"conversation": serialize_conversation(db, conv)}


@app.get("/api/chat/{conversation_id}")
def api_chat_detail(conversation_id: int, db: Session = Depends(get_db)):
    release_expired_locks(db)
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"conversation": serialize_conversation(db, conv)}


@app.post("/api/chat/message")
def api_chat_message(payload: ChatMessageIn, db: Session = Depends(get_db)):
    try:
        result = handle_chat_message(db, payload.conversation_id, payload.message)
        conv = db.get(Conversation, payload.conversation_id)
        return {
            "reply": result["reply"],
            "state": result["state"],
            "order_id": result["order_id"],
            "conversation": serialize_conversation(db, conv),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/payments/{order_id}")
def api_get_payment(order_id: int, db: Session = Depends(get_db)):
    release_expired_locks(db)
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    merchant = get_merchant(db)
    return {
        "merchant": serialize_merchant(merchant),
        "order": {
            "id": order.id,
            "customer_name": order.customer.name if order.customer else "Guest",
            "customer_phone": order.customer.phone if order.customer else "",
            "channel": order.channel,
            "source": order.source,
            "status": order.status,
            "total": order.total,
            "discount": order.discount,
            "is_simulated": True,
            "gateway": "Demo Pay (SIMULATED)",
            "created_at": order.created_at.isoformat(),
            "items": [
                {
                    "product_name": it.product_name,
                    "qty": it.qty,
                    "unit_price": it.unit_price,
                    "line_total": it.line_total,
                }
                for it in order.items
            ],
            "delivery": {
                "partner": order.delivery.partner,
                "eta": order.delivery.eta,
                "status": order.delivery.status,
            }
            if order.delivery
            else None,
        },
    }


@app.post("/api/payments/{order_id}/simulate")
def api_simulate_payment(order_id: int, payload: PaymentSimulateIn, db: Session = Depends(get_db)):
    try:
        return simulate_payment(db, order_id, payload.outcome)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/counter-payment")
def api_counter_payment(payload: CounterPaymentIn, db: Session = Depends(get_db)):
    try:
        return record_counter_payment(
            db,
            customer_id=payload.customer_id,
            amount=payload.amount,
            items_description=payload.items,
            product_id=payload.product_id,
            qty=payload.qty,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/offers")
def api_offers(db: Session = Depends(get_db)):
    merchant = get_merchant(db)
    now = datetime.now()
    offers = db.query(Offer).order_by(Offer.created_at.desc(), Offer.id.desc()).all()
    return {
        "offers": [
            {
                "id": of.id,
                "customer_id": of.customer_id,
                "customer_name": of.customer.name if of.customer else "Unknown",
                "trigger_order_id": of.trigger_order_id,
                "reward": of.reward,
                "fee_amount": of.fee_amount,
                "status": "expired" if (of.status == "sent" and of.valid_until < now) else of.status,
                "valid_until": of.valid_until.isoformat(),
                "validity_text": format_offer_validity(merchant, of.valid_until),
                "created_at": of.created_at.isoformat(),
            }
            for of in offers
        ]
    }


@app.post("/api/offers/{offer_id}/approve")
def api_approve_offer(offer_id: int, db: Session = Depends(get_db)):
    try:
        return approve_offer(db, offer_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/offers/{offer_id}/reject")
def api_reject_offer(offer_id: int, db: Session = Depends(get_db)):
    try:
        return reject_offer(db, offer_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/offers/winback", status_code=201)
def api_winback_offer(payload: WinbackIn, db: Session = Depends(get_db)):
    try:
        return create_winback_offer(db, payload.customer_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/offers/{offer_id}/redeem")
def api_redeem_offer(offer_id: int, payload: RedeemIn, db: Session = Depends(get_db)):
    parsed_time = None
    if payload.redeem_time:
        try:
            parsed_time = datetime.fromisoformat(payload.redeem_time.replace("Z", ""))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date/time format.")
    try:
        return redeem_offer(db, offer_id, payload.bill_amount, parsed_time)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/outbox")
def api_outbox(db: Session = Depends(get_db)):
    msgs = db.query(Outbox).order_by(Outbox.created_at.desc(), Outbox.id.desc()).limit(30).all()
    return {
        "outbox": [
            {
                "id": m.id,
                "customer_id": m.customer_id,
                "customer_name": m.customer.name if m.customer else "Customer",
                "channel": m.channel,
                "text": m.text,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ]
    }


@app.get("/api/settings")
def api_get_settings(db: Session = Depends(get_db)):
    return {"merchant": serialize_merchant(get_merchant(db))}


@app.put("/api/settings")
def api_update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    if payload.slow_end_hour <= payload.slow_start_hour:
        raise HTTPException(status_code=400, detail="Slow hours end time must be after start time.")
    days = [d.strip() for d in payload.slow_days.split(",") if d.strip().isdigit() and 0 <= int(d.strip()) <= 6]
    if not days:
        raise HTTPException(status_code=400, detail="Select at least one slow day.")

    m = get_merchant(db)
    m.name = payload.name.strip()
    m.address = payload.address.strip()
    m.slow_days = ",".join(sorted(set(days), key=int))
    m.slow_start_hour = payload.slow_start_hour
    m.slow_end_hour = payload.slow_end_hour
    m.slow_hours = build_slow_hours_label(m.slow_days, m.slow_start_hour, m.slow_end_hour)
    m.max_discount_percent = round(payload.max_discount_percent, 2)
    m.payment_threshold = round(payload.payment_threshold, 2)
    m.fee_rate = round(payload.fee_rate, 3)
    m.currency_symbol = payload.currency_symbol.strip()
    m.currency_code = payload.currency_code.strip().upper()
    m.locale = payload.locale.strip()
    db.commit()
    db.refresh(m)
    return {"merchant": serialize_merchant(m)}


@app.post("/api/demo/reset")
def api_demo_reset(db: Session = Depends(get_db)):
    seed_database(db, force=True)
    return {"status": "reset_complete", "merchant": serialize_merchant(get_merchant(db))}


@app.exception_handler(Exception)
def unhandled_exception_handler(_request, _exc):
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred."})
