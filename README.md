# Retail Revenue Copilot

A local, deterministic demo of an AI Online Sales Agent and Slow-Hour Retention Engine for small merchants. All payments, messages, and deliveries are **SIMULATED**.

## Run Steps

```bash
pip install -r requirements.txt
python run.py
```

Open `http://localhost:8000` in your browser.

## Run Tests

```bash
pytest -v
```

## 3-Minute Demo Script

1. **Dashboard (`/`)**: Show live KPIs from SQLite (`Total Revenue`, `AI Recovered Revenue`, `Retention Revenue`, `Fees Paid` vs `Fees Reinvested`), 14-day revenue chart, channel split, and simulated order badges.
2. **Products (`/products`)**: Point out low-stock and out-of-stock badges and inline stock editing.
3. **Sales Chat (`/chat`)**:
   - Click **New Conversation**, pick a customer, and send `"Tempered glass chahiye"` (Hinglish).
   - Enter `"2"` to see the **15-minute stock lock** countdown start.
   - Ask `"50% discount"` to show the store floor rule rejecting excessive discounts while offering the best allowed price.
   - Reply `"ok"`, then `"confirm"` to generate a pending order and open `/pay/{order_id}`.
4. **Simulated Checkout (`/pay/{order_id}`)**: Click **Simulate success** (Demo Pay), then verify **Demo Courier** booking, chat system message, and reduced product stock on `/products`.
5. **Retention Engine (`/retention`)**:
   - Record a counter payment above threshold (e.g. `2500`) to see the 0.4% fee math turn into a 10x comeback reward valid only in slow hours (`Tue to Thu, 2 PM to 5 PM`).
   - Click **Approve & Send** to log a `Demo Chat` message in the Outbox.
   - Test **Redemption Simulator** first at `10:00 AM` (rejected outside slow hours) and then at a valid slow hour (creates a `retention_offer` counter order).
6. **Settings (`/settings`)**: Show merchant rules and **Reset Demo Data** to restore the exact initial state.
