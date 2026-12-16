from __future__ import annotations

import json
import os
import re
import smtplib
import sqlite3
import threading
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import plotly.express as px
import requests
import streamlit as st
from bs4 import BeautifulSoup

try:
    from apscheduler.schedulers.background import BackgroundScheduler
except ImportError:
    BackgroundScheduler = None

# ============================================================
# SMART PRICE TRACKER 3.0
# Price monitoring + email + Telegram + in-app notifications
# ============================================================

st.set_page_config(
    page_title="Smart Price Tracker 3.0",
    page_icon="🛒",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "smart_price_tracker.db"
LEGACY_CSV = BASE_DIR / "ecommerce_dataset.csv"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

st.markdown("""
<style>
:root { color-scheme: light; }
html, body, [data-testid="stAppViewContainer"], .stApp,
[data-testid="stMain"], .main, .block-container {
    background: #f4f6fb !important;
    color: #172033 !important;
}
.block-container { max-width: 1500px; padding-top: 1.4rem; padding-bottom: 2rem; }
h1, h2, h3, h4, h5, h6,
.stMarkdown, .stMarkdown p, .stMarkdown span, p, li, label,
[data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"],
[data-testid="stMetricLabel"], [data-testid="stMetricValue"] {
    color: #172033 !important;
}
h1, h2, h3, h4 { font-weight: 750 !important; }

/* Dark blue sidebar with readable white text and visible metric cards */
section[data-testid="stSidebar"] { background: #172554 !important; }
section[data-testid="stSidebar"] * { color: #ffffff !important; }
section[data-testid="stSidebar"] [data-testid="stMetric"] {
    background: rgba(255,255,255,0.10) !important;
    border: 1px solid rgba(255,255,255,0.22) !important;
    border-radius: 12px !important;
    padding: 12px !important;
}
section[data-testid="stSidebar"] [data-testid="stMetricLabel"],
section[data-testid="stSidebar"] [data-testid="stMetricValue"] { color: #ffffff !important; }

/* Main metric cards, inputs and tables */
div[data-testid="stMetric"] {
    background: #ffffff !important; color: #172033 !important;
    padding: 16px !important; border-radius: 12px !important;
    border: 1px solid #dbe3ef !important;
    box-shadow: 0 2px 8px rgba(15,23,42,0.04);
}
div[data-testid="stMetric"] * { color: #172033 !important; }
input, textarea, [data-baseweb="select"] > div {
    background: #ffffff !important; color: #172033 !important;
}
.stButton > button, .stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button {
    background: #2563eb !important;
    color: #ffffff !important;
    border: 1px solid #1d4ed8 !important;
    border-radius: 9px !important;
    font-weight: 700 !important;
    min-height: 42px !important;
}

/* Dropdown styling */
div[data-baseweb="select"] > div {
    background-color: #ffffff !important;
    color: #172033 !important;
    border-color: #cbd5e1 !important;
}

div[data-baseweb="popover"] {
    background-color: #ffffff !important;
}

div[data-baseweb="menu"] {
    background-color: #ffffff !important;
}

div[data-baseweb="menu"] li {
    color: #172033 !important;
}

/* Input fields */
.stTextInput input,
.stNumberInput input,
.stTextArea textarea {
    background-color: #ffffff !important;
    color: #172033 !important;
    border-color: #cbd5e1 !important;
}

/* Buttons */
.stButton button,
.stDownloadButton button {
    background-color: #2563eb !important;
    color: #ffffff !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
}

/* Button hover */
.stButton button:hover,
.stDownloadButton button:hover {
    background-color: #1d4ed8 !important;
    color: #ffffff !important;
}

/* Chart background */
[data-testid="stPlotlyChart"] {
    background-color: #ffffff !important;
    border-radius: 10px;
    padding: 8px;
}
.stButton > button p, .stDownloadButton > button p,
[data-testid="stFormSubmitButton"] > button p,
.stButton > button span, .stDownloadButton > button span {
    color: #ffffff !important;
}
.stButton > button:hover, .stDownloadButton > button:hover,
[data-testid="stFormSubmitButton"] > button:hover {
    background: #1d4ed8 !important;
    border-color: #1e40af !important;
}
.stButton > button:disabled, .stDownloadButton > button:disabled {
    background: #94a3b8 !important;
    color: #ffffff !important;
    opacity: 1 !important;
}
/* Fix dropdown and search suggestion visibility */
[data-baseweb="popover"],
[data-baseweb="popover"] > div,
[data-baseweb="menu"],
[data-baseweb="list"] {
    background-color: #ffffff !important;
    color: #172033 !important;
}

/* Dropdown options */
[role="listbox"],
[role="option"] {
    background-color: #ffffff !important;
    color: #172033 !important;
}

/* Hover and selected options */
[role="option"]:hover {
    background-color: #e2e8f0 !important;
    color: #172033 !important;
}

/* Search input */
[data-baseweb="input"] input {
    background-color: #ffffff !important;
    color: #172033 !important;
    -webkit-text-fill-color: #172033 !important;
}

/* Search placeholder */
[data-baseweb="input"] input::placeholder {
    color: #64748b !important;
    opacity: 1 !important;
}

/* Dropdown text */
[data-baseweb="select"] span {
    color: #172033 !important;
}
[data-testid="stDataFrame"] { background: #ffffff !important; }
</style>
""", unsafe_allow_html=True)

# ----------------------------- DATABASE -----------------------------

def db_connection():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_key TEXT UNIQUE,
            title TEXT NOT NULL,
            brand TEXT DEFAULT '',
            category TEXT DEFAULT '',
            source TEXT DEFAULT '',
            url TEXT DEFAULT '',
            image_url TEXT DEFAULT '',
            price_current REAL NOT NULL,
            price_original REAL DEFAULT 0,
            discount_pct REAL DEFAULT 0,
            target_price REAL DEFAULT 0,
            rating REAL DEFAULT 0,
            availability TEXT DEFAULT 'Unknown',
            active INTEGER DEFAULT 1,
            added_at TEXT NOT NULL,
            checked_at TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            price REAL NOT NULL,
            recorded_at TEXT NOT NULL,
            FOREIGN KEY(product_id) REFERENCES products(id)
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            kind TEXT DEFAULT 'info',
            created_at TEXT NOT NULL,
            is_read INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """)


def get_setting(key: str, default=""):
    with db_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value):
    with db_connection() as conn:
        conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def rows_to_df(query, params=()):
    with db_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


def add_notification(product_id, title, message, kind="info"):
    with db_connection() as conn:
        conn.execute(
            "INSERT INTO notifications(product_id,title,message,kind,created_at) VALUES(?,?,?,?,?)",
            (product_id, title, message, kind, datetime.now().isoformat(timespec="seconds")),
        )


def add_product(title, price, brand="", category="", source="Manual", url="", image_url="", original=0, target=0, rating=0, availability="Unknown"):
    title = str(title).strip()
    if not title or float(price) <= 0:
        raise ValueError("Product name and a price greater than zero are required.")
    key = (url.strip() or f"manual:{re.sub(r'[^a-z0-9]+','-',title.lower())}:{source.lower()}")
    now = datetime.now().isoformat(timespec="seconds")
    original = float(original or price)
    discount = max(0.0, (original - float(price)) / original * 100) if original > 0 else 0.0
    with db_connection() as conn:
        existing = conn.execute("SELECT id FROM products WHERE product_key=?", (key,)).fetchone()
        if existing:
            product_id = existing["id"]
            conn.execute("""UPDATE products SET title=?,brand=?,category=?,source=?,url=?,image_url=?,price_current=?,price_original=?,discount_pct=?,target_price=?,rating=?,availability=?,active=1,checked_at=? WHERE id=?""",
                         (title, brand, category, source, url, image_url, float(price), original, discount, float(target or 0), float(rating or 0), availability, now, product_id))
        else:
            cur = conn.execute("""INSERT INTO products(product_key,title,brand,category,source,url,image_url,price_current,price_original,discount_pct,target_price,rating,availability,added_at,checked_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (key,title,brand,category,source,url,image_url,float(price),original,discount,float(target or 0),float(rating or 0),availability,now,now))
            product_id = cur.lastrowid
        conn.execute("INSERT INTO price_history(product_id,price,recorded_at) VALUES(?,?,?)", (product_id, float(price), now))
    return product_id


def import_legacy_csv():
    if not LEGACY_CSV.exists() or get_setting("legacy_import_done") == "yes":
        return
    try:
        data = pd.read_csv(LEGACY_CSV)
        imported = 0
        for _, row in data.iterrows():
            title = str(row.get("title", "")).strip()
            price = pd.to_numeric(row.get("price_current"), errors="coerce")
            if title and pd.notna(price) and price > 0:
                try:
                    add_product(title, float(price), str(row.get("brand", "") or ""), str(row.get("category", "") or ""), str(row.get("source", "CSV Import") or "CSV Import"), str(row.get("url", "") or ""), str(row.get("image_url", "") or ""), float(pd.to_numeric(row.get("price_original"), errors="coerce") or price), float(pd.to_numeric(row.get("target_price"), errors="coerce") or 0), float(pd.to_numeric(row.get("rating_score"), errors="coerce") or 0), str(row.get("availability", "Unknown") or "Unknown"))
                    imported += 1
                except Exception:
                    pass
        set_setting("legacy_import_done", "yes")
        if imported:
            add_notification(None, "Existing data imported", f"Imported {imported} products from ecommerce_dataset.csv.", "success")
    except Exception as exc:
        st.warning(f"Could not import the old CSV file: {exc}")

# ----------------------------- SCRAPER -----------------------------

def extract_product_details(url: str):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a complete product URL beginning with http:// or https://")
    try:
        response = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=20,
            allow_redirects=True,
        )
    except requests.Timeout as exc:
        raise ValueError("The shopping website took too long to respond. Please try again later or enter the product details manually.") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Could not connect to this product page: {exc}. Check your internet connection and URL.") from exc

    if response.status_code == 404:
        raise ValueError(
            "This product page returned 404 (Not Found). The URL may be incorrect, expired, "
            "or not a real product-page address. Open the product in your browser, copy its "
            "full product-page URL, and try again. You can also use 'Add manually'."
        )
    if response.status_code in (401, 403, 429):
        raise ValueError(
            f"The website blocked the automatic request (HTTP {response.status_code}). "
            "This is a restriction from the shopping website, not an application crash. "
            "Try again later or add the product manually."
        )
    if response.status_code >= 400:
        raise ValueError(
            f"The website returned HTTP {response.status_code}. Check the product URL "
            "or add the product manually."
        )

    soup = BeautifulSoup(response.text, "html.parser")
    title, image, price, original, rating, availability = None, "", None, None, 0, "Unknown"

    meta_title = soup.find("meta", property="og:title")
    if meta_title:
        title = meta_title.get("content")
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    meta_image = soup.find("meta", property="og:image")
    if meta_image:
        image = meta_image.get("content", "")

    def walk(obj):
        nonlocal title, image, price, original, rating, availability
        if isinstance(obj, list):
            for item in obj:
                walk(item)
        elif isinstance(obj, dict):
            typ = obj.get("@type", [])
            if isinstance(typ, str): typ = [typ]
            if "Product" in typ:
                title = title or obj.get("name")
                image_value = obj.get("image", "")
                if isinstance(image_value, list): image_value = image_value[0] if image_value else ""
                if isinstance(image_value, dict): image_value = image_value.get("url", "")
                image = image or str(image_value or "")
                offers = obj.get("offers", {})
                if isinstance(offers, list): offers = offers[0] if offers else {}
                if isinstance(offers, dict):
                    price = price or offers.get("price") or offers.get("lowPrice")
                    original = original or offers.get("highPrice")
                    availability = str(offers.get("availability", "Unknown")).split("/")[-1]
                agg = obj.get("aggregateRating", {})
                if isinstance(agg, dict): rating = agg.get("ratingValue", rating)
            if "@graph" in obj: walk(obj["@graph"])
    for script in soup.find_all("script", type="application/ld+json"):
        try: walk(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError): pass

    if price is None:
        for selector in [
            ("meta", {"property": "product:price:amount"}),
            ("meta", {"itemprop": "price"}),
        ]:
            tag = soup.find(*selector)
            if tag:
                price = tag.get("content") or tag.get("value") or tag.get_text(strip=True)
                if price: break
    if price is None:
        for tag in soup.find_all(attrs={"itemprop": "price"}):
            price = tag.get("content") or tag.get_text(strip=True)
            if price: break
    def number(value):
        if value is None: return None
        match = re.search(r"\d[\d,]*(?:\.\d+)?", str(value).replace("₹", ""))
        try: return float(match.group(0).replace(",", "")) if match else None
        except ValueError: return None
    price_n, original_n = number(price), number(original)
    if not title: title = parsed.netloc
    if price_n is None:
        raise ValueError("The site did not expose a readable price. You can still add the product by entering its price manually.")
    return {"title": str(title).strip(), "price": price_n, "original": original_n or price_n, "image": image, "rating": number(rating) or 0, "availability": availability}

# ----------------------------- NOTIFICATIONS -----------------------------

def get_secret_value(key, default=""):
    """Read a Streamlit secret safely; work even when secrets.toml does not exist."""
    try:
        value = st.secrets.get(key, default)
    except (FileNotFoundError, RuntimeError):
        value = default
    except Exception:
        # Streamlit raises StreamlitSecretNotFoundError when no secrets file exists.
        value = default
    if value in (None, ""):
        value = os.getenv(key, default)
    return value


def send_email(subject, body):
    host = get_secret_value("SMTP_HOST", "")
    try:
        port = int(get_secret_value("SMTP_PORT", "587"))
    except (TypeError, ValueError):
        port = 587
    username = get_secret_value("SMTP_USERNAME", "")
    password = get_secret_value("SMTP_PASSWORD", "")
    sender = get_secret_value("SMTP_FROM", username)
    recipient = get_setting("email_recipient", "")
    if not all([host, username, password, sender, recipient]):
        return False, "Email settings are incomplete. Add SMTP details and a recipient email in Settings."
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, sender, recipient
    message.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.starttls()
            server.login(username, password)
            server.send_message(message)
        return True, "Email sent"
    except Exception as exc:
        return False, f"Email error: {exc}"


def send_telegram(body):
    token = get_secret_value("TELEGRAM_BOT_TOKEN", "")
    chat_id = get_setting("telegram_chat_id", "")
    if not token or not chat_id:
        return False, "Telegram bot token or chat ID is missing in Settings/secrets."
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", data={"chat_id": chat_id, "text": body}, timeout=15)
        response.raise_for_status()
        if not response.json().get("ok"):
            return False, "Telegram API did not accept the message."
        return True, "Telegram message sent"
    except Exception as exc:
        return False, f"Telegram error: {exc}"


def notify_user(product_id, title, message, kind="deal"):
    add_notification(product_id, title, message, kind)
    if get_setting("notify_email", "yes") == "yes":
        send_email(f"Smart Price Tracker: {title}", message)
    if get_setting("notify_telegram", "yes") == "yes":
        send_telegram(f"🛒 {title}\n{message}")


def refresh_one_product(product_row):
    url = product_row["url"]
    if not url:
        return False, "No product URL saved"
    details = extract_product_details(url)
    old_price = float(product_row["price_current"])
    new_price = float(details["price"])
    now = datetime.now().isoformat(timespec="seconds")
    with db_connection() as conn:
        conn.execute("UPDATE products SET title=?,price_current=?,price_original=?,discount_pct=?,image_url=?,rating=?,availability=?,checked_at=? WHERE id=?",
                     (details["title"], new_price, details["original"], max(0, (details["original"]-new_price)/details["original"]*100) if details["original"] else 0, details["image"], details["rating"], details["availability"], now, product_row["id"]))
        conn.execute("INSERT INTO price_history(product_id,price,recorded_at) VALUES(?,?,?)", (product_row["id"], new_price, now))
    target = float(product_row["target_price"] or 0)
    if new_price < old_price:
        drop = (old_price-new_price)/old_price*100 if old_price else 0
        notify_user(product_row["id"], "Price dropped!", f"{details['title']} dropped from ₹{old_price:,.2f} to ₹{new_price:,.2f} ({drop:.1f}% lower).", "deal")
    if target > 0 and new_price <= target < old_price:
        notify_user(product_row["id"], "Your target price was reached!", f"{details['title']} is now ₹{new_price:,.2f}, at or below your target of ₹{target:,.2f}.", "success")
    return True, f"Updated {details['title']}"


def run_price_check():
    """Called by the background scheduler. Checks products with saved URLs."""
    with db_connection() as conn:
        products = conn.execute("SELECT * FROM products WHERE active=1 AND url IS NOT NULL AND url!=''").fetchall()
    for product in products:
        try:
            refresh_one_product(product)
        except Exception as exc:
            add_notification(product["id"], "Price check could not complete", f"Could not update {product['title']}: {exc}", "warning")


@st.cache_resource
def start_scheduler():
    if BackgroundScheduler is None:
        return None
    scheduler = BackgroundScheduler(daemon=True)
    interval = max(15, int(get_setting("check_interval_minutes", "60")))
    scheduler.add_job(run_price_check, "interval", minutes=interval, id="price_check", replace_existing=True, max_instances=1)
    scheduler.start()
    return scheduler


init_db()
import_legacy_csv()
scheduler = start_scheduler()

# ----------------------------- SIDEBAR -----------------------------
products = rows_to_df("SELECT * FROM products ORDER BY added_at DESC")
notifications_unread = rows_to_df("SELECT COUNT(*) AS n FROM notifications WHERE is_read=0")["n"].iloc[0]

st.sidebar.title("🛒 Smart Price Tracker")
st.sidebar.caption("Version 3.0 • Price intelligence")
page = st.sidebar.radio("NAVIGATION", [
    "🏠 Dashboard", "🔍 Product Explorer", "🛍️ Add / Discover Products",
    "📊 Product Comparison", "📉 Price History", "🎯 Best Deals",
    "🔔 Notifications", "⚙️ Settings", "📥 Download Data"
])
st.sidebar.divider()
st.sidebar.metric("Products tracked", len(products))
st.sidebar.metric("Unread notifications", int(notifications_unread))
if scheduler:
    st.sidebar.caption("Automatic URL checks are running in this app session.")
else:
    st.sidebar.caption("Install APScheduler to enable automatic scheduled checks.")
st.sidebar.caption("Only track websites that permit automated access.")

# ----------------------------- DASHBOARD -----------------------------
if page == "🏠 Dashboard":
    st.title("🛒 Smart Price Tracker 3.0")
    st.write("Track prices, receive alerts and find better shopping deals.")
    c1,c2,c3,c4 = st.columns(4)
    c1.metric("Products", len(products))
    c2.metric("Platforms", int(products["source"].nunique()) if not products.empty else 0)
    c3.metric("Average price", f"₹{products['price_current'].mean():,.0f}" if not products.empty else "₹0")
    c4.metric("Discounted products", int((products["discount_pct"] > 0).sum()) if not products.empty else 0)
    st.divider()
    if products.empty:
        st.info("Start by adding a product or importing your old ecommerce_dataset.csv file.")
    else:
        left,right = st.columns(2)
        with left:
            st.subheader("Products by category")
            category_data = products["category"].replace("", "Uncategorised").fillna("Uncategorised").value_counts().reset_index()
            category_data.columns = ["Category", "Products"]
            st.plotly_chart(px.pie(category_data, names="Category", values="Products", hole=.4, template="plotly_white"), use_container_width=True)
        with right:
            st.subheader("Current prices")
            chart = products.nlargest(10, "price_current")
            st.plotly_chart(px.bar(chart, x="title", y="price_current", title="10 highest-priced tracked products", template="plotly_white"), use_container_width=True)
        st.subheader("Recently tracked products")
        st.dataframe(products[["title","source","price_current","discount_pct","target_price","checked_at"]].head(10), use_container_width=True, hide_index=True)
    recent = rows_to_df("SELECT title,message,kind,created_at FROM notifications ORDER BY id DESC LIMIT 5")
    st.subheader("Recent notifications")
    if recent.empty: st.caption("No notifications yet.")
    else: st.dataframe(recent, use_container_width=True, hide_index=True)

# ----------------------------- PRODUCT EXPLORER -----------------------------
elif page == "🔍 Product Explorer":
    st.title("🔍 Product Explorer")
    search = st.text_input("Search by product, brand or category")
    view = products.copy()
    if search:
        mask = view["title"].astype(str).str.contains(search, case=False, na=False) | view["brand"].astype(str).str.contains(search, case=False, na=False) | view["category"].astype(str).str.contains(search, case=False, na=False)
        view = view[mask]
    if not view.empty:
        a,b = st.columns(2)
        categories = ["All"] + sorted([x for x in view["category"].dropna().unique() if x])
        selected_cat = a.selectbox("Category", categories)
        sources = ["All"] + sorted([x for x in view["source"].dropna().unique() if x])
        selected_source = b.selectbox("Platform", sources)
        if selected_cat != "All": view = view[view["category"] == selected_cat]
        if selected_source != "All": view = view[view["source"] == selected_source]
    st.write(f"Found **{len(view)}** products")
    st.dataframe(view, use_container_width=True, hide_index=True)

# ----------------------------- ADD / DISCOVER -----------------------------
elif page == "🛍️ Add / Discover Products":
    st.title("🛍️ Add or Discover a Product")
    tab1,tab2 = st.tabs(["Add manually", "Fetch from product URL"])
    with tab1:
        with st.form("manual_product_form"):
            title = st.text_input("Product name*")
            brand = st.text_input("Brand")
            category = st.text_input("Category")
            source = st.text_input("Shopping platform", value="Manual")
            url = st.text_input("Product URL (recommended for automatic tracking)")
            price = st.number_input("Current price (₹)*", min_value=0.0, step=100.0)
            original = st.number_input("Original price (₹)", min_value=0.0, step=100.0)
            target = st.number_input("Your target price (₹)", min_value=0.0, step=100.0)
            submitted = st.form_submit_button("Save product", use_container_width=True)
        if submitted:
            try:
                add_product(title,price,brand,category,source,url,original=original or price,target=target)
                st.success("Product saved. Add a product URL to enable automatic price checks.")
                st.rerun()
            except Exception as exc: st.error(str(exc))
    with tab2:
        st.info("Paste a direct product page URL. The tracker reads public product metadata where available. Some stores block requests or render prices with JavaScript.")
        product_url = st.text_input("Product page URL", key="discover_url", placeholder="https://store.example/product")
        if st.button("Fetch product details", type="primary"):
            try:
                if not product_url.strip():
                    raise ValueError("Paste a product page URL first.")
                details = extract_product_details(product_url.strip())
                st.session_state["fetched_product"] = details
                st.session_state["fetched_url"] = product_url
                st.success("Product details found. Review them below before saving.")
            except Exception as exc: st.error(str(exc))
        if "fetched_product" in st.session_state:
            d = st.session_state["fetched_product"]
            with st.form("confirm_fetched_product"):
                st.write(f"**Detected product:** {d['title']}")
                st.write(f"**Detected price:** ₹{d['price']:,.2f}")
                category2 = st.text_input("Category", key="fetched_category")
                source2 = st.text_input("Platform", value=urlparse(st.session_state["fetched_url"]).netloc, key="fetched_source")
                target2 = st.number_input("Target price (₹)", min_value=0.0, step=100.0, key="fetched_target")
                save = st.form_submit_button("Add to my tracker")
            if save:
                try:
                    add_product(d["title"],d["price"],category=category2,source=source2,url=st.session_state["fetched_url"],image_url=d["image"],original=d["original"],target=target2,rating=d["rating"],availability=d["availability"])
                    st.success("Product added and scheduled for future price checks.")
                    del st.session_state["fetched_product"]
                    st.rerun()
                except Exception as exc: st.error(str(exc))
    st.divider()
    st.subheader("Run a price check now")
    if st.button("🔄 Check all saved product URLs", type="primary"):
        with st.spinner("Checking products with saved URLs..."):
            run_price_check()
        st.success("Price check finished. Review the Notifications page for results.")
        st.rerun()

# ----------------------------- COMPARISON -----------------------------
elif page == "📊 Product Comparison":
    st.title("📊 Product Comparison")
    if products.empty: st.info("Add products first.")
    else:
        names = products["title"].tolist()
        selected = st.multiselect("Choose 2 or more products", names, default=names[:min(2,len(names))])
        compare = products[products["title"].isin(selected)]
        st.dataframe(compare[["title","source","price_current","price_original","discount_pct","rating","availability"]], use_container_width=True, hide_index=True)
        if not compare.empty:
            st.plotly_chart(px.bar(compare, x="title", y="price_current", color="source", title="Current price comparison", template="plotly_white"), use_container_width=True)
            best = compare.loc[compare["price_current"].idxmin()]
            st.success(f"Lowest listed price: {best['title']} at ₹{best['price_current']:,.2f} ({best['source']}).")

# ----------------------------- PRICE HISTORY -----------------------------
elif page == "📉 Price History":
    st.title("📉 Price History")
    history = rows_to_df("SELECT h.*,p.title,p.source FROM price_history h JOIN products p ON p.id=h.product_id ORDER BY h.recorded_at")
    if history.empty: st.info("Price history will appear after products are added and checked.")
    else:
        selected_title = st.selectbox("Select product", sorted(history["title"].unique()))
        data = history[history["title"] == selected_title]
        st.plotly_chart(px.line(data, x="recorded_at", y="price", markers=True, title=f"Price trend: {selected_title}", template="plotly_white"), use_container_width=True)
        low,high = st.columns(2)
        low.metric("Lowest recorded price", f"₹{data['price'].min():,.2f}")
        high.metric("Highest recorded price", f"₹{data['price'].max():,.2f}")
        st.dataframe(data, use_container_width=True, hide_index=True)

# ----------------------------- BEST DEALS -----------------------------
elif page == "🎯 Best Deals":
    st.title("🎯 Best Deals")
    if products.empty: st.info("No products available yet.")
    else:
        deals = products[products["discount_pct"] > 0].sort_values("discount_pct", ascending=False)
        if deals.empty: st.info("No discounts detected yet. Add original prices or track a product URL.")
        else:
            st.dataframe(deals[["title","source","price_current","price_original","discount_pct","rating","url"]], use_container_width=True, hide_index=True)
            st.plotly_chart(px.bar(deals.head(10), x="title", y="discount_pct", title="Top discounts (%)", template="plotly_white"), use_container_width=True)

# ----------------------------- NOTIFICATIONS -----------------------------
elif page == "🔔 Notifications":
    st.title("🔔 Notification Center")
    st.caption("In-app notifications are saved in your local database. Email and Telegram are sent when their settings are enabled and configured.")
    notices = rows_to_df("SELECT * FROM notifications ORDER BY id DESC LIMIT 200")
    if notices.empty: st.info("No notifications yet.")
    else:
        if st.button("Mark all as read"):
            with db_connection() as conn: conn.execute("UPDATE notifications SET is_read=1")
            st.rerun()
        for _, n in notices.iterrows():
            icon = "🟢" if n["kind"] == "success" else "🔥" if n["kind"] == "deal" else "⚠️" if n["kind"] == "warning" else "🔔"
            with st.container(border=True):
                st.markdown(f"**{icon} {n['title']}**  ·  {n['created_at']}")
                st.write(n["message"])
                if not int(n["is_read"]): st.caption("Unread")

# ----------------------------- SETTINGS -----------------------------
elif page == "⚙️ Settings":
    st.title("⚙️ Settings and Notification Setup")
    st.subheader("Notification preferences")
    email_on = st.toggle("Enable email notifications", get_setting("notify_email", "yes") == "yes")
    telegram_on = st.toggle("Enable Telegram notifications", get_setting("notify_telegram", "yes") == "yes")
    recipient = st.text_input("Email recipient", value=get_setting("email_recipient", ""), placeholder="you@example.com")
    chat_id = st.text_input("Telegram chat ID", value=get_setting("telegram_chat_id", ""), help="Get this from your Telegram bot conversation or /getUpdates response.")
    interval = st.number_input("Automatic price check interval (minutes)", min_value=15, max_value=1440, value=int(get_setting("check_interval_minutes", "60")), step=15)
    if st.button("Save notification settings"):
        set_setting("notify_email", "yes" if email_on else "no")
        set_setting("notify_telegram", "yes" if telegram_on else "no")
        set_setting("email_recipient", recipient.strip())
        set_setting("telegram_chat_id", chat_id.strip())
        set_setting("check_interval_minutes", int(interval))
        st.success("Settings saved. Restart the app to apply a changed automatic-check interval.")
    st.divider()
    st.subheader("Test notifications")
    if st.button("Send test notifications"):
        test_message = "This is a test from your Smart Price Tracker 3.0. Your notification connection is working."
        add_notification(None, "Test notification", test_message, "success")
        email_result = send_email("Smart Price Tracker test", test_message) if email_on else (False, "Email notifications are disabled")
        telegram_result = send_telegram(test_message) if telegram_on else (False, "Telegram notifications are disabled")
        st.success("In-app test notification created.")
        st.write("Email:", email_result[1])
        st.write("Telegram:", telegram_result[1])
    st.divider()
    st.subheader("Email configuration (SMTP)")
    st.markdown("Add the following values to `.streamlit/secrets.toml` (do not share this file or publish it to GitHub):")
    st.code('''SMTP_HOST = "smtp.gmail.com"\nSMTP_PORT = "587"\nSMTP_USERNAME = "your-email@gmail.com"\nSMTP_PASSWORD = "your-16-character-app-password"\nSMTP_FROM = "your-email@gmail.com"\nTELEGRAM_BOT_TOKEN = "your-bot-token"''', language="toml")
    st.warning("For Gmail, use a Google App Password with 2-Step Verification; do not use your normal Gmail password. Keep secrets private.")
    st.subheader("Telegram setup")
    st.markdown("1. Open Telegram and message **@BotFather**.\n2. Create a bot using `/newbot` and copy its token.\n3. Open your new bot and press Start.\n4. Get your chat ID (for example, use the Telegram Bot API getUpdates response) and enter it above.\n5. Put the bot token in `.streamlit/secrets.toml`.")
    st.info("In-app notifications work immediately without credentials. Email and Telegram will show a setup message (not a crash) until you create .streamlit/secrets.toml and add valid credentials.")

# ----------------------------- EXPORT -----------------------------
elif page == "📥 Download Data":
    st.title("📥 Download Data")
    product_export = rows_to_df("SELECT * FROM products ORDER BY id")
    history_export = rows_to_df("SELECT h.*,p.title FROM price_history h LEFT JOIN products p ON p.id=h.product_id ORDER BY h.id")
    notification_export = rows_to_df("SELECT * FROM notifications ORDER BY id")
    for label, data, filename in [
        ("Products", product_export, "smart_price_tracker_products.csv"),
        ("Price history", history_export, "smart_price_tracker_price_history.csv"),
        ("Notifications", notification_export, "smart_price_tracker_notifications.csv"),
    ]:
        st.subheader(label)
        st.write(f"Records: {len(data)}")
        st.download_button(f"Download {label} CSV", data.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", use_container_width=True)

st.sidebar.divider()
st.sidebar.caption("Built with Python • Streamlit • SQLite")
