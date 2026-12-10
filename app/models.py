from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from app.db import Base


class Merchant(Base):
    __tablename__ = "merchants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    address = Column(String(255), nullable=False)
    slow_hours = Column(String(120), nullable=False, default="Tue to Thu, 2 PM to 5 PM")
    slow_days = Column(String(32), nullable=False, default="1,2,3")  # 0=Mon..6=Sun
    slow_start_hour = Column(Integer, nullable=False, default=14)
    slow_end_hour = Column(Integer, nullable=False, default=17)
    max_discount_percent = Column(Float, nullable=False, default=10.0)
    payment_threshold = Column(Float, nullable=False, default=1999.0)
    fee_rate = Column(Float, nullable=False, default=0.4)
    currency_symbol = Column(String(12), nullable=False, default="₹")
    currency_code = Column(String(12), nullable=False, default="INR")
    locale = Column(String(24), nullable=False, default="en-IN")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(140), nullable=False, unique=True)
    description = Column(Text, nullable=False)
    category = Column(String(80), nullable=False)
    price = Column(Float, nullable=False)
    cost = Column(Float, nullable=False)
    min_price = Column(Float, nullable=False)
    stock = Column(Integer, nullable=False, default=0)
    reserved = Column(Integer, nullable=False, default=0)
    aliases = Column(Text, nullable=False, default="")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    phone = Column(String(32), nullable=False, unique=True)
    last_visit = Column(DateTime, nullable=False, default=datetime.now)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    channel = Column(String(24), nullable=False)  # online | counter
    source = Column(String(32), nullable=False)  # ai_agent | counter | retention_offer
    status = Column(String(32), nullable=False, default="pending_payment")  # pending_payment | paid | cancelled | delivered
    total = Column(Float, nullable=False, default=0.0)
    discount = Column(Float, nullable=False, default=0.0)
    is_simulated = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    customer = relationship("Customer")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    delivery = relationship("Delivery", back_populates="order", uselist=False, cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    product_name = Column(String(140), nullable=False)
    qty = Column(Integer, nullable=False, default=1)
    unit_price = Column(Float, nullable=False)
    line_total = Column(Float, nullable=False)

    order = relationship("Order", back_populates="items")
    product = relationship("Product")


class StockLock(Base):
    __tablename__ = "stock_locks"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    qty = Column(Integer, nullable=False)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    active = Column(Boolean, nullable=False, default=True)

    product = relationship("Product")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    title = Column(String(140), nullable=False, default="New Sales Chat")
    state = Column(String(32), nullable=False, default="INITIAL")
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    qty = Column(Integer, nullable=False, default=1)
    quoted_price = Column(Float, nullable=True)  # unit price quoted
    discount_step = Column(Integer, nullable=False, default=0)
    lock_id = Column(Integer, nullable=True)
    order_id = Column(Integer, nullable=True)
    lang = Column(String(16), nullable=False, default="en")
    reply_counter = Column(Integer, nullable=False, default=0)
    is_sample = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)

    customer = relationship("Customer")
    product = relationship("Product")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    sender = Column(String(16), nullable=False)  # customer | agent | system
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    conversation = relationship("Conversation", back_populates="messages")


class Offer(Base):
    __tablename__ = "offers"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    trigger_order_id = Column(Integer, ForeignKey("orders.id"), nullable=True)
    reward = Column(Float, nullable=False)
    fee_amount = Column(Float, nullable=False, default=0.0)
    status = Column(String(24), nullable=False, default="draft")  # draft | sent | redeemed | expired | rejected
    valid_until = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    customer = relationship("Customer")
    trigger_order = relationship("Order")


class Delivery(Base):
    __tablename__ = "deliveries"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, unique=True)
    partner = Column(String(80), nullable=False, default="Demo Courier")
    eta = Column(String(80), nullable=False)
    status = Column(String(32), nullable=False, default="booked")
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    order = relationship("Order", back_populates="delivery")


class Outbox(Base):
    __tablename__ = "outbox"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    channel = Column(String(40), nullable=False, default="Demo Chat")
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    customer = relationship("Customer")
