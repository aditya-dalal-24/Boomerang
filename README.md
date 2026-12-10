# Retail Revenue Copilot

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-1d4ed8?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-0284c7?style=flat-square)
![SQLite](https://img.shields.io/badge/Database-SQLite-334155?style=flat-square)
![Offline Demo](https://img.shields.io/badge/Runtime-100%25%20Offline-15803d?style=flat-square)
![Tests](https://img.shields.io/badge/Pytest-11%20Passed-16a34a?style=flat-square)

**Retail Revenue Copilot** is a local, zero-cost-API prototype for small retail merchants that combines two revenue-recovery engines in a single workspace:

1. **Online Sales Agent**: A deterministic English & Hinglish chat assistant (`difflib` + keyword/state machine) that answers product inquiries, checks available stock, negotiates discounts within merchant floor rules, locks inventory for **15 minutes**, creates a simulated checkout link (`/pay/{order_id}`), and schedules a simulated delivery.
2. **Slow-Hour Retention Engine**: Captures payment processing fees (default `0.4%`) on counter bills above a configurable threshold (default `₹1,999`), converts them into comeback rewards (capped at `10x` the fee) valid strictly during slow hours (default `Tue to Thu, 2 PM to 5 PM` for 14 days), queues one-click approved messages to **Demo Chat**, generates win-back offers for 30+ day inactive customers, and validates redemptions.

> **Simulation Notice:** All payments (**Demo Pay**), customer messages (**Demo Chat**), and deliveries (**Demo Courier**) are locally simulated and clearly tagged `SIMULATED` in both the database and UI. No external APIs or real funds are used.

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Browser UI (HTML / CSS / Vanilla JS + SVG Charts)"] -->|REST & HTML| API["FastAPI Server (app/main.py)"]
    API --> AGENT["Rule-Based Sales Agent (app/agent.py)"]
    API --> RET["Retention & Analytics Services (app/services.py)"]
    API --> SEED["Deterministic Seeder (app/seed.py)"]
    AGENT --> DB[("SQLite Database (retail_copilot.db)")]
    RET --> DB
    SEED --> DB
```

---

## Core Workflows

### 1. Online Sales Agent State Machine

```mermaid
stateDiagram-v2
    [*] --> INITIAL
    INITIAL --> PRODUCT_SEARCH : Greeting or item not found
    INITIAL --> PRODUCT_SELECTED : Product matched in stock
    PRODUCT_SEARCH --> PRODUCT_SELECTED : Product matched in stock
    PRODUCT_SELECTED --> AWAITING_CONFIRMATION : Valid qty (15m StockLock created)
    AWAITING_CONFIRMATION --> NEGOTIATION : Discount requested (stepped or floor-checked)
    NEGOTIATION --> AWAITING_CONFIRMATION : Customer accepts quote (ok / proceed)
    AWAITING_CONFIRMATION --> ORDER_CREATED : Explicit confirm (yes / confirm / haan / book kar do)
    PRODUCT_SELECTED --> INITIAL : Declined (lock released)
    NEGOTIATION --> INITIAL : Declined (lock released)
    AWAITING_CONFIRMATION --> INITIAL : Declined (lock released)
```

### 2. Slow-Hour Retention Loop

```mermaid
sequenceDiagram
    participant C as Customer (Counter)
    participant R as Retention Engine
    participant M as Merchant UI
    participant O as Demo Chat Outbox

    C->>R: Pays bill > threshold (e.g. ₹2,500)
    R->>R: Captures 0.4% fee (₹10) -> 10x reward draft (₹100)
    M->>R: Clicks Approve & Send
    R->>O: Sends offer valid Tue-Thu, 2 PM-5 PM (14 days)
    C->>R: Returns & redeems during slow hours
    R-->>C: Discount applied -> Creates retention_offer order
    Note over C,R: Redemptions outside slow hours or after expiry are rejected
```

---

## Setup & Installation

### Prerequisites
- **Python 3.11+** (`pip` available)
- No Node.js, Docker, Redis, Postgres, or internet access required at runtime.

### Option A: Standard Virtual Environment (Recommended)

```powershell
# 1. Clone or open the project folder
cd d:\Boomerang

# 2. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the application
python run.py
```

### Option B: Direct Global Install (Windows Quick Start)

```powershell
cd d:\Boomerang
pip install -r requirements.txt
python run.py
```

> **Windows Multi-Python Note:** If `pip` is linked to a different Python installation than `python` (for example, `pip` installs into Python 3.11 while `python` resolves to Python 3.13), launch the server using the same interpreter where packages were installed:
> ```powershell
> C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe run.py
> ```

Once started, open **http://localhost:8000** (or **http://127.0.0.1:8000**) in your browser. The SQLite database (`retail_copilot.db`) is created and deterministically seeded automatically on first startup.

---

## Running Tests

Run the automated end-to-end flow suite (using FastAPI `TestClient` and an isolated temporary SQLite database):

```powershell
pytest -v
```

**Covered Scenarios (`tests/test_flow.py` — 11 tests):**
- All UI pages (`/`, `/products`, `/orders`, `/customers`, `/chat`, `/retention`, `/settings`, `/pay/{id}`) return HTTP `200`.
- Unknown product suggestions & out-of-stock alternative recommendations.
- Quantity validation (`0`, negative, non-numeric, and above available stock rejected).
- Hinglish support and floor-price enforcement (excessive discount rejected politely with best allowed price).
- Switching products or declining releases active `StockLock` reservations.
- Explicit confirmation in `AWAITING_CONFIRMATION` creates a single order (double-confirm guard prevents duplicates).
- Expired 15-minute stock locks automatically release `reserved` units on every read.
- Simulated payment success reduces `stock`, converts lock, books `Demo Courier`, and posts a system chat message.
- Dashboard analytics match direct SQLite sums.
- Retention threshold enforcement and slow-hour redemption validation.
- Demo reset restores exact initial seeded counts.

---

## Project Structure

```text
d:\Boomerang\
├── app\
│   ├── __init__.py
│   ├── db.py           # SQLAlchemy engine, WAL mode, session dependency
│   ├── models.py       # Merchant, Product, Customer, Order, StockLock, Conversation, Offer, Delivery, Outbox
│   ├── seed.py         # Deterministic seed (22 products, 15 customers, 65 orders, 3 sample chats, 3 offers)
│   ├── services.py     # Lock cleanup, analytics query, payments, order cancel, retention engine
│   ├── agent.py        # Rule-based English/Hinglish sales chat state machine
│   └── main.py         # FastAPI page routes & /api REST endpoints
├── static\
│   ├── index.html      # 7-page fixed-sidebar application shell
│   ├── pay.html        # Local Demo Pay simulated checkout page
│   ├── styles.css      # Blue & white theme, responsive layout, chat scroll panel
│   └── app.js          # Client router, SVG charts with tooltips, views & modals
├── tests\
│   └── test_flow.py    # 11 pytest integration tests
├── requirements.txt    # fastapi, uvicorn, sqlalchemy, pytest, httpx
├── run.py              # Uvicorn server entrypoint on 127.0.0.1:8000
└── README.md
```

---

## Pages & API Endpoints

### UI Pages
| Route | Page | Highlights |
| :--- | :--- | :--- |
| `/` | **Dashboard** | 8 live KPI cards, 14-day revenue SVG bar chart, channel split chart, top products, recent orders |
| `/products` | **Products** | Search/category/stock filters, `+ Add Product` modal, inline stock editing, reserved lock & low-stock badges |
| `/orders` | **Orders** | Search, status & source filters, order detail drawer, cancel with stock restoration |
| `/customers` | **Customers** | Spend, visits, last visit, Repeat & Inactive (30d+) badges, quick `Start Chat` & `Win-Back` actions |
| `/chat` | **Sales Chat** | 3 sample chats, customer picker, 5-step state stepper, live `15m Lock` countdown, quick-reply chips |
| `/retention` | **Retention** | Counter fee-to-reward calculator, 1-click offer approval, inactive win-backs, slow-hour redemption simulator, `Demo Chat` outbox |
| `/settings` | **Settings** | Merchant shop info, slow days/hours, max discount %, threshold, fee rate, currency/locale, `Reset Demo Data` |
| `/pay/{order_id}` | **Demo Pay** | Simulated checkout with `Simulate success` & `Simulate failure` buttons and `Demo Courier` ETA card |

### REST API (`/api`)
- `GET /api/dashboard` — Merchant config and database-computed analytics
- `GET /api/products`, `POST /api/products`, `PATCH /api/products/{id}/stock`
- `GET /api/orders`, `POST /api/orders/{id}/cancel`
- `GET /api/customers`, `GET /api/customers/inactive`
- `GET /api/chat/conversations`, `POST /api/chat/start`, `GET /api/chat/{id}`, `POST /api/chat/message`
- `GET /api/payments/{order_id}`, `POST /api/payments/{order_id}/simulate`
- `POST /api/counter-payment`, `GET /api/offers`, `POST /api/offers/{id}/approve`, `POST /api/offers/{id}/reject`, `POST /api/offers/winback`, `POST /api/offers/{id}/redeem`, `GET /api/outbox`
- `GET /api/settings`, `PUT /api/settings`, `POST /api/demo/reset`

---

## 3-Minute Demo Script

1. **Dashboard (`/`)**: Highlight live SQLite KPIs (`Total Revenue`, `AI Recovered Revenue`, `Retention Revenue`, `Fees Paid` vs `Fees Reinvested`) and hover over the 14-day & channel SVG charts.
2. **Products (`/products`)**: Filter by **Low Stock** / **Out of Stock**, then edit a product's stock inline and click **Save**.
3. **Sales Chat (`/chat`)**:
   - Inspect the 3 pre-seeded sample chats (`Deal Done`, `Declined`, `Discount Rejected`).
   - Start a **New Conversation**, send `"Tempered glass chahiye"` (Hinglish), then send `"2"` to activate the **15-minute stock lock** countdown.
   - Ask `"50% discount"` to demonstrate the floor-price rejection and best-price counteroffer.
   - Send `"ok"`, then `"confirm"` to generate a pending order and click **Open Demo Pay**.
4. **Simulated Checkout (`/pay/{order_id}`)**: Click **Simulate success** to mark the order paid, book **Demo Courier**, post the system confirmation in chat, and verify reduced stock on `/products`.
5. **Retention (`/retention`)**:
   - Record a `₹2,500` counter payment (above `₹1,999` threshold) to watch `0.4%` fee (`₹10`) turn into a `₹100` draft reward.
   - Click **Approve & Send** to log a **Demo Chat** message in the Simulated Outbox.
   - In **Redemption Simulator**, click **Set Outside Slow Hour (10 AM)** -> **Redeem Offer** (rejected), then **Set Valid Slow Hour** -> **Redeem Offer** (creates a `retention_offer` counter order).
6. **Settings (`/settings`)**: Show configurable merchant rules and click **Reset Demo Data** to restore the original seeded dataset.

---

## Seeded Demo Dataset & Simulated Components

- **Seed Data (`app/seed.py`)**: Fictional merchant (*BrightWave Mobile Accessories*), **22 products** (`₹149`–`₹9,999`, including 2 out-of-stock and 2 low-stock items), **15 customers** (4 inactive over 30 days, repeat buyers), **65 orders** across 45 days, **3 sample conversations**, and **3 initial offers** (2 draft, 1 sent).
- **Simulated Services**:
  - **Demo Pay**: Local checkout simulation (`SIMULATED` badge on all records).
  - **Demo Chat**: Local `Outbox` table storing approved offer messages.
  - **Demo Courier**: Local `Delivery` record with generated ETA upon online payment success.
