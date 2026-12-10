from datetime import datetime, timedelta
import difflib
import re
from typing import Optional, Tuple
from sqlalchemy.orm import Session

from app.models import Conversation, Message, Order, OrderItem, Product, StockLock
from app.services import available_stock_for_conversation, get_merchant, release_expired_locks

HINGLISH_WORDS = {
    "chahiye", "kitna", "kitne", "kya", "bhai", "bhaiya", "dena", "kar", "karo",
    "haan", "ha", "nahi", "na", "sasta", "kam", "paisa", "rupaye", "batao",
    "dikhao", "lelo", "bhej", "lena", "accha", "theek", "thik", "mehenga",
    "daam", "maal", "hai", "rehne", "karwa", "chhoot", "bol", "bata", "do",
    "teen", "char", "paanch", "ek", "ji",
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "ek": 1, "teen": 3, "char": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
}

CONFIRM_PHRASES = {
    "yes", "confirm", "haan", "book kar do", "ok confirm", "place order",
    "book it", "confirm order", "pakka", "yes confirm", "haan book kar do",
    "haan confirm", "yes please", "book",
}

PROCEED_PHRASES = {
    "ok", "okay", "theek hai", "thik hai", "proceed", "deal", "done",
    "sounds good", "fine", "chalega", "accha", "ready", "lock it",
}

DECLINE_PHRASES = {
    "no", "nahi", "cancel", "rehne do", "not interested", "leave it",
    "no thanks", "skip", "drop it", "mat karo", "nahi chahiye", "band karo",
}

DISCOUNT_KEYWORDS = {
    "discount", "off", "percent", "%", "kam", "sasta", "best price", "offer",
    "less", "reduce", "cheap", "mehenga", "chhoot", "bargain", "deal price",
    "last price", "final price", "rate kam",
}

STOP_WORDS = {
    "hi", "hello", "hey", "please", "want", "need", "buy", "get", "give",
    "me", "a", "an", "the", "for", "of", "in", "is", "are", "do", "you",
    "have", "i", "chahiye", "kitna", "kitne", "kya", "bhai", "bhaiya",
    "discount", "price", "rate", "cost", "how", "much", "can", "offer",
    "confirm", "yes", "no", "haan", "nahi", "ok", "okay", "book", "kar",
    "change", "switch", "show", "products", "items", "stock", "available",
}

TEMPLATES = {
    "greeting": {
        "en": [
            "Welcome to {shop}! Tell me which accessory you are looking for today.",
            "Hello! I can check stock, share offers, and lock items for you. What do you need?",
            "Hi there! Ask me about any mobile accessory—chargers, cases, earbuds, or power banks.",
        ],
        "hinglish": [
            "{shop} mein swagat hai! Aaj aapko kaunsa accessory chahiye?",
            "Namaste ji! Stock check aur best price ke liye batayein, kya lena hai?",
            "Hello ji! Charger, cover, earbuds ya power bank—kya dikhaun?",
        ],
    },
    "product_not_found": {
        "en": [
            "I couldn't find a matching product. Popular items: {popular}. Which one would you like?",
            "Sorry, I didn't catch that item name. Try one of our popular picks: {popular}.",
            "No exact match found. Here are top-selling items in stock: {popular}.",
        ],
        "hinglish": [
            "Yeh product nahi mila ji. Popular items try karein: {popular}. Kaunsa chahiye?",
            "Maaf kijiye, exact item match nahi hua. Yeh options available hain: {popular}.",
            "Is naam ka item nahi mila. Aap inmein se dekh sakte hain: {popular}.",
        ],
    },
    "out_of_stock": {
        "en": [
            "{product} is currently out of stock. You can try {alt} ({alt_price}) instead!",
            "Sorry, {product} is sold out right now. A great alternative in stock is {alt} at {alt_price}.",
            "{product} has 0 units left. Would you like {alt} ({alt_price}) as an alternative?",
        ],
        "hinglish": [
            "{product} abhi out of stock hai ji. Iske badle {alt} ({alt_price}) dekh sakte hain!",
            "Sorry ji, {product} khatam ho gaya hai. Same category mein {alt} ({alt_price}) available hai.",
            "{product} ka stock abhi 0 hai. Aap {alt} ({alt_price}) le sakte hain.",
        ],
    },
    "product_selected_ask_qty": {
        "en": [
            "{product} is in stock ({avail} available) at {price} each. How many would you like?",
            "Great choice! {product} costs {price} per unit ({avail} in stock). What quantity do you need?",
            "Yes, we have {product} ({avail} units) for {price}. Please share the quantity.",
        ],
        "hinglish": [
            "{product} stock mein hai ({avail} units), price {price} hai. Kitne pieces chahiye?",
            "Badhiya choice! {product} ka rate {price} hai ({avail} available). Kitni quantity chahiye?",
            "Haan ji, {product} mil jayega ({avail} stock) {price} mein. Kitne chahiye?",
        ],
    },
    "invalid_qty": {
        "en": [
            "Quantity must be at least 1. Please enter a valid positive number (up to {avail}).",
            "Zero or negative quantities aren't allowed. How many units of {product} (1–{avail}) do you want?",
            "Please enter a valid quantity of 1 or more for {product} ({avail} available).",
        ],
        "hinglish": [
            "Quantity kam se kam 1 honi chahiye ji. 1 se {avail} ke beech number batayein.",
            "Zero ya negative quantity valid nahi hai. {product} ke kitne piece chahiye (1–{avail})?",
            "Kripya 1 ya zyada quantity likhein, {product} ke {avail} pieces stock mein hain.",
        ],
    },
    "non_numeric_qty": {
        "en": [
            "Please reply with a numeric quantity like 1, 2, or 'two' for {product}.",
            "I didn't get a valid number. How many units of {product} (1–{avail}) would you like?",
            "Could you type the quantity in digits or words (for example, 1 or two)?",
        ],
        "hinglish": [
            "Kripya quantity number mein batayein jaise 1, 2 ya 'ek', 'teen'.",
            "Quantity samajh nahi aayi ji. {product} ke kitne pieces (1–{avail}) chahiye?",
            "Number ya shabd mein quantity likhein, jaise 1 ya 2.",
        ],
    },
    "above_stock": {
        "en": [
            "Only {avail} unit(s) of {product} are currently available. Please choose up to {avail}.",
            "We don't have {requested} in stock—maximum available for {product} is {avail}.",
            "Stock limit reached: only {avail} of {product} left. Would you like {avail} or fewer?",
        ],
        "hinglish": [
            "Abhi {product} ke sirf {avail} pieces available hain ji. Kripya {avail} tak hi select karein.",
            "Itna stock nahi hai—{product} ke maximum {avail} units mil sakte hain.",
            "Stock mein sirf {avail} pieces bache hain. Kya {avail} ya usse kam book karein?",
        ],
    },
    "quote_awaiting_confirm": {
        "en": [
            "Locked {qty}x {product} for 15 minutes. Total: {total} ({unit} each). Reply 'confirm' or 'yes' to generate your payment link, or ask for a discount.",
            "Order summary: {qty}x {product} = {total} (stock held for 15 min). Reply 'confirm' to proceed to payment.",
            "Ready to book {qty}x {product} for {total}. Your 15-min stock lock is active—reply 'confirm' to get the payment link.",
        ],
        "hinglish": [
            "{qty}x {product} 15 min ke liye lock kar diya hai. Total: {total}. Payment link ke liye 'confirm' ya 'haan' likhein, ya discount poochein.",
            "Order summary: {qty}x {product} = {total} (15 min stock lock active). Book karne ke liye 'book kar do' ya 'confirm' likhein.",
            "{qty}x {product} ke liye total {total} hai. 'haan' ya 'confirm' bolne par payment link ban jayega.",
        ],
    },
    "discount_offered": {
        "en": [
            "I can offer {pct}% off! {qty}x {product} is now {total} ({unit} each). 15-min stock lock active. Reply 'ok' to review order, or ask again.",
            "Special offer: {pct}% discount brings {qty}x {product} to {total}. Stock is locked for 15 minutes. Reply 'ok' to proceed.",
            "Applied {pct}% off: {unit} per unit (Total {total}). Lock active for 15 min—reply 'ok' when ready to confirm.",
        ],
        "hinglish": [
            "Chaliye {pct}% discount de dete hain! {qty}x {product} ab {total} ({unit} each) mein. 15 min lock active hai—aage badhne ke liye 'ok' likhein.",
            "Aapke liye {pct}% off: {qty}x {product} ka total {total} hua. Stock 15 min ke liye lock hai, 'theek hai' bolkar proceed karein.",
            "{pct}% chhoot ke baad {unit} per piece (Total {total}). Ready ho to 'ok' likhein.",
        ],
    },
    "discount_final": {
        "en": [
            "I'm already at our final allowed price of {unit} per unit (Total {total}) for {qty}x {product}. Reply 'ok' to proceed to confirmation.",
            "{unit} each (Total {total}) is the lowest I can go within store rules. Reply 'ok' to confirm this deal.",
            "That's my absolute best price: {unit} per unit (Total {total}). Say 'ok' to move to order confirmation.",
        ],
        "hinglish": [
            "Yeh humara final best price hai ji: {unit} per unit (Total {total}). Proceed karne ke liye 'ok' likhein.",
            "Store rules ke hisaab se {unit} each (Total {total}) se kam nahi ho payega. Deal pakki karne ke liye 'ok' bolein.",
            "Isse kam rate possible nahi hai: {unit} per piece (Total {total}). Aage badhne ke liye 'ok' likhein.",
        ],
    },
    "discount_rejected": {
        "en": [
            "Sorry, I can't go that low under store pricing rules. The best price for {product} is {best_unit} per unit (Total {total}). Reply 'ok' to proceed.",
            "That's below our minimum price floor. My best offer is {best_unit} each ({total} for {qty}x). Would you like to proceed with 'ok'?",
            "I can't approve that discount, sorry. The lowest allowed price is {best_unit} per unit (Total {total}). Reply 'ok' to lock it in.",
        ],
        "hinglish": [
            "Maaf kijiye ji, itna kam price store rules ke against hai. {product} ka best price {best_unit} per unit (Total {total}) hai. 'ok' likhkar proceed karein.",
            "Yeh humare minimum price se neeche hai. Best offer {best_unit} each (Total {total}) hi ho sakta hai. Kya 'ok' karein?",
            "Itna discount possible nahi hai ji. Sabse kam rate {best_unit} per piece (Total {total}) hai. Aage badhne ke liye 'ok' bolein.",
        ],
    },
    "declined": {
        "en": [
            "No problem! I've released the stock lock. Message anytime if you need anything else.",
            "Understood, cancelled your selection and freed the reserved stock. Have a great day!",
            "Sure thing—stock lock released. Let me know whenever you'd like to shop again.",
        ],
        "hinglish": [
            "Koi baat nahi ji! Stock lock release kar diya hai. Jab bhi zaroorat ho message karein.",
            "Theek hai ji, selection cancel aur stock free kar diya hai. Phir milte hain!",
            "Bilkul, stock lock hata diya hai. Aage kuch chahiye ho to batayiyega!",
        ],
    },
    "order_created": {
        "en": [
            "Order #{order_id} created for {qty}x {product} ({total})! Complete your SIMULATED payment at /pay/{order_id}.",
            "Booked! Order #{order_id} is pending SIMULATED payment ({total}). Open /pay/{order_id} to pay and schedule Demo Courier.",
            "Awesome—Order #{order_id} is ready ({total}). Please finish the SIMULATED payment on /pay/{order_id}.",
        ],
        "hinglish": [
            "Order #{order_id} ban gaya hai ({qty}x {product}, {total})! Apna SIMULATED payment /pay/{order_id} par complete karein.",
            "Badhai ho! Order #{order_id} pending payment par hai ({total}). /pay/{order_id} par SIMULATED payment karein.",
            "Order #{order_id} ready hai ({total}). Payment aur Demo Courier booking ke liye /pay/{order_id} kholein.",
        ],
    },
    "already_ordered": {
        "en": [
            "Order #{order_id} is already created for this chat! Use /pay/{order_id} for payment, or start a new chat for another order.",
            "You've already confirmed Order #{order_id}. No duplicate order was created—visit /pay/{order_id} to check status.",
            "Order #{order_id} is already booked. Please use /pay/{order_id} or click New Chat for a fresh order.",
        ],
        "hinglish": [
            "Is chat ke liye Order #{order_id} pehle hi ban chuka hai! Payment ke liye /pay/{order_id} dekhein ya New Chat start karein.",
            "Duplicate order nahi banaya gaya—Order #{order_id} already booked hai. Status /pay/{order_id} par dekhein.",
            "Order #{order_id} pehle se created hai ji. Naya order karne ke liye New Chat button dabayein.",
        ],
    },
    "lock_expired": {
        "en": [
            "Your 15-minute stock lock expired and the items were released. Please re-confirm your quantity to lock stock again.",
            "Time's up on the 15-min lock, so stock was freed. Let me know the quantity to start a fresh lock.",
            "The reservation expired before confirmation. Tell me how many units you want to create a new lock.",
        ],
        "hinglish": [
            "Aapka 15 minute ka stock lock expire ho gaya aur stock release ho gaya. Naya lock banane ke liye quantity phir batayein.",
            "15 min ka samay khatam ho gaya tha, isliye lock hat gaya. Dobara lock karne ke liye quantity likhein.",
            "Confirmation se pehle lock expire ho gaya ji. Kitne pieces chahiye batayein, phir lock kar deta hoon.",
        ],
    },
}


def detect_hinglish(text: str) -> bool:
    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    return bool(tokens & HINGLISH_WORDS)


def pick_reply(conv: Conversation, key: str, **kwargs) -> str:
    lang = "hinglish" if conv.lang == "hinglish" else "en"
    variants = TEMPLATES[key][lang]
    idx = conv.reply_counter % len(variants)
    conv.reply_counter += 1
    return variants[idx].format(**kwargs)


def fmt_money(amount: float, symbol: str) -> str:
    if abs(amount - round(amount)) < 0.005:
        return f"{symbol}{amount:,.0f}"
    return f"{symbol}{amount:,.2f}"


def match_product(db: Session, text: str, strict: bool = False) -> Optional[Product]:
    clean = re.sub(r"[^a-zA-Z0-9\s\-]", " ", text.lower())
    words = [w for w in clean.split() if w not in STOP_WORDS and not w.isdigit()]
    if not words:
        return None
    query = " ".join(words)

    products = db.query(Product).all()
    best_product = None
    best_score = 0.0

    for p in products:
        candidates = [p.name.lower()] + [a.strip().lower() for a in p.aliases.split(",") if a.strip()]
        for cand in candidates:
            # Exact substring match (strongest)
            if cand in clean or (len(query) >= 4 and query in cand):
                score = 0.95 + (len(cand) / 1000.0)
                if score > best_score:
                    best_score = score
                    best_product = p
                continue

            # Token overlap + sequence ratio
            ratio = difflib.SequenceMatcher(None, query, cand).ratio()
            cand_words = cand.split()
            word_matches = 0.0
            for qw in words:
                best_w = max((difflib.SequenceMatcher(None, qw, cw).ratio() for cw in cand_words), default=0.0)
                if best_w >= 0.78:
                    word_matches += best_w
            token_score = word_matches / max(len(cand_words), 1)
            combined = max(ratio, token_score * 0.92)
            if combined > best_score:
                best_score = combined
                best_product = p

    threshold = 0.74 if strict else 0.58
    return best_product if best_score >= threshold else None


def extract_quantity(text: str) -> Tuple[Optional[int], bool]:
    """
    Returns (qty_or_None, explicit_invalid_qty_flag).
    Handles digits, negative/zero, and number words while ignoring percentages and prices.
    """
    lower = text.lower().strip()
    # Strip percentage expressions and currency amounts so "30%" or "rs 500" aren't read as qty
    stripped = re.sub(r"\b\d+(?:\.\d+)?\s*(?:%|percent|pct)\b", " ", lower)
    stripped = re.sub(r"(?:₹|rs\.?|inr|rupees?)\s*-?\d+(?:\.\d+)?", " ", stripped)
    stripped = re.sub(r"\b\d+(?:\.\d+)?\s*(?:me|mein|rupees?|rs|inr)\b", " ", stripped)

    # Check negative or zero digits explicitly
    neg_match = re.search(r"(?:^|\s)(-\d+|0)(?:\s|$|[a-z])", stripped)
    if neg_match:
        return int(neg_match.group(1)), True

    # Positive integer
    digit_match = re.search(r"\b(\d+)\b", stripped)
    if digit_match:
        val = int(digit_match.group(1))
        if val <= 0:
            return val, True
        return val, False

    # Word numbers ("two", "ek", "teen", and "do" only when not "discount do" / "kar do" / "bhej do")
    tokens = re.findall(r"[a-z]+", stripped)
    for i, tok in enumerate(tokens):
        if tok in ("zero", "shunya", "nil"):
            return 0, True
        if tok in NUMBER_WORDS:
            return NUMBER_WORDS[tok], False
        if tok == "do":
            prev = tokens[i - 1] if i > 0 else ""
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            if prev in ("kar", "discount", "bhej", "de", "bata", "likh", "kam") or nxt in ("you", "we", "they", "not", "it"):
                continue
            if nxt in ("piece", "pieces", "pc", "pcs", "unit", "units", "chahiye", "lena") or len(tokens) <= 2:
                return 2, False

    return None, False


def extract_discount_request(text: str, product: Product) -> Tuple[bool, Optional[float]]:
    """Returns (is_discount_intent, optional_requested_unit_price)."""
    lower = text.lower()
    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|pct)", lower)
    if pct_match:
        pct = float(pct_match.group(1))
        req_price = round(product.price * (1.0 - pct / 100.0), 2)
        return True, req_price

    price_match = re.search(r"(?:₹|rs\.?|inr|at|for)\s*(\d+(?:\.\d+)?)", lower)
    if not price_match:
        price_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:me|mein|rupees?|rs|inr)", lower)
    if price_match:
        val = float(price_match.group(1))
        # Distinguish a proposed price from a tiny quantity
        if val >= 20 or "₹" in lower or "rs" in lower or "me" in lower:
            return True, val

    has_kw = any(kw in lower for kw in DISCOUNT_KEYWORDS)
    return has_kw, None


def is_exact_intent(text: str, phrase_set: set) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if cleaned in phrase_set:
        return True
    words = set(cleaned.split())
    for p in phrase_set:
        if " " in p and p in cleaned:
            return True
        if " " not in p and p in words and len(words) <= 4:
            return True
    return False


def release_conversation_lock(db: Session, conv: Conversation) -> None:
    if conv.lock_id:
        lock = db.get(StockLock, conv.lock_id)
        if lock and lock.active:
            prod = db.get(Product, lock.product_id)
            if prod is not None:
                prod.reserved = max(0, prod.reserved - lock.qty)
            lock.active = False
        conv.lock_id = None


def create_or_refresh_lock(db: Session, conv: Conversation, product: Product, qty: int) -> Optional[StockLock]:
    now = datetime.now()
    existing = db.get(StockLock, conv.lock_id) if conv.lock_id else None
    avail = available_stock_for_conversation(product, existing)
    if qty > avail or qty <= 0:
        return None

    if existing and existing.active and existing.product_id == product.id:
        diff = qty - existing.qty
        product.reserved = max(0, product.reserved + diff)
        existing.qty = qty
        existing.expires_at = now + timedelta(minutes=15)
        return existing

    release_conversation_lock(db, conv)
    product.reserved += qty
    lock = StockLock(
        product_id=product.id,
        qty=qty,
        conversation_id=conv.id,
        expires_at=now + timedelta(minutes=15),
        active=True,
    )
    db.add(lock)
    db.flush()
    conv.lock_id = lock.id
    return lock


def popular_products_text(db: Session, symbol: str, exclude_id: Optional[int] = None) -> str:
    items = (
        db.query(Product)
        .filter(Product.stock > Product.reserved)
        .order_by(Product.stock.desc())
        .limit(4)
        .all()
    )
    filtered = [p for p in items if p.id != exclude_id][:3]
    return ", ".join(f"{p.name} ({fmt_money(p.price, symbol)})" for p in filtered)


def find_similar_in_stock(db: Session, product: Product) -> Optional[Product]:
    same_cat = (
        db.query(Product)
        .filter(
            Product.category == product.category,
            Product.id != product.id,
            Product.stock > Product.reserved,
        )
        .order_by(Product.price.asc())
        .first()
    )
    if same_cat:
        return same_cat
    return (
        db.query(Product)
        .filter(Product.id != product.id, Product.stock > Product.reserved)
        .order_by(Product.stock.desc())
        .first()
    )


def handle_chat_message(db: Session, conversation_id: int, user_text: str) -> dict:
    release_expired_locks(db)
    merchant = get_merchant(db)
    symbol = merchant.currency_symbol

    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise ValueError("Conversation not found.")

    clean_text = user_text.strip()
    if not clean_text:
        raise ValueError("Message cannot be empty.")

    now = datetime.now()
    if detect_hinglish(clean_text):
        conv.lang = "hinglish"

    db.add(Message(conversation_id=conv.id, sender="customer", text=clean_text, created_at=now))

    reply = ""

    # 1. ORDER_CREATED: prevent double confirm / duplicate orders
    if conv.state == "ORDER_CREATED":
        if is_exact_intent(clean_text, CONFIRM_PHRASES) or is_exact_intent(clean_text, PROCEED_PHRASES):
            reply = pick_reply(conv, "already_ordered", order_id=conv.order_id)
        else:
            # Allow checking a new product only if they explicitly ask for one? Better keep order finalized and suggest New Chat
            reply = pick_reply(conv, "already_ordered", order_id=conv.order_id)
        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 2. Decline anywhere before ORDER_CREATED
    if is_exact_intent(clean_text, DECLINE_PHRASES):
        release_conversation_lock(db, conv)
        conv.state = "INITIAL"
        conv.product_id = None
        conv.qty = 1
        conv.quoted_price = None
        conv.discount_step = 0
        reply = pick_reply(conv, "declined")
        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": None}

    # 3. Explicit confirmation ONLY creates an order in AWAITING_CONFIRMATION
    if conv.state == "AWAITING_CONFIRMATION" and is_exact_intent(clean_text, CONFIRM_PHRASES):
        prod = db.get(Product, conv.product_id) if conv.product_id else None
        if prod is None:
            conv.state = "INITIAL"
            reply = pick_reply(conv, "product_not_found", popular=popular_products_text(db, symbol))
        else:
            active_lock = db.get(StockLock, conv.lock_id) if conv.lock_id else None
            if active_lock is None or not active_lock.active:
                # Lock expired before confirmation
                conv.lock_id = None
                conv.state = "PRODUCT_SELECTED"
                reply = pick_reply(conv, "lock_expired")
            else:
                unit_price = conv.quoted_price if conv.quoted_price is not None else prod.price
                total = round(unit_price * conv.qty, 2)
                discount_amt = round(max(0.0, (prod.price - unit_price) * conv.qty), 2)

                order = Order(
                    customer_id=conv.customer_id,
                    channel="online",
                    source="ai_agent",
                    status="pending_payment",
                    total=total,
                    discount=discount_amt,
                    is_simulated=True,
                    created_at=now,
                )
                db.add(order)
                db.flush()
                db.add(OrderItem(
                    order_id=order.id,
                    product_id=prod.id,
                    product_name=prod.name,
                    qty=conv.qty,
                    unit_price=unit_price,
                    line_total=total,
                ))
                conv.order_id = order.id
                conv.state = "ORDER_CREATED"
                reply = pick_reply(
                    conv,
                    "order_created",
                    order_id=order.id,
                    qty=conv.qty,
                    product=prod.name,
                    total=fmt_money(total, symbol),
                )
        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 4. Check if user is changing or selecting a product
    strict_match = conv.state in ("PRODUCT_SELECTED", "NEGOTIATION", "AWAITING_CONFIRMATION")
    matched = match_product(db, clean_text, strict=strict_match)

    if matched is not None and matched.id != conv.product_id:
        # Changing product -> release old lock!
        release_conversation_lock(db, conv)
        conv.product_id = None
        conv.qty = 1
        conv.quoted_price = None
        conv.discount_step = 0

        avail = available_stock_for_conversation(matched, None)
        if avail <= 0:
            conv.state = "PRODUCT_SEARCH"
            alt = find_similar_in_stock(db, matched)
            alt_name = alt.name if alt else "another accessory"
            alt_price = fmt_money(alt.price, symbol) if alt else ""
            reply = pick_reply(conv, "out_of_stock", product=matched.name, alt=alt_name, alt_price=alt_price)
        else:
            conv.product_id = matched.id
            conv.title = matched.name
            qty_val, invalid_flag = extract_quantity(clean_text)
            if invalid_flag:
                conv.state = "PRODUCT_SELECTED"
                reply = pick_reply(conv, "invalid_qty", product=matched.name, avail=avail)
            elif qty_val is not None:
                if qty_val > avail:
                    conv.state = "PRODUCT_SELECTED"
                    reply = pick_reply(conv, "above_stock", product=matched.name, avail=avail, requested=qty_val)
                else:
                    conv.qty = qty_val
                    conv.quoted_price = matched.price
                    create_or_refresh_lock(db, conv, matched, qty_val)
                    conv.state = "AWAITING_CONFIRMATION"
                    total = round(conv.quoted_price * conv.qty, 2)
                    reply = pick_reply(
                        conv,
                        "quote_awaiting_confirm",
                        qty=conv.qty,
                        product=matched.name,
                        unit=fmt_money(conv.quoted_price, symbol),
                        total=fmt_money(total, symbol),
                    )
            else:
                conv.state = "PRODUCT_SELECTED"
                reply = pick_reply(
                    conv,
                    "product_selected_ask_qty",
                    product=matched.name,
                    avail=avail,
                    price=fmt_money(matched.price, symbol),
                )

        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 5. If no product selected yet (INITIAL or PRODUCT_SEARCH)
    if conv.product_id is None:
        lower = clean_text.lower()
        if any(g in lower.split() for g in ("hi", "hello", "hey", "namaste")):
            conv.state = "PRODUCT_SEARCH"
            reply = pick_reply(conv, "greeting", shop=merchant.name)
        else:
            conv.state = "PRODUCT_SEARCH"
            reply = pick_reply(conv, "product_not_found", popular=popular_products_text(db, symbol))
        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 6. Active product exists
    prod = db.get(Product, conv.product_id)
    active_lock = db.get(StockLock, conv.lock_id) if conv.lock_id else None
    avail = available_stock_for_conversation(prod, active_lock)

    # 6a. Check discount / negotiation intent
    is_disc, req_unit_price = extract_discount_request(clean_text, prod)
    if is_disc:
        best_unit_price = max(round(prod.price * (1.0 - merchant.max_discount_percent / 100.0), 2), prod.min_price)
        if avail < conv.qty:
            conv.state = "PRODUCT_SELECTED"
            reply = pick_reply(conv, "above_stock", product=prod.name, avail=avail, requested=conv.qty)
        elif req_unit_price is not None:
            if req_unit_price < best_unit_price:
                conv.quoted_price = best_unit_price
                conv.discount_step = 3
                create_or_refresh_lock(db, conv, prod, conv.qty)
                conv.state = "NEGOTIATION"
                total = round(best_unit_price * conv.qty, 2)
                reply = pick_reply(
                    conv,
                    "discount_rejected",
                    product=prod.name,
                    best_unit=fmt_money(best_unit_price, symbol),
                    total=fmt_money(total, symbol),
                    qty=conv.qty,
                )
            else:
                new_price = max(best_unit_price, min(req_unit_price, prod.price))
                conv.quoted_price = round(new_price, 2)
                conv.discount_step = max(conv.discount_step, 2)
                create_or_refresh_lock(db, conv, prod, conv.qty)
                conv.state = "NEGOTIATION"
                pct = round((1.0 - conv.quoted_price / prod.price) * 100.0, 1)
                total = round(conv.quoted_price * conv.qty, 2)
                reply = pick_reply(
                    conv,
                    "discount_offered",
                    pct=pct,
                    qty=conv.qty,
                    product=prod.name,
                    unit=fmt_money(conv.quoted_price, symbol),
                    total=fmt_money(total, symbol),
                )
        else:
            steps = [3.0, 5.0, float(merchant.max_discount_percent)]
            if conv.discount_step >= 3 or (conv.quoted_price is not None and conv.quoted_price <= best_unit_price):
                conv.quoted_price = best_unit_price
                create_or_refresh_lock(db, conv, prod, conv.qty)
                conv.state = "NEGOTIATION"
                total = round(best_unit_price * conv.qty, 2)
                reply = pick_reply(
                    conv,
                    "discount_final",
                    unit=fmt_money(best_unit_price, symbol),
                    total=fmt_money(total, symbol),
                    qty=conv.qty,
                    product=prod.name,
                )
            else:
                next_step = conv.discount_step + 1
                pct = min(steps[next_step - 1], float(merchant.max_discount_percent))
                candidate = round(prod.price * (1.0 - pct / 100.0), 2)
                new_price = max(candidate, prod.min_price)
                conv.discount_step = next_step
                conv.quoted_price = new_price
                create_or_refresh_lock(db, conv, prod, conv.qty)
                conv.state = "NEGOTIATION"
                actual_pct = round((1.0 - new_price / prod.price) * 100.0, 1)
                total = round(new_price * conv.qty, 2)
                reply = pick_reply(
                    conv,
                    "discount_offered",
                    pct=actual_pct,
                    qty=conv.qty,
                    product=prod.name,
                    unit=fmt_money(new_price, symbol),
                    total=fmt_money(total, symbol),
                )

        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 6b. In NEGOTIATION, accepting the quote moves to AWAITING_CONFIRMATION
    if conv.state == "NEGOTIATION" and (is_exact_intent(clean_text, PROCEED_PHRASES) or is_exact_intent(clean_text, CONFIRM_PHRASES)):
        if avail < conv.qty:
            conv.state = "PRODUCT_SELECTED"
            reply = pick_reply(conv, "above_stock", product=prod.name, avail=avail, requested=conv.qty)
        else:
            create_or_refresh_lock(db, conv, prod, conv.qty)
            conv.state = "AWAITING_CONFIRMATION"
            unit_p = conv.quoted_price if conv.quoted_price is not None else prod.price
            total = round(unit_p * conv.qty, 2)
            reply = pick_reply(
                conv,
                "quote_awaiting_confirm",
                qty=conv.qty,
                product=prod.name,
                unit=fmt_money(unit_p, symbol),
                total=fmt_money(total, symbol),
            )
        db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
        conv.updated_at = now
        db.commit()
        return {"reply": reply, "state": conv.state, "order_id": conv.order_id}

    # 6c. Quantity input or update
    qty_val, invalid_flag = extract_quantity(clean_text)
    if invalid_flag:
        conv.state = "PRODUCT_SELECTED"
        reply = pick_reply(conv, "invalid_qty", product=prod.name, avail=avail)
    elif qty_val is not None:
        if qty_val > avail:
            conv.state = "PRODUCT_SELECTED"
            reply = pick_reply(conv, "above_stock", product=prod.name, avail=avail, requested=qty_val)
        else:
            conv.qty = qty_val
            if conv.quoted_price is None:
                conv.quoted_price = prod.price
            create_or_refresh_lock(db, conv, prod, qty_val)
            conv.state = "AWAITING_CONFIRMATION"
            total = round(conv.quoted_price * conv.qty, 2)
            reply = pick_reply(
                conv,
                "quote_awaiting_confirm",
                qty=conv.qty,
                product=prod.name,
                unit=fmt_money(conv.quoted_price, symbol),
                total=fmt_money(total, symbol),
            )
    elif conv.state == "PRODUCT_SELECTED":
        # Non-numeric input while awaiting quantity
        reply = pick_reply(conv, "non_numeric_qty", product=prod.name, avail=avail)
    else:
        # In AWAITING_CONFIRMATION / NEGOTIATION with unrecognized input: gently restate summary or prompt
        unit_p = conv.quoted_price if conv.quoted_price is not None else prod.price
        total = round(unit_p * conv.qty, 2)
        if conv.state == "AWAITING_CONFIRMATION":
            reply = pick_reply(
                conv,
                "quote_awaiting_confirm",
                qty=conv.qty,
                product=prod.name,
                unit=fmt_money(unit_p, symbol),
                total=fmt_money(total, symbol),
            )
        else:
            reply = pick_reply(
                conv,
                "discount_final",
                unit=fmt_money(unit_p, symbol),
                total=fmt_money(total, symbol),
                qty=conv.qty,
                product=prod.name,
            )

    db.add(Message(conversation_id=conv.id, sender="agent", text=reply, created_at=now))
    conv.updated_at = now
    db.commit()
    return {"reply": reply, "state": conv.state, "order_id": conv.order_id}
