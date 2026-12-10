from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    Conversation,
    Customer,
    Delivery,
    Merchant,
    Message,
    Offer,
    Order,
    OrderItem,
    Outbox,
    Product,
    StockLock,
)

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def format_hour(hour: int) -> str:
    h = hour % 24
    suffix = "AM" if h < 12 else "PM"
    display = h % 12
    if display == 0:
        display = 12
    return f"{display} {suffix}"


def build_slow_hours_label(slow_days_csv: str, start_hour: int, end_hour: int) -> str:
    days = sorted({int(d.strip()) for d in slow_days_csv.split(",") if d.strip().isdigit()})
    if not days:
        days_label = "No slow days"
    elif days == list(range(days[0], days[-1] + 1)) and len(days) >= 2:
        days_label = f"{DAY_NAMES[days[0]]} to {DAY_NAMES[days[-1]]}"
    else:
        days_label = ", ".join(DAY_NAMES[d] for d in days if 0 <= d <= 6)
    return f"{days_label}, {format_hour(start_hour)} to {format_hour(end_hour)}"


def format_offer_validity(merchant: Merchant, valid_until: datetime) -> str:
    return f"Valid {merchant.slow_hours}, until {valid_until.strftime('%d %b %Y')}"


def get_merchant(db: Session) -> Merchant:
    merchant = db.query(Merchant).first()
    if merchant is None:
        raise ValueError("Merchant settings not initialized.")
    return merchant


def release_expired_locks(db: Session, now: Optional[datetime] = None) -> int:
    current = now or datetime.now()
    expired = (
        db.query(StockLock)
        .filter(StockLock.active.is_(True), StockLock.expires_at <= current)
        .all()
    )
    if not expired:
        return 0

    for lock in expired:
        product = db.get(Product, lock.product_id)
        if product is not None:
            product.reserved = max(0, product.reserved - lock.qty)
        lock.active = False
        conv = db.get(Conversation, lock.conversation_id)
        if conv is not None and conv.lock_id == lock.id:
            conv.lock_id = None
    db.commit()
    return len(expired)


def available_stock_for_conversation(product: Product, active_conv_lock: Optional[StockLock] = None) -> int:
    own_reserved = active_conv_lock.qty if (active_conv_lock and active_conv_lock.active and active_conv_lock.product_id == product.id) else 0
    return max(0, product.stock - max(0, product.reserved - own_reserved))


def compute_analytics(db: Session) -> dict:
    release_expired_locks(db)
    now = datetime.now()
    paid_statuses = ("paid", "delivered")

    paid_orders = db.query(Order).filter(Order.status.in_(paid_statuses)).all()
    non_cancelled_count = db.query(func.count(Order.id)).filter(Order.status != "cancelled").scalar() or 0

    total_revenue = round(sum(o.total for o in paid_orders), 2)
    paid_count = len(paid_orders)
    average_order_value = round(total_revenue / paid_count, 2) if paid_count > 0 else 0.0
    ai_recovered_revenue = round(sum(o.total for o in paid_orders if o.source == "ai_agent"), 2)
    retention_revenue = round(sum(o.total for o in paid_orders if o.source == "retention_offer"), 2)

    customer_paid_counts = {}
    for o in paid_orders:
        customer_paid_counts[o.customer_id] = customer_paid_counts.get(o.customer_id, 0) + 1
    repeat_customers = sum(1 for cnt in customer_paid_counts.values() if cnt > 1)

    all_offers = db.query(Offer).all()
    fees_paid = round(sum(of.fee_amount for of in all_offers), 2)
    fees_reinvested = round(sum(of.reward for of in all_offers if of.status in ("sent", "redeemed")), 2)

    # 14-day daily revenue (oldest -> today)
    start_date = (now - timedelta(days=13)).date()
    day_totals = {(start_date + timedelta(days=i)): 0.0 for i in range(14)}
    for o in paid_orders:
        d = o.created_at.date()
        if d in day_totals:
            day_totals[d] = round(day_totals[d] + o.total, 2)

    daily_revenue = [
        {"date": d.isoformat(), "label": d.strftime("%d %b"), "revenue": day_totals[d]}
        for d in sorted(day_totals.keys())
    ]

    # Revenue by source/channel
    source_totals = {"ai_agent": 0.0, "counter": 0.0, "retention_offer": 0.0}
    for o in paid_orders:
        if o.source in source_totals:
            source_totals[o.source] = round(source_totals[o.source] + o.total, 2)

    revenue_by_channel = [
        {"key": "ai_agent", "label": "Online (AI Agent)", "revenue": source_totals["ai_agent"]},
        {"key": "counter", "label": "Counter", "revenue": source_totals["counter"]},
        {"key": "retention_offer", "label": "Retention Offer", "revenue": source_totals["retention_offer"]},
    ]

    # Top 5 products by paid/delivered order item revenue
    paid_order_ids = [o.id for o in paid_orders]
    top_products = []
    if paid_order_ids:
        rows = (
            db.query(
                OrderItem.product_name,
                func.sum(OrderItem.qty).label("units"),
                func.sum(OrderItem.line_total).label("revenue"),
            )
            .filter(OrderItem.order_id.in_(paid_order_ids))
            .group_by(OrderItem.product_name)
            .order_by(func.sum(OrderItem.line_total).desc())
            .limit(5)
            .all()
        )
        top_products = [
            {"name": r.product_name, "units": int(r.units or 0), "revenue": round(float(r.revenue or 0.0), 2)}
            for r in rows
        ]

    recent_order_rows = db.query(Order).order_by(Order.created_at.desc(), Order.id.desc()).limit(8).all()
    recent_orders = [
        {
            "id": o.id,
            "customer_name": o.customer.name if o.customer else "Walk-in",
            "channel": o.channel,
            "source": o.source,
            "status": o.status,
            "total": round(o.total, 2),
            "discount": round(o.discount, 2),
            "is_simulated": o.is_simulated,
            "created_at": o.created_at.isoformat(),
        }
        for o in recent_order_rows
    ]

    return {
        "total_revenue": total_revenue,
        "total_orders": int(non_cancelled_count),
        "paid_orders_count": paid_count,
        "average_order_value": average_order_value,
        "ai_recovered_revenue": ai_recovered_revenue,
        "retention_revenue": retention_revenue,
        "repeat_customers": repeat_customers,
        "fees_paid": fees_paid,
        "fees_reinvested": fees_reinvested,
        "daily_revenue": daily_revenue,
        "revenue_by_channel": revenue_by_channel,
        "top_products": top_products,
        "recent_orders": recent_orders,
    }


def simulate_payment(db: Session, order_id: int, outcome: str) -> dict:
    release_expired_locks(db)
    order = db.get(Order, order_id)
    if order is None:
        raise ValueError("Order not found.")
    if order.status != "pending_payment":
        raise ValueError(f"Order #{order.id} cannot be paid because its status is '{order.status}'.")

    conv = db.query(Conversation).filter(Conversation.order_id == order.id).first()
    now = datetime.now()

    if outcome == "failure":
        if conv is not None:
            db.add(Message(
                conversation_id=conv.id,
                sender="system",
                text=f"SIMULATED payment failed for Order #{order.id}. You can retry at /pay/{order.id}.",
                created_at=now,
            ))
        db.commit()
        return {"status": "failed", "order_id": order.id, "order_status": order.status, "is_simulated": True}

    if outcome != "success":
        raise ValueError("Outcome must be 'success' or 'failure'.")

    # Convert active lock and reduce stock atomically
    conv_lock = db.get(StockLock, conv.lock_id) if (conv and conv.lock_id) else None

    for item in order.items:
        if item.product_id is None:
            continue
        product = db.get(Product, item.product_id)
        if product is None:
            continue
        avail = available_stock_for_conversation(product, conv_lock)
        if avail < item.qty:
            raise ValueError(f"Insufficient stock for {product.name}. Only {avail} left.")

    for item in order.items:
        if item.product_id is None:
            continue
        product = db.get(Product, item.product_id)
        if product is None:
            continue
        if conv_lock and conv_lock.active and conv_lock.product_id == product.id:
            release_qty = min(conv_lock.qty, product.reserved)
            product.reserved = max(0, product.reserved - release_qty)
            conv_lock.active = False
            if conv:
                conv.lock_id = None
        product.stock = max(0, product.stock - item.qty)

    order.status = "paid"
    order.is_simulated = True
    customer = db.get(Customer, order.customer_id)
    if customer is not None:
        customer.last_visit = now

    eta_str = (now + timedelta(days=1)).strftime("%d %b %Y, 2:00 PM")
    delivery = db.query(Delivery).filter(Delivery.order_id == order.id).first()
    if delivery is None:
        delivery = Delivery(
            order_id=order.id,
            partner="Demo Courier",
            eta=eta_str,
            status="booked",
            created_at=now,
        )
        db.add(delivery)

    if conv is not None:
        db.add(Message(
            conversation_id=conv.id,
            sender="system",
            text=f"SIMULATED payment succeeded for Order #{order.id}. Delivery booked via Demo Courier (ETA: {eta_str}).",
            created_at=now,
        ))
        conv.updated_at = now

    db.commit()
    db.refresh(order)
    return {
        "status": "paid",
        "order_id": order.id,
        "order_status": order.status,
        "is_simulated": True,
        "delivery": {"partner": delivery.partner, "eta": delivery.eta, "status": delivery.status},
    }


def cancel_order(db: Session, order_id: int) -> Order:
    release_expired_locks(db)
    order = db.get(Order, order_id)
    if order is None:
        raise ValueError("Order not found.")
    if order.status == "cancelled":
        raise ValueError("Order is already cancelled.")

    if order.status in ("paid", "delivered"):
        for item in order.items:
            if item.product_id:
                product = db.get(Product, item.product_id)
                if product is not None:
                    product.stock += item.qty
    elif order.status == "pending_payment":
        conv = db.query(Conversation).filter(Conversation.order_id == order.id).first()
        if conv and conv.lock_id:
            lock = db.get(StockLock, conv.lock_id)
            if lock and lock.active:
                product = db.get(Product, lock.product_id)
                if product is not None:
                    product.reserved = max(0, product.reserved - lock.qty)
                lock.active = False
            conv.lock_id = None

    order.status = "cancelled"
    db.commit()
    db.refresh(order)
    return order


def record_counter_payment(
    db: Session,
    customer_id: int,
    amount: float,
    items_description: str = "Counter Purchase",
    product_id: Optional[int] = None,
    qty: int = 1,
) -> dict:
    release_expired_locks(db)
    merchant = get_merchant(db)
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Customer not found.")
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")

    now = datetime.now()
    order = Order(
        customer_id=customer.id,
        channel="counter",
        source="counter",
        status="paid",
        total=round(amount, 2),
        discount=0.0,
        is_simulated=True,
        created_at=now,
    )
    db.add(order)
    db.flush()

    item_name = items_description.strip() or "Counter Purchase"
    if product_id:
        prod = db.get(Product, product_id)
        if prod is not None:
            if prod.stock - prod.reserved < qty:
                raise ValueError(f"Insufficient available stock for {prod.name}.")
            prod.stock = max(0, prod.stock - qty)
            item_name = prod.name

    db.add(OrderItem(
        order_id=order.id,
        product_id=product_id,
        product_name=item_name,
        qty=max(1, qty),
        unit_price=round(amount / max(1, qty), 2),
        line_total=round(amount, 2),
    ))
    customer.last_visit = now

    offer_data = None
    fee_amount = 0.0
    reward_amount = 0.0
    triggered = amount > merchant.payment_threshold

    if triggered:
        fee_amount = round(amount * (merchant.fee_rate / 100.0), 2)
        reward_amount = round(min(fee_amount * 10.0, fee_amount * 10.0), 2)
        valid_until = now + timedelta(days=14)
        offer = Offer(
            customer_id=customer.id,
            trigger_order_id=order.id,
            reward=reward_amount,
            fee_amount=fee_amount,
            status="draft",
            valid_until=valid_until,
            created_at=now,
        )
        db.add(offer)
        db.flush()
        offer_data = {
            "id": offer.id,
            "customer_id": offer.customer_id,
            "customer_name": customer.name,
            "reward": offer.reward,
            "fee_amount": offer.fee_amount,
            "status": offer.status,
            "valid_until": offer.valid_until.isoformat(),
            "validity_text": format_offer_validity(merchant, offer.valid_until),
        }

    db.commit()
    return {
        "order_id": order.id,
        "amount": order.total,
        "threshold": merchant.payment_threshold,
        "fee_rate": merchant.fee_rate,
        "fee_amount": fee_amount,
        "reward_cap_multiplier": 10,
        "reward": reward_amount,
        "triggered_offer": triggered,
        "offer": offer_data,
        "is_simulated": True,
    }


def approve_offer(db: Session, offer_id: int) -> dict:
    merchant = get_merchant(db)
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise ValueError("Offer not found.")
    if offer.status != "draft":
        raise ValueError(f"Only draft offers can be approved (current status: {offer.status}).")

    customer = db.get(Customer, offer.customer_id)
    now = datetime.now()
    offer.status = "sent"
    validity = format_offer_validity(merchant, offer.valid_until)
    msg_text = (
        f"Hi {customer.name}, thanks for visiting {merchant.name}! "
        f"Here is a comeback reward of {merchant.currency_symbol}{offer.reward:,.2f} off your next bill. "
        f"{validity}."
    )
    outbox = Outbox(customer_id=customer.id, channel="Demo Chat", text=msg_text, created_at=now)
    db.add(outbox)
    db.commit()
    db.refresh(offer)
    return {
        "id": offer.id,
        "status": offer.status,
        "outbox_message": msg_text,
        "validity_text": validity,
    }


def reject_offer(db: Session, offer_id: int) -> dict:
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise ValueError("Offer not found.")
    if offer.status != "draft":
        raise ValueError(f"Only draft offers can be rejected (current status: {offer.status}).")
    offer.status = "rejected"
    db.commit()
    return {"id": offer.id, "status": offer.status}


def create_winback_offer(db: Session, customer_id: int) -> dict:
    merchant = get_merchant(db)
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Customer not found.")

    now = datetime.now()
    base_reward = round(max(50.0, merchant.payment_threshold * (merchant.fee_rate / 100.0) * 10.0), 2)
    valid_until = now + timedelta(days=14)
    offer = Offer(
        customer_id=customer.id,
        trigger_order_id=None,
        reward=base_reward,
        fee_amount=0.0,
        status="draft",
        valid_until=valid_until,
        created_at=now,
    )
    db.add(offer)
    db.commit()
    db.refresh(offer)
    return {
        "id": offer.id,
        "customer_id": customer.id,
        "customer_name": customer.name,
        "reward": offer.reward,
        "status": offer.status,
        "valid_until": offer.valid_until.isoformat(),
        "validity_text": format_offer_validity(merchant, offer.valid_until),
    }


def redeem_offer(db: Session, offer_id: int, bill_amount: float, redeem_time: Optional[datetime] = None) -> dict:
    merchant = get_merchant(db)
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise ValueError("Offer not found.")
    if offer.status != "sent":
        raise ValueError(f"Offer #{offer.id} cannot be redeemed (status: {offer.status}).")
    if bill_amount <= 0:
        raise ValueError("Bill amount must be greater than zero.")

    check_time = redeem_time or datetime.now()
    if check_time > offer.valid_until:
        offer.status = "expired"
        db.commit()
        raise ValueError(f"Offer expired on {offer.valid_until.strftime('%d %b %Y, %I:%M %p')}.")

    allowed_days = {int(d.strip()) for d in merchant.slow_days.split(",") if d.strip().isdigit()}
    in_slow_day = check_time.weekday() in allowed_days
    in_slow_hour = merchant.slow_start_hour <= check_time.hour < merchant.slow_end_hour

    if not (in_slow_day and in_slow_hour):
        raise ValueError(f"Redemption rejected: outside slow hours ({merchant.slow_hours}).")

    applied_discount = round(min(offer.reward, bill_amount), 2)
    net_total = round(max(0.0, bill_amount - applied_discount), 2)

    offer.status = "redeemed"
    customer = db.get(Customer, offer.customer_id)
    order = Order(
        customer_id=offer.customer_id,
        channel="counter",
        source="retention_offer",
        status="paid",
        total=net_total,
        discount=applied_discount,
        is_simulated=True,
        created_at=check_time,
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(
        order_id=order.id,
        product_id=None,
        product_name=f"Retention Offer #{offer.id} Counter Bill",
        qty=1,
        unit_price=bill_amount,
        line_total=net_total,
    ))
    if customer is not None and check_time > customer.last_visit:
        customer.last_visit = check_time

    db.commit()
    return {
        "status": "redeemed",
        "offer_id": offer.id,
        "order_id": order.id,
        "bill_amount": round(bill_amount, 2),
        "discount": applied_discount,
        "net_total": net_total,
        "is_simulated": True,
    }
