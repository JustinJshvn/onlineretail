import re
import sqlite3
import threading
import tkinter as tk
import hashlib
import secrets  
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from tkinter import messagebox, ttk

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "ecommerce.db"
MONEY = Decimal("0.01")
MONEY_LIMIT = Decimal("99999999.99")
INT_MIN = -9223372036854775808
INT_MAX = 9223372036854775807
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS "User" (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    phone_number TEXT,
    user_role TEXT NOT NULL CHECK (user_role IN ('Buyer', 'Seller', 'Administrator'))
);

CREATE TABLE IF NOT EXISTS Buyer (
    buyer_id INTEGER PRIMARY KEY,
    shipping_address TEXT NOT NULL,
    FOREIGN KEY (buyer_id) REFERENCES "User"(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Seller (
    seller_id INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    bank_account_number TEXT NOT NULL,
    FOREIGN KEY (seller_id) REFERENCES "User"(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Administrator (
    admin_id INTEGER PRIMARY KEY,
    FOREIGN KEY (admin_id) REFERENCES "User"(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Category (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS Product (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    approved_by INTEGER,
    product_name TEXT NOT NULL,
    description TEXT,
    price TEXT NOT NULL,
    stock_quantity INTEGER NOT NULL DEFAULT 0,
    approval_status TEXT NOT NULL DEFAULT 'Pending' CHECK (approval_status IN ('Pending', 'Approved', 'Rejected')),
    FOREIGN KEY (seller_id) REFERENCES Seller(seller_id),
    FOREIGN KEY (category_id) REFERENCES Category(category_id),
    FOREIGN KEY (approved_by) REFERENCES Administrator(admin_id)
);

CREATE TABLE IF NOT EXISTS "Order" (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
    buyer_id INTEGER NOT NULL,
    seller_id INTEGER NOT NULL,
    order_date TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (buyer_id) REFERENCES Buyer(buyer_id),
    FOREIGN KEY (seller_id) REFERENCES Seller(seller_id)
);

CREATE TABLE IF NOT EXISTS Order_item (
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price_at_purchase TEXT NOT NULL,
    PRIMARY KEY (order_id, product_id),
    FOREIGN KEY (order_id) REFERENCES "Order"(order_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);

CREATE TABLE IF NOT EXISTS Payment (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    payment_method TEXT NOT NULL,
    amount_paid TEXT NOT NULL,
    payment_status TEXT NOT NULL DEFAULT 'Pending' CHECK (payment_status IN ('Pending', 'Completed', 'Failed')),
    FOREIGN KEY (order_id) REFERENCES "Order"(order_id)
);

CREATE TABLE IF NOT EXISTS Shipment (
    shipping_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE,
    tracking_number TEXT,
    shipping_address TEXT NOT NULL,
    shipping_status TEXT NOT NULL DEFAULT 'Preparing' CHECK (shipping_status IN ('Preparing', 'Shipped', 'Delivered')),
    FOREIGN KEY (order_id) REFERENCES "Order"(order_id)
);
"""

LOOKUPS = {
    "buyer_users": """
        SELECT user_id AS id, full_name || ' — ' || email AS label
        FROM "User" WHERE user_role = 'Buyer' ORDER BY user_id
    """,
    "seller_users": """
        SELECT user_id AS id, full_name || ' — ' || email AS label
        FROM "User" WHERE user_role = 'Seller' ORDER BY user_id
    """,
    "admin_users": """
        SELECT user_id AS id, full_name || ' — ' || email AS label
        FROM "User" WHERE user_role = 'Administrator' ORDER BY user_id
    """,
    "buyers": """
        SELECT b.buyer_id AS id, u.full_name || ' — ' || u.email AS label
        FROM Buyer b JOIN "User" u ON u.user_id = b.buyer_id
        ORDER BY b.buyer_id
    """,
    "sellers": """
        SELECT s.seller_id AS id, s.store_name || ' — ' || u.full_name AS label
        FROM Seller s JOIN "User" u ON u.user_id = s.seller_id
        ORDER BY s.seller_id
    """,
    "admins": """
        SELECT a.admin_id AS id, u.full_name || ' — ' || u.email AS label
        FROM Administrator a JOIN "User" u ON u.user_id = a.admin_id
        ORDER BY a.admin_id
    """,
    "categories": """
        SELECT category_id AS id, category_name AS label
        FROM Category ORDER BY category_id
    """,
    "products": """
        SELECT product_id AS id, product_name || ' (#' || product_id || ')' AS label
        FROM Product ORDER BY product_id
    """,
    "orders": """
        SELECT o.order_id AS id,
            'Order #' || o.order_id || ' — ' || bu.full_name || ' / ' || s.store_name AS label
        FROM "Order" o
        JOIN Buyer b ON b.buyer_id = o.buyer_id
        JOIN "User" bu ON bu.user_id = b.buyer_id
        JOIN Seller s ON s.seller_id = o.seller_id
        ORDER BY o.order_id
    """,
}

TABLES = [
    {
        "key": "users",
        "title": "Users",
        "singular": "User",
        "table": "User",
        "pk": ["user_id"],
        "columns": [
            {"name": "user_id", "label": "ID", "input": "auto"},
            {"name": "full_name", "label": "Full name", "input": "text", "required": True, "max_length": 100},
            {"name": "email", "label": "Email", "input": "text", "required": True, "max_length": 100},
            {"name": "password", "label": "Password", "input": "text", "required": True, "max_length": 255},
            {"name": "phone_number", "label": "Phone", "input": "text", "max_length": 20, "hint": "Optional."},
            {
                "name": "user_role",
                "label": "Role",
                "input": "choice",
                "required": True,
                "choices": ["Buyer", "Seller", "Administrator"],
                "hint": "Add the matching profile next.",
            },
        ],
    },
    {
        "key": "buyers",
        "title": "Buyers",
        "singular": "Buyer",
        "table": "Buyer",
        "pk": ["buyer_id"],
        "columns": [
            {
                "name": "buyer_id",
                "label": "User",
                "input": "lookup",
                "lookup": "buyer_users",
                "required": True,
                "unused": True,
                "hint": "Buyer only, once.",
            },
            {"name": "shipping_address", "label": "Shipping address", "input": "textarea", "required": True},
        ],
    },
    {
        "key": "sellers",
        "title": "Sellers",
        "singular": "Seller",
        "table": "Seller",
        "pk": ["seller_id"],
        "columns": [
            {
                "name": "seller_id",
                "label": "User",
                "input": "lookup",
                "lookup": "seller_users",
                "required": True,
                "unused": True,
                "hint": "Seller only, once.",
            },
            {"name": "store_name", "label": "Store name", "input": "text", "required": True, "max_length": 100},
            {
                "name": "bank_account_number",
                "label": "Bank account",
                "input": "text",
                "required": True,
                "max_length": 50,
            },
        ],
    },
    {
        "key": "administrators",
        "title": "Administrators",
        "singular": "Administrator",
        "table": "Administrator",
        "pk": ["admin_id"],
        "columns": [
            {
                "name": "admin_id",
                "label": "User",
                "input": "lookup",
                "lookup": "admin_users",
                "required": True,
                "unused": True,
                "hint": "Administrator only, once.",
            },
        ],
    },
    {
        "key": "categories",
        "title": "Categories",
        "singular": "Category",
        "table": "Category",
        "pk": ["category_id"],
        "columns": [
            {"name": "category_id", "label": "ID", "input": "auto"},
            {
                "name": "category_name",
                "label": "Name",
                "input": "text",
                "required": True,
                "max_length": 100,
            },
        ],
    },
    {
        "key": "products",
        "title": "Products",
        "singular": "Product",
        "table": "Product",
        "pk": ["product_id"],
        "columns": [
            {"name": "product_id", "label": "ID", "input": "auto"},
            {
                "name": "seller_id",
                "label": "Seller",
                "input": "lookup",
                "lookup": "sellers",
                "required": True,
                "hint": "Needs a seller.",
            },
            {
                "name": "category_id",
                "label": "Category",
                "input": "lookup",
                "lookup": "categories",
                "required": True,
                "hint": "Needs a category.",
            },
            {
                "name": "approved_by",
                "label": "Approved by",
                "input": "lookup",
                "lookup": "admins",
                "hint": "Optional.",
            },
            {"name": "product_name", "label": "Name", "input": "text", "required": True, "max_length": 150},
            {"name": "description", "label": "Description", "input": "textarea", "hint": "Optional."},
            {"name": "price", "label": "Price", "input": "decimal", "required": True},
            {
                "name": "stock_quantity",
                "label": "Stock",
                "input": "integer",
                "required": True,
                "default": "0",
            },
            {
                "name": "approval_status",
                "label": "Approval",
                "input": "choice",
                "required": True,
                "choices": ["Pending", "Approved", "Rejected"],
                "default": "Pending",
            },
        ],
    },
    {
        "key": "orders",
        "title": "Orders",
        "singular": "Order",
        "table": "Order",
        "pk": ["order_id"],
        "columns": [
            {"name": "order_id", "label": "ID", "input": "auto"},
            {
                "name": "buyer_id",
                "label": "Buyer",
                "input": "lookup",
                "lookup": "buyers",
                "required": True,
                "hint": "Needs a buyer.",
            },
            {
                "name": "seller_id",
                "label": "Seller",
                "input": "lookup",
                "lookup": "sellers",
                "required": True,
                "hint": "Needs a seller.",
            },
            {
                "name": "order_date",
                "label": "Order date",
                "input": "datetime",
                "hint": "Blank uses the current time.",
            },
        ],
    },
    {
        "key": "order-items",
        "title": "Order items",
        "singular": "Order item",
        "table": "Order_item",
        "pk": ["order_id", "product_id"],
        "columns": [
            {
                "name": "order_id",
                "label": "Order",
                "input": "lookup",
                "lookup": "orders",
                "required": True,
            },
            {
                "name": "product_id",
                "label": "Product",
                "input": "lookup",
                "lookup": "products",
                "required": True,
            },
            {"name": "quantity", "label": "Quantity", "input": "integer", "required": True},
            {
                "name": "unit_price_at_purchase",
                "label": "Unit price",
                "input": "decimal",
                "required": True,
                "hint": "Price for one unit.",
            },
        ],
    },
    {
        "key": "payments",
        "title": "Payments",
        "singular": "Payment",
        "table": "Payment",
        "pk": ["payment_id"],
        "columns": [
            {"name": "payment_id", "label": "ID", "input": "auto"},
            {"name": "order_id", "label": "Order", "input": "lookup", "lookup": "orders", "required": True},
            {
                "name": "payment_method",
                "label": "Method",
                "input": "text",
                "required": True,
                "max_length": 50,
            },
            {"name": "amount_paid", "label": "Amount", "input": "decimal", "required": True},
            {
                "name": "payment_status",
                "label": "Status",
                "input": "choice",
                "required": True,
                "choices": ["Pending", "Completed", "Failed"],
                "default": "Pending",
            },
        ],
    },
    {
        "key": "shipments",
        "title": "Shipments",
        "singular": "Shipment",
        "table": "Shipment",
        "pk": ["shipping_id"],
        "columns": [
            {"name": "shipping_id", "label": "ID", "input": "auto"},
            {
                "name": "order_id",
                "label": "Order",
                "input": "lookup",
                "lookup": "orders",
                "required": True,
                "unused": True,
                "hint": "One per order.",
            },
            {
                "name": "tracking_number",
                "label": "Tracking number",
                "input": "text",
                "max_length": 100,
                "hint": "Optional.",
            },
            {"name": "shipping_address", "label": "Shipping address", "input": "textarea", "required": True},
            {
                "name": "shipping_status",
                "label": "Status",
                "input": "choice",
                "required": True,
                "choices": ["Preparing", "Shipped", "Delivered"],
                "default": "Preparing",
            },
        ],
    },
]

TABLE_BY_KEY = {spec["key"]: spec for spec in TABLES}

_db_lock = threading.Lock()
_db_ready = False


def qident(name):
    if not IDENT.match(name):
        raise ValueError(name)
    return f'"{name}"'

def hash_password(password):
    salt = secrets.token_hex(16)

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        bytes.fromhex(salt),
        600000
    ).hex()

    return f"{salt}${hashed}"

def verify_password(password, stored_password):
    try:
        salt, stored_hash = stored_password.split("$")

        calculated_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            bytes.fromhex(salt),
            600000
        ).hex()

        return secrets.compare_digest(
            calculated_hash, stored_hash
        )

    except (ValueError, TypeError):
        return False

def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def seed(conn):
    users = [
        ("Maya Putri", "maya@shop.test", "admin123", "0811111111", "Administrator"),
        ("Siti Aminah", "siti@shop.test", "seller123", "0812222222", "Seller"),
        ("Budi Santoso", "budi@shop.test", "seller123", "0813333333", "Seller"),
        ("Andi Wijaya", "andi@mail.test", "buyer123", "0814444444", "Buyer"),
        ("Rina Kusuma", "rina@mail.test", "buyer123", None, "Buyer"),
    ]
    conn.executemany(
        'INSERT INTO "User" (full_name, email, password, phone_number, user_role) VALUES (?, ?, ?, ?, ?)',
        users,
    )

    def user_id(email):
        return conn.execute('SELECT user_id FROM "User" WHERE email = ?', (email,)).fetchone()[0]

    maya = user_id("maya@shop.test")
    siti = user_id("siti@shop.test")
    budi = user_id("budi@shop.test")
    andi = user_id("andi@mail.test")
    rina = user_id("rina@mail.test")

    conn.execute("INSERT INTO Administrator (admin_id) VALUES (?)", (maya,))
    conn.executemany(
        "INSERT INTO Seller (seller_id, store_name, bank_account_number) VALUES (?, ?, ?)",
        [(siti, "Siti Crafts", "1234567890"), (budi, "Budi Electronics", "0987654321")],
    )
    conn.executemany(
        "INSERT INTO Buyer (buyer_id, shipping_address) VALUES (?, ?)",
        [(andi, "Jl. Merdeka 10, Jakarta"), (rina, "Jl. Sudirman 5, Bandung")],
    )
    conn.executemany(
        "INSERT INTO Category (category_name) VALUES (?)",
        [("Electronics",), ("Clothing",), ("Home",)],
    )

    def category_id(name):
        return conn.execute(
            "SELECT category_id FROM Category WHERE category_name = ?", (name,)
        ).fetchone()[0]

    electronics = category_id("Electronics")
    clothing = category_id("Clothing")
    home = category_id("Home")
    conn.executemany(
        """
        INSERT INTO Product (
            seller_id, category_id, approved_by, product_name, description,
            price, stock_quantity, approval_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (budi, electronics, maya, "Wireless Mouse", "Black wireless mouse", "150000.00", 20, "Approved"),
            (budi, electronics, None, "USB Cable", "1 meter cable", "25000.00", 50, "Pending"),
            (siti, clothing, maya, "Cotton T-Shirt", "White, size M", "89000.00", 15, "Approved"),
            (siti, home, maya, "Desk Lamp", "Returned item", "120000.00", 0, "Rejected"),
        ],
    )

    def product_id(name):
        return conn.execute(
            "SELECT product_id FROM Product WHERE product_name = ?", (name,)
        ).fetchone()[0]

    mouse = product_id("Wireless Mouse")
    cable = product_id("USB Cable")
    shirt = product_id("Cotton T-Shirt")
    conn.executemany(
        'INSERT INTO "Order" (buyer_id, seller_id, order_date) VALUES (?, ?, ?)',
        [(andi, budi, "2026-12-01 10:00:00"), (rina, siti, "2026-12-10 15:30:00")],
    )
    order1 = conn.execute(
        'SELECT order_id FROM "Order" WHERE buyer_id = ? AND seller_id = ?', (andi, budi)
    ).fetchone()[0]
    order2 = conn.execute(
        'SELECT order_id FROM "Order" WHERE buyer_id = ? AND seller_id = ?', (rina, siti)
    ).fetchone()[0]
    conn.executemany(
        """
        INSERT INTO Order_item (order_id, product_id, quantity, unit_price_at_purchase)
        VALUES (?, ?, ?, ?)
        """,
        [(order1, mouse, 2, "150000.00"), (order2, shirt, 1, "89000.00")],
    )
    conn.executemany(
        """
        INSERT INTO Payment (order_id, payment_method, amount_paid, payment_status)
        VALUES (?, ?, ?, ?)
        """,
        [(order1, "Bank Transfer", "300000.00", "Completed"), (order2, "Cash", "89000.00", "Pending")],
    )
    conn.executemany(
        """
        INSERT INTO Shipment (order_id, tracking_number, shipping_address, shipping_status)
        VALUES (?, ?, ?, ?)
        """,
        [
            (order1, "TRK001", "Jl. Merdeka 10, Jakarta", "Shipped"),

        ],
    )

def migrate_passwords(conn):
    users = conn.execute(
        'SELECT user_id, password FROM "User"'
    ).fetchall()

    for user in users:
        password = user["password"]

        if not re.fullmatch(r"[0-9a-f]{32}\$[0-9a-f]{64}", password):
            hashed = hash_password(password)

            conn.execute(
                'UPDATE "User" SET password = ? WHERE user_id = ?',
                (hashed, user["user_id"])
            )


def ensure_db():
    global _db_ready
    if _db_ready and DB_PATH.exists():
        return
    with _db_lock:
        conn = connect()
        try:
            conn.executescript(SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            count = conn.execute('SELECT COUNT(*) FROM "User"').fetchone()[0]
            if count == 0:
                seed(conn)

            migrate_passwords(conn)

            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        _db_ready = True

def authenticate(email, password):
    conn = connect()

    try:
        user = conn.execute(
            'SELECT * FROM "User" WHERE email = ?',
            (email.strip(),)
        ).fetchone()

        if user is None:
            return None

        if not verify_password(password, user["password"]):
            return None

        return user

    finally:
        conn.close()
def register_user(full_name, email, password, phone_number,
                  role, shipping_address="", store_name="",
                  bank_account_number=""):

    full_name = full_name.strip()
    email = email.strip().lower()
    phone_number = phone_number.strip()
    shipping_address = shipping_address.strip()
    store_name = store_name.strip()
    bank_account_number = bank_account_number.strip()

    if not full_name or not email or not password:
        raise ValueError("Please fill in all required fields.")

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Invalid email address.")

    if len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")

    if role not in ("Buyer", "Seller"):
        raise ValueError("Invalid user role.")

    if role == "Buyer" and not shipping_address:
        raise ValueError("Shipping address is required.")

    if role == "Seller" and not (store_name and bank_account_number):
        raise ValueError("Store name and bank account number are required.")

    conn = connect()

    try:
        conn.execute("BEGIN IMMEDIATE")

        existing_user = conn.execute(
            'SELECT user_id FROM "User" WHERE LOWER(email) = ?',
            (email,)
        ).fetchone()

        if existing_user:
            raise ValueError("Email is already registered.")

        cursor = conn.execute(
            '''
            INSERT INTO "User"
            (full_name, email, password, phone_number, user_role)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (full_name, email, hash_password(password),
            phone_number or None, role)
        )

        user_id = cursor.lastrowid

        if role == "Buyer":
            conn.execute(
                '''
                INSERT INTO Buyer (buyer_id, shipping_address)
                VALUES (?, ?)
                ''',
                (user_id, shipping_address)
            )

        elif role == "Seller":
            conn.execute(
                '''
                INSERT INTO Seller
                (seller_id, store_name, bank_account_number)
                VALUES (?, ?, ?)
                ''',
                (user_id, store_name, bank_account_number)
            )

        conn.commit()
        return user_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def form_columns(spec, mode):
    columns = []
    for col in spec["columns"]:
        if col["input"] == "auto":
            continue
        if mode == "edit" and col["name"] in spec["pk"]:
            continue
        columns.append(col)
    return columns


def can_edit(spec):
    return bool(form_columns(spec, "edit"))


def column_map(spec):
    return {col["name"]: col for col in spec["columns"]}


def lookup_rows(db, name):
    return db.execute(LOOKUPS[name]).fetchall()


def lookup_map(db, name):
    return {row["id"]: row["label"] for row in lookup_rows(db, name)}


def options_for(db, spec, col, keep_ids):
    options = [{"id": row["id"], "label": row["label"]} for row in lookup_rows(db, col["lookup"])]
    if col.get("unused"):
        used = {
            row[0]
            for row in db.execute(
                f'SELECT {qident(col["name"])} FROM {qident(spec["table"])}'
            )
        }
        keep = set(keep_ids)
        options = [opt for opt in options if opt["id"] not in used or opt["id"] in keep]
    return options


def display_text(value, col, maps):
    if col["name"] == "password":
        return "********"
    
    if value is None or value == "":
        return "—"
    if col["input"] == "lookup":
        return maps.get(col["lookup"], {}).get(value, f"#{value}")
    if col["input"] == "decimal":
        try:
            return f"{Decimal(str(value)).quantize(MONEY):,.2f}"
        except InvalidOperation:
            return str(value)
    return str(value)


def load_maps(db, spec):
    maps = {}
    for col in spec["columns"]:
        lookup = col.get("lookup")
        if lookup and lookup not in maps:
            maps[lookup] = lookup_map(db, lookup)
    return maps


def parse_pk(spec, pkpath):
    parts = str(pkpath).split("/")
    if len(parts) != len(spec["pk"]) or not all(re.fullmatch(r"\d+", part) for part in parts):
        return None
    return [int(part) for part in parts]


def pk_path(row, spec):
    return "/".join(str(row[name]) for name in spec["pk"])


def fetch_row(db, spec, pk_values):
    where = " AND ".join(f"{qident(name)} = ?" for name in spec["pk"])
    row = db.execute(
        f"SELECT * FROM {qident(spec['table'])} WHERE {where}",
        pk_values,
    ).fetchone()
    if row is None:
        return None
    return row


def values_from_row(row, spec):
    values = {}
    for col in form_columns(spec, "edit"):

        if col["name"] == "password":
            values[col["name"]] = ""
            continue

        raw = row[col["name"]]
        if raw is None:
            values[col["name"]] = ""
        elif col["input"] == "datetime":
            values[col["name"]] = str(raw).replace("T", " ")[:16]
        elif col["input"] == "decimal":
            values[col["name"]] = format(Decimal(str(raw)).quantize(MONEY), "f")
        else:
            values[col["name"]] = str(raw)
    return values


def keep_ids_for(col, *value_sets):
    kept = []
    for values in value_sets:
        raw = str(values.get(col["name"], "")).strip()
        if raw.isdigit():
            kept.append(int(raw))
    return kept


def parse_submission(spec, values, mode, db, saved_values):
    errors = []
    cleaned = {}
    for col in form_columns(spec, mode):
        raw = values.get(col["name"], "").strip()
        label = col["label"]
        kind = col["input"]

        if col["name"] == "password":
            raw = values.get(col["name"], "")

            if mode == "edit" and raw == "":
                continue

            if len(raw) < 8:
                errors.append(
                    "Password must contain at least 8 characters."
                )
            else:
                cleaned[col["name"]] = hash_password(raw)

            continue

        if kind == "choice":
            if raw not in col["choices"]:
                errors.append(f"{label} is not a valid choice.")
            else:
                cleaned[col["name"]] = raw
            continue
        if kind == "lookup":
            keep = keep_ids_for(col, saved_values, values) if col.get("unused") else []
            allowed = {opt["id"] for opt in options_for(db, spec, col, keep)}
            if raw == "":
                if col.get("required"):
                    errors.append(f"{label} is required.")
                else:
                    cleaned[col["name"]] = None
            elif not raw.isdigit() or int(raw) not in allowed:
                errors.append(f"Choose a valid {label.lower()}.")
            else:
                cleaned[col["name"]] = int(raw)
            continue
        if raw == "":
            if col.get("required"):
                errors.append(f"{label} is required.")
            elif kind == "datetime" and mode == "add":
                continue
            else:
                cleaned[col["name"]] = None
            continue
        if kind in ("text", "textarea"):
            limit = col.get("max_length")
            if limit and len(raw) > limit:
                errors.append(f"{label} must be {limit} characters or fewer.")
            else:
                cleaned[col["name"]] = raw
            continue
        if kind == "integer":
            if not re.fullmatch(r"-?\d+", raw):
                errors.append(f"{label} must be a whole number.")
            else:
                number = int(raw)
                if number < INT_MIN or number > INT_MAX:
                    errors.append(f"{label} is too large.")
                else:
                    cleaned[col["name"]] = number
            continue
        if kind == "decimal":
            try:
                number = Decimal(raw)
                if not number.is_finite():
                    raise InvalidOperation
                number = number.quantize(MONEY, rounding=ROUND_HALF_UP)
            except InvalidOperation:
                errors.append(f"{label} must be a number with up to 2 decimal places.")
                continue
            if number.copy_abs() > MONEY_LIMIT:
                errors.append(f"{label} must be between -99999999.99 and 99999999.99.")
            else:
                cleaned[col["name"]] = format(number, "f")
            continue
        if kind == "datetime":
            text = raw.replace("T", " ")
            if len(text) == 16:
                text += ":00"
            try:
                datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                errors.append(f"{label} is not a valid date and time.")
            else:
                cleaned[col["name"]] = text
            continue
        errors.append(f"{label} could not be read.")
    return errors, cleaned


def insert_row(db, spec, cleaned):
    names = list(cleaned)
    sql = (
        f"INSERT INTO {qident(spec['table'])} "
        f"({', '.join(qident(name) for name in names)}) "
        f"VALUES ({', '.join('?' for _ in names)})"
    )
    db.execute(sql, [cleaned[name] for name in names])


def update_row(db, spec, cleaned, pk_values):
    names = list(cleaned)
    if not names:
        return
    assignments = ", ".join(f"{qident(name)} = ?" for name in names)
    where = " AND ".join(f"{qident(name)} = ?" for name in spec["pk"])
    db.execute(
        f"UPDATE {qident(spec['table'])} SET {assignments} WHERE {where}",
        [cleaned[name] for name in names] + pk_values,
    )


def friendly_error(exc):
    message = str(exc)
    if "UNIQUE" in message:
        if "email" in message:
            return "That email is already used."
        if "category_name" in message:
            return "That category name is already used."
        if "Shipment.order_id" in message:
            return "That order already has a shipment."
        if "Buyer.buyer_id" in message:
            return "That user is already a buyer."
        if "Seller.seller_id" in message:
            return "That user is already a seller."
        if "Administrator.admin_id" in message:
            return "That user is already an administrator."
        if "Order_item" in message:
            return "That order already includes that product."
        return "That value is already used."
    if "FOREIGN KEY" in message:
        return (
            "This change is blocked because another table still uses this row, "
            "or the linked record does not exist."
        )
    if "CHECK" in message:
        return "One of the values is not allowed."
    if "NOT NULL" in message:
        return "A required value is missing."
    return "The database rejected this change."


def fields_for(db, spec, mode, values, saved_values):
    fields = []
    for col in form_columns(spec, mode):
        field = {
            "name": col["name"],
            "label": col["label"],
            "input": col["input"],
            "required": col.get("required", False),
            "hint": col.get("hint", ""),
            "max_length": col.get("max_length"),
            "value": values.get(col["name"], ""),
            "choices": col.get("choices", []),
        }
        if col["input"] == "lookup":
            keep = keep_ids_for(col, saved_values, values) if col.get("unused") else []
            field["options"] = [
                {"id": str(opt["id"]), "label": opt["label"]}
                for opt in options_for(db, spec, col, keep)
            ]
        fields.append(field)
    return fields


def pk_info(row, spec, maps):
    info = []
    by_name = column_map(spec)
    for name in spec["pk"]:
        col = by_name[name]
        info.append((col["label"], display_text(row[name], col, maps)))
    return info


def list_rows(db, spec, query, current_user):
    maps = load_maps(db, spec)
    order = ", ".join(qident(name) for name in spec["pk"])

    role = current_user["user_role"]
    user_id = current_user["user_id"]
    table = spec["table"]

    if table not in ROLE_PERMISSIONS.get(role, []):
        return [], 0

    where = ""
    params = []

    if role == "Buyer":
        if table == "Product":
            where = "WHERE approval_status = 'Approved'"

        elif table == "Order":
            where = "WHERE buyer_id = ?"
            params = [user_id]

        elif table in ("Order_item", "Payment", "Shipment"):
            where = """
                WHERE order_id IN (
                    SELECT order_id FROM "Order"
                    WHERE buyer_id = ?
                )
            """
            params = [user_id]

    elif role == "Seller":
        if table == "Product":
            where = "WHERE seller_id = ?"
            params = [user_id]

        elif table == "Order":
            where = "WHERE seller_id = ?"
            params = [user_id]

        elif table in ("Order_item", "Payment", "Shipment"):
            where = """
                WHERE order_id IN (
                    SELECT order_id FROM "Order"
                    WHERE seller_id = ?
                )
            """
            params = [user_id]

    stored = db.execute(
        f"SELECT * FROM {qident(table)} {where} ORDER BY {order}",
        params
    ).fetchall()

    rows = []
    needle = query.lower()

    for stored_row in stored:
        cells = []
        haystack = []

        for col in spec["columns"]:
            text = display_text(stored_row[col["name"]], col, maps)
            cells.append({"text": text, "kind": col["input"]})

            if col["name"] == "password":
                continue

            haystack.append(text)
            haystack.append(
                "" if stored_row[col["name"]] is None
                else str(stored_row[col["name"]])
            )

        if needle and needle not in " ".join(haystack).lower():
            continue

        rows.append({
            "pk": pk_path(stored_row, spec),
            "cells": cells
        })

    return rows, len(stored)

def product_form_spec(spec, role):
    names = ({"category_id", "product_name", "description", "price", "stock_quantity"}
             if role == "Seller" else {"approval_status"})
    return dict(spec, columns=[c for c in spec["columns"] if c["name"] in names or c["name"] in spec["pk"]])


def save_product(db, user, mode, values, pk_values=None):
    role = user["user_role"]
    uid = user["user_id"]
    spec = TABLE_BY_KEY["products"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if role == "Seller" and mode in ("add", "edit"):
            if set(values) != {"category_id", "product_name", "description", "price", "stock_quantity"}:
                raise ValueError("Invalid product fields.")
            if Decimal(values["price"]) <= 0 or values["stock_quantity"] < 0:
                raise ValueError("Price must be positive and stock cannot be negative.")
            cleaned = dict(values, approval_status="Pending", approved_by=None)
            if mode == "add":
                insert_row(db, spec, dict(cleaned, seller_id=uid))
            else:
                row = fetch_row(db, spec, pk_values)
                if row is None or row["seller_id"] != uid:
                    raise ValueError("You can only edit your own products.")
                update_row(db, spec, cleaned, pk_values)
        elif role == "Administrator" and mode == "edit":
            if set(values) != {"approval_status"} or values["approval_status"] not in ("Pending", "Approved", "Rejected"):
                raise ValueError("Invalid approval status.")
            row = fetch_row(db, spec, pk_values)
            if row is None:
                raise ValueError("Product not found.")
            status = values["approval_status"]
            if status == "Approved" and (Decimal(row["price"]) <= 0 or row["stock_quantity"] < 0):
                raise ValueError("Invalid product price or stock.")
            update_row(db, spec, dict(approval_status=status, approved_by=None if status == "Pending" else uid), pk_values)
        else:
            raise ValueError("Access denied.")


def order_total(db, oid):
    rows = db.execute("SELECT quantity, unit_price_at_purchase FROM Order_item WHERE order_id=?", (oid,)).fetchall()
    if not rows:
        raise ValueError("Order has no items.")
    return sum((Decimal(r[1])*r[0] for r in rows), Decimal(0))


def create_order(db, user, items):
    if user["user_role"] != "Buyer" or not items:
        raise ValueError("Buyer and at least one product required.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        products = []
        for pid, qty in items.items():
            row = db.execute("SELECT * FROM Product WHERE product_id=?", (pid,)).fetchone()
            if not row or row["approval_status"] != "Approved" or type(qty) is not int or qty <= 0 or qty > row["stock_quantity"] or Decimal(row["price"]) <= 0:
                raise ValueError("Invalid product, quantity or insufficient stock.")
            products.append((row, qty))
        sellers = {r["seller_id"] for r,q in products}
        if len(sellers) != 1:
            raise ValueError("All products must belong to one seller.")
        oid = db.execute('INSERT INTO "Order" (buyer_id,seller_id) VALUES (?,?)', (user["user_id"], sellers.pop())).lastrowid
        for r,q in products:
            db.execute("INSERT INTO Order_item VALUES (?,?,?,?)", (oid,r["product_id"],q,r["price"]))
            db.execute("UPDATE Product SET stock_quantity=stock_quantity-? WHERE product_id=?", (q,r["product_id"]))
        return oid


def completed(db, oid):
    return db.execute("SELECT 1 FROM Payment WHERE order_id=? AND payment_status='Completed'", (oid,)).fetchone() is not None


def save_transaction(db, user, table, mode, values, pk):
    role, uid = user["user_role"], user["user_id"]
    spec = next(x for x in TABLES if x["table"] == table)
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = fetch_row(db,spec,pk) if mode == "edit" else None
        if mode == "edit" and old is None:
            raise ValueError("Record not found.")
        oid = old["order_id"] if old else values.get("order_id")
        order = db.execute('SELECT * FROM "Order" WHERE order_id=?',(oid,)).fetchone()
        if not order:
            raise ValueError("Order not found.")
        if table == "Payment" and role == "Buyer" and mode == "add" and order["buyer_id"] == uid:
            if completed(db,oid) or db.execute("SELECT 1 FROM Payment WHERE order_id=? AND payment_status='Pending'",(oid,)).fetchone():
                raise ValueError("Order already has a pending or completed payment.")
            insert_row(db,spec,dict(order_id=oid,payment_method=values["payment_method"],amount_paid=str(order_total(db,oid)),payment_status="Pending"))
        elif table == "Payment" and role == "Administrator" and mode == "edit":
            status = values["payment_status"]
            if old["payment_status"] != "Pending" or status not in ("Completed","Failed"):
                raise ValueError("Only pending payments can be completed or failed.")
            if status == "Completed" and (completed(db,oid) or Decimal(old["amount_paid"]) != order_total(db,oid)):
                raise ValueError("Duplicate payment or incorrect amount.")
            update_row(db,spec,dict(payment_status=status),pk)
        elif table == "Shipment" and role == "Seller" and order["seller_id"] == uid:
            if not completed(db,oid):
                raise ValueError("Payment must be verified first.")
            if mode == "add":
                address = db.execute("SELECT shipping_address FROM Buyer WHERE buyer_id=?",(order["buyer_id"],)).fetchone()[0]
                insert_row(db,spec,dict(order_id=oid,shipping_address=address,shipping_status="Preparing",tracking_number=values.get("tracking_number")))
            else:
                status = values["shipping_status"]
                stages = ["Preparing","Shipped","Delivered"]
                if stages.index(status) not in (stages.index(old["shipping_status"]), stages.index(old["shipping_status"])+1):
                    raise ValueError("Invalid shipment status transition.")
                if status != "Preparing" and not values.get("tracking_number"):
                    raise ValueError("Tracking number required.")
                update_row(db,spec,dict(shipping_status=status,tracking_number=values.get("tracking_number")),pk)
        else:
            raise ValueError("Access denied.")


def transaction_spec(spec, role, mode):
    if spec["table"] == "Payment":
        names = {"order_id","payment_method"} if mode == "add" else {"payment_status"}
    else:
        names = {"order_id","tracking_number"} if mode == "add" else {"tracking_number","shipping_status"}
    return dict(spec,columns=[c for c in spec["columns"] if c["name"] in names or c["name"] in spec["pk"]])


class OrderDialog(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Create order - one seller per order")
        self.transient(master)
        self.grab_set()
        self.master_app = master
        self.items = {}
        rows = master.db.execute("SELECT * FROM Product WHERE approval_status='Approved' AND stock_quantity>0 ORDER BY seller_id,product_id").fetchall()
        self.products = {f"#{r['product_id']} {r['product_name']} | Seller #{r['seller_id']} | {r['price']} | Stock {r['stock_quantity']}":r['product_id'] for r in rows}
        self.choice = ttk.Combobox(self,values=list(self.products),state="readonly",width=75)
        self.choice.pack(padx=12,pady=8)
        self.qty = ttk.Entry(self); self.qty.insert(0,"1"); self.qty.pack()
        ttk.Button(self,text="Add / update item",command=self.add).pack(pady=5)
        self.cart = tk.Listbox(self,width=75,height=8); self.cart.pack(padx=12)
        ttk.Button(self,text="Clear cart",command=self.clear).pack(pady=5)
        ttk.Button(self,text="Confirm order",command=self.save).pack(pady=8)
    def clear(self):
        self.items.clear(); self.cart.delete(0,"end")
    def add(self):
        try:
            pid=self.products[self.choice.get()]; qty=int(self.qty.get())
            if qty<=0: raise ValueError()
        except (KeyError,ValueError):
            messagebox.showerror("Invalid item","Select a product and positive quantity.",parent=self); return
        self.items[pid]=qty
        self.cart.delete(0,"end")
        for label,p in self.products.items():
            if p in self.items: self.cart.insert("end",f"{label} x {self.items[p]}")
    def save(self):
        try:
            oid=create_order(self.master_app.db,self.master_app.current_user,self.items)
        except (ValueError,sqlite3.Error) as exc:
            messagebox.showerror("Order failed",str(exc),parent=self); return
        self.master_app.reload(); self.master_app.set_status(f"Order #{oid} created."); self.destroy()


class RecordDialog(tk.Toplevel):
    def __init__(self, master, spec, mode, pk_values=None):
        super().__init__(master)
        if not master.can_write(spec, mode, pk_values):
            self.destroy()
            return
        self.master_app = master
        self.spec = product_form_spec(spec, master.role) if spec["table"] == "Product" else spec
        if spec["table"] in ("Payment", "Shipment"):
            self.spec = transaction_spec(spec, master.role, mode)
        spec = self.spec
        self.mode = mode
        self.pk_values = pk_values
        self.db = master.db
        self.readers = {}
        singular = spec["singular"]
        self.title("Add " + singular if mode == "add" else "Edit " + singular)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self.configure(padx=16, pady=12)

        row = None
        saved = {}
        if mode == "edit":
            row = fetch_row(self.db, spec, pk_values)
            if row is None:
                messagebox.showerror(
                    "Missing row",
                    f"That {singular.lower()} was already deleted.",
                    parent=master,
                )
                self.destroy()
                return
            saved = values_from_row(row, spec)

        self.error_label = ttk.Label(self, text="", foreground="#8f1d1d", wraplength=460, justify="left")
        self.error_label.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        form = ttk.Frame(self)
        form.grid(row=2, column=0, sticky="ew")
        if mode == "edit":
            info = ttk.Frame(self)
            info.grid(row=0, column=0, sticky="ew", pady=(0, 10))
            maps = load_maps(self.db, spec)
            for index, (label, value) in enumerate(pk_info(row, spec, maps)):
                ttk.Label(info, text=label, foreground="#5e584f").grid(row=0, column=index, padx=(0, 18), sticky="w")
                ttk.Label(info, text=value).grid(row=1, column=index, padx=(0, 18), sticky="w")
            values = saved
        else:
            values = {col["name"]: col.get("default", "") for col in form_columns(spec, "add")}

        for row_index, col in enumerate(form_columns(spec, mode)):
            self.add_field(form, row_index, col, values, saved)

        buttons = ttk.Frame(self)
        buttons.grid(row=3, column=0, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(buttons, text="Save", command=self.save).grid(row=0, column=1)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.update_idletasks()
        self.geometry(f"+{master.winfo_rootx() + 70}+{master.winfo_rooty() + 50}")

    def add_field(self, form, row_index, col, values, saved):
        text = col["label"] + (" *" if col.get("required") else "")
        ttk.Label(form, text=text).grid(row=row_index, column=0, sticky="nw", pady=(4, 8))
        holder = ttk.Frame(form)
        holder.grid(row=row_index, column=1, sticky="ew", padx=(12, 0), pady=(0, 8))
        current = values.get(col["name"], "")
        kind = col["input"]
        if kind == "textarea":
            widget = tk.Text(holder, width=48, height=4, wrap="word", font=("Segoe UI", 10))
            widget.insert("1.0", current)
            widget.grid(row=0, column=0, sticky="ew")
            self.readers[col["name"]] = lambda widget=widget: widget.get("1.0", "end-1c")
        elif kind == "choice":
            widget = ttk.Combobox(holder, width=46, state="readonly")
            widget["values"] = col["choices"]
            widget.set(current or col.get("default", col["choices"][0]))
            widget.grid(row=0, column=0, sticky="ew")
            self.readers[col["name"]] = lambda widget=widget: widget.get()
        elif kind == "lookup":
            widget = ttk.Combobox(holder, width=46, state="readonly")
            keep = keep_ids_for(col, saved, values) if col.get("unused") else []
            labels = [""]
            ids = {"": ""}
            for opt in options_for(self.db, self.spec, col, keep):
                if col["name"] == "order_id" and self.master_app.role in ("Buyer", "Seller"):
                    owner = "buyer_id" if self.master_app.role == "Buyer" else "seller_id"
                    if not self.db.execute(f'SELECT 1 FROM "Order" WHERE order_id=? AND {owner}=?', (opt["id"], self.master_app.user_id)).fetchone():
                        continue
                label = opt["label"]
                if label in ids:
                    label = f"{label} (#{opt['id']})"
                labels.append(label)
                ids[label] = str(opt["id"])
            widget["values"] = labels
            selected = ""
            for label, ident in ids.items():
                if ident == str(current):
                    selected = label
                    break
            widget.set(selected)
            widget.grid(row=0, column=0, sticky="ew")
            self.readers[col["name"]] = lambda widget=widget, ids=ids: ids.get(widget.get(), "")
        else:
            widget = ttk.Entry(
                holder,
                width=48,
                show="*" if col["name"] == "password" else ""
            )
            widget.insert(0, current)
            widget.grid(row=0, column=0, sticky="ew")
            self.readers[col["name"]] = lambda widget=widget: widget.get()
        if col.get("hint"):
            ttk.Label(holder, text=col["hint"], foreground="#5e584f").grid(row=1, column=0, sticky="w")

    def save(self):
        if not self.master_app.can_write(self.spec, self.mode, self.pk_values):
            messagebox.showerror("Access denied", "You cannot modify this table.", parent=self)
            return
        posted = {
            name: reader() if name == "password" else reader().strip()
            for name, reader in self.readers.items()
        }
        saved = {}
        if self.mode == "edit":
            row = fetch_row(self.db, self.spec, self.pk_values)
            if row is None:
                messagebox.showerror(
                    "Missing row",
                    f"That {self.spec['singular'].lower()} was already deleted.",
                    parent=self,
                )
                self.destroy()
                return
            saved = values_from_row(row, self.spec)
        errors, cleaned = parse_submission(self.spec, posted, self.mode, self.db, saved)
        if errors:
            self.error_label.configure(text="\n".join(errors))
            return
        try:
            if self.spec["table"] == "Product":
                save_product(self.db, self.master_app.current_user, self.mode, cleaned, self.pk_values)
            elif self.spec["table"] in ("Payment", "Shipment"):
                save_transaction(self.db, self.master_app.current_user, self.spec["table"], self.mode, cleaned, self.pk_values)
            elif self.mode == "add":
                insert_row(self.db, self.spec, cleaned)
            else:
                update_row(self.db, self.spec, cleaned, self.pk_values)
            self.db.commit()
        except ValueError as exc:
            self.db.rollback()
            self.error_label.configure(text=str(exc))
            return
        except sqlite3.IntegrityError as exc:
            self.db.rollback()
            self.error_label.configure(text=friendly_error(exc))
            return
        verb = "added" if self.mode == "add" else "updated"
        self.master_app.reload()
        self.master_app.set_status(f"{self.spec['singular']} {verb}.")
        self.destroy()

class RegisterApp(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)

        self.title("Create Account")
        self.geometry("450x620")
        self.resizable(False, False)

        self.transient(parent)
        self.grab_set()

        ttk.Label(
            self,
            text="Create Account",
            font=("Segoe UI", 22, "bold")
        ).pack(pady=20)

        self.entries = {}

        for field in ["Full Name", "Email", "Password",
                    "Phone Number"]:

            ttk.Label(self, text=field).pack()

            entry = ttk.Entry(
                self,
                width=40,
                show="*" if field == "Password" else ""
            )

            entry.pack(pady=(5, 10))
            self.entries[field] = entry

        ttk.Label(self, text="Select Role").pack()

        self.role = tk.StringVar(value="Buyer")

        self.role_box = ttk.Combobox(
            self,
            textvariable=self.role,
            values=["Buyer", "Seller"],
            state="readonly",
            width=37
        )

        self.role_box.pack(pady=5)

        self.role_box.bind(
            "<<ComboboxSelected>>",
            self.update_role_fields
        )

        self.role_frame = ttk.Frame(self)
        self.role_frame.pack(pady=10)

        self.update_role_fields()

        ttk.Button(
            self,
            text="Register",
            command=self.register
        ).pack(pady=15, ipadx=50, ipady=5)

    def update_role_fields(self, event=None):
        for widget in self.role_frame.winfo_children():
            widget.destroy()

        self.role_entries = {}

        if self.role.get() == "Buyer":
            fields = ["Shipping Address"]
        else:
            fields = ["Store Name", "Bank Account Number"]

        for field in fields:
            ttk.Label(
                self.role_frame,
                text=field
            ).pack()

            entry = ttk.Entry(self.role_frame, width=40)
            entry.pack(pady=(5, 10))

            self.role_entries[field] = entry

    def register(self):
        try:
            register_user(
                full_name=self.entries["Full Name"].get(),
                email=self.entries["Email"].get(),
                password=self.entries["Password"].get(),
                phone_number=self.entries["Phone Number"].get(),
                role=self.role.get(),
                shipping_address=self.get_role_value("Shipping Address"),
                store_name=self.get_role_value("Store Name"),
                bank_account_number=self.get_role_value("Bank Account Number")
            )

            messagebox.showinfo(
                "Success",
                "Account registered successfully!",
                parent=self
            )

            self.destroy()

        except ValueError as error:
            messagebox.showerror(
                "Registration Failed",
                str(error),
                parent=self
            )

        except sqlite3.Error:
            messagebox.showerror(
                "Database Error",
                "Unable to register account.",
                parent=self
            )

    def get_role_value(self, field):
        if field in self.role_entries:
            return self.role_entries[field].get()

        return ""
    
class LoginApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Online Retail Store - Login")
        self.geometry("450x400")
        self.resizable(False, False)
        self.configure(bg="#f1f5f9")

        self.user = None

        tk.Label(
            self,
            text="Online Retail Store",
            font=("Segoe UI", 22, "bold"),
            bg="#f1f5f9",
            fg="#172b45"
        ).pack(pady=(35, 5))

        tk.Label(
            self,
            text="Sign in to your account",
            font=("Segoe UI", 11),
            bg="#f1f5f9"
        ).pack(pady=(0, 25))

        tk.Label(
            self,
            text="Email",
            bg="#f1f5f9"
        ).pack()

        self.email = ttk.Entry(self, width=40)
        self.email.pack(pady=(5, 15))

        tk.Label(
            self,
            text="Password",
            bg="#f1f5f9"
        ).pack()

        self.password = ttk.Entry(
            self, width=40, show="*"
        )
        self.password.pack(pady=(5, 20))

        ttk.Button(
            self,
            text="Login",
            command=self.login
        ).pack(ipadx=60, ipady=5)

        ttk.Button(
            self,
            text="Create Account",
            command=lambda: RegisterApp(self)
        ).pack(pady=10, ipadx=35, ipady=5)

        self.bind("<Return>", lambda event: self.login())
        self.email.focus_set()

    def login(self):
        email = self.email.get().strip()
        password = self.password.get()

        if not email or not password:
            messagebox.showwarning(
                "Login",
                "Please enter your email and password."
            )
            return

        user = authenticate(email, password)

        if user is None:
            messagebox.showerror(
                "Login Failed",
                "Invalid email or password."
            )
            return

        self.user = user
        self.destroy()

ROLE_PERMISSIONS = {
    "Buyer": [
        "Category",
        "Product",
        "Order",
        "Order_item",
        "Payment",
        "Shipment"
    ],
    "Seller": [
        "Category",
        "Product",
        "Order",
        "Order_item",
        "Payment",
        "Shipment"
    ],
    "Administrator": [
        spec["table"] for spec in TABLES
    ]
}

class ShopApp(tk.Tk):
    def __init__(self, current_user):
        super().__init__()

        self.current_user = current_user
        self.user_id = current_user["user_id"]
        self.role = current_user["user_role"]

        ensure_db()
        self.db = connect()
        self.title(f"Online Retail - {current_user['full_name']} ({self.role})")
        self.geometry("1080x640")
        self.minsize(760, 480)
        self.allowed_tables = [
            spec for spec in TABLES
            if spec["table"] in ROLE_PERMISSIONS.get(self.role, [])
        ]

        self.spec = self.allowed_tables[0]
        self.query = ""
        self.build()
        self.reload()
        self.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10))
        self.option_add("*Font", ("Segoe UI", 10))
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        side = ttk.Frame(self, padding=10)
        side.grid(row=0, column=0, sticky="ns")
        side.rowconfigure(0, weight=1)
        self.tables = tk.Listbox(
            side,
            exportselection=False,
            activestyle="none",
            width=18,
            font=("Segoe UI", 10),
        )
        for spec in self.allowed_tables:
            self.tables.insert("end", spec["title"])
        self.tables.selection_set(0)
        self.tables.grid(row=0, column=0, sticky="ns")
        self.tables.bind("<<ListboxSelect>>", self.on_table)

        main = ttk.Frame(self, padding=(0, 10, 10, 10))
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        self.heading = ttk.Label(main, text="", font=("Segoe UI", 16))
        self.heading.grid(row=0, column=0, sticky="w", pady=(0, 8))

        bar = ttk.Frame(main)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.search = ttk.Entry(bar, width=32)
        self.search.grid(row=0, column=0, sticky="w")
        self.search.bind("<Return>", lambda _event: self.apply_search())
        ttk.Button(bar, text="Search", command=self.apply_search).grid(row=0, column=1, padx=6)
        ttk.Button(bar, text="Clear", command=self.clear_search).grid(row=0, column=2)

        wrap = ttk.Frame(main)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(wrap, show="headings", selectmode="browse")
        ybar = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        xbar = ttk.Scrollbar(wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.update_buttons())
        self.tree.bind("<Double-1>", self.on_double_click)

        actions = ttk.Frame(main)
        actions.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.add_btn = ttk.Button(actions, text="Add", command=self.add_record)
        self.add_btn.grid(row=0, column=0, padx=(0, 6))        
        self.edit_btn = ttk.Button(actions, text="Edit", command=self.edit_record)
        self.delete_btn = ttk.Button(actions, text="Delete", command=self.delete_record)
        self.edit_btn.grid(row=0, column=1, padx=(0, 6))
        self.delete_btn.grid(row=0, column=2)
        self.status = ttk.Label(actions, text="")
        self.status.grid(row=0, column=3, padx=(16, 0), sticky="w")

    def on_table(self, _event=None):
        picked = self.tables.curselection()
        if not picked:
            return
        spec = self.allowed_tables[picked[0]]
        if spec is self.spec:
            return
        self.spec = spec
        self.query = ""
        self.search.delete(0, "end")
        self.reload()

    def apply_search(self):
        self.query = self.search.get().strip()
        self.reload()

    def clear_search(self):
        self.query = ""
        self.search.delete(0, "end")
        self.reload()

    def reload(self):
        spec = self.spec
        rows, total = list_rows(
        self.db, spec, self.query, self.current_user
        )
        self.heading.configure(text=spec["title"])
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = [col["name"] for col in spec["columns"]]
        for col in spec["columns"]:
            self.tree.heading(col["name"], text=col["label"])
            anchor = "e" if col["input"] in ("auto", "integer", "decimal") else "w"
            width = max(90, min(240, len(col["label"]) * 14 + 36))
            self.tree.column(col["name"], width=width, minwidth=70, anchor=anchor, stretch=False)
        for row in rows:
            self.tree.insert("", "end", iid=row["pk"], values=[cell["text"] for cell in row["cells"]])
        if self.query:
            self.set_status(f"{len(rows)} of {total} rows")
        else:
            self.set_status(f"{total} rows")
        self.update_buttons()

    def can_write(self, spec, mode, pk_values=None):
        table = spec["table"]
        if table not in ROLE_PERMISSIONS.get(self.role, []):
            return False
        if table == "User":
            if self.role == "Administrator" and mode == "delete" and pk_values:
                row = fetch_row(self.db, spec, pk_values)

                return (
                    row is not None
                    and row["user_role"] in ("Buyer", "Seller")
                )

            return False
        if table == "Product":
            if self.role == "Administrator":
                return mode == "edit"
            if self.role == "Seller":
                if mode == "add":
                    return True
                if mode == "edit" and pk_values:
                    row = fetch_row(self.db, TABLE_BY_KEY["products"], pk_values)
                    return row is not None and row["seller_id"] == self.user_id
            return False
        if table == "Order":
            return self.role == "Buyer" and mode == "add"
        if table == "Order_item":
            return False
        if table == "Payment":
            return (self.role == "Buyer" and mode == "add") or (self.role == "Administrator" and mode == "edit")
        if table == "Shipment":
            if self.role != "Seller": return False
            if mode == "add": return True
            if mode == "edit" and pk_values:
                return self.db.execute('SELECT 1 FROM Shipment s JOIN "Order" o ON s.order_id=o.order_id WHERE s.shipping_id=? AND o.seller_id=?', (pk_values[0],self.user_id)).fetchone() is not None
            return False
        return self.role == "Administrator" and table == "Category"

    def update_buttons(self):
        pk = self.selected_pk()
        self.add_btn.state(["!disabled"] if self.can_write(self.spec, "add") else ["disabled"])
        self.edit_btn.state(["!disabled"] if pk and can_edit(self.spec) and self.can_write(self.spec, "edit", pk) else ["disabled"])
        self.delete_btn.state(["!disabled"] if pk and self.can_write(self.spec, "delete", pk) else ["disabled"])

    def selected_pk(self):
        picked = self.tree.selection()
        if not picked:
            return None
        return parse_pk(self.spec, picked[0])

    def add_record(self):
        if not self.can_write(self.spec, "add"):
            return
        if self.spec["table"] == "Order":
            OrderDialog(self)
        else:
            RecordDialog(self, self.spec, "add")

    def on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        self.edit_record()

    def edit_record(self):
        if not self.can_write(self.spec, "edit", self.selected_pk()):
            return
        if not can_edit(self.spec):
            return
        pk_values = self.selected_pk()
        if pk_values is None:
            return
        RecordDialog(self, self.spec, "edit", pk_values)

    def delete_record(self):
        if not self.can_write(self.spec, "delete", self.selected_pk()):
            return
        pk_values = self.selected_pk()
        if pk_values is None:
            return
        singular = self.spec["singular"]
        if not messagebox.askyesno("Delete", f"Delete this {singular.lower()}?", parent=self):
            return
        where = " AND ".join(f"{qident(name)} = ?" for name in self.spec["pk"])
        try:
            cursor = self.db.execute(
                f"DELETE FROM {qident(self.spec['table'])} WHERE {where}",
                pk_values,
            )
            self.db.commit()
        except sqlite3.IntegrityError as exc:
            self.db.rollback()
            messagebox.showerror("Cannot delete", friendly_error(exc), parent=self)
            return
        self.reload()
        if cursor.rowcount:
            self.set_status(f"{singular} deleted.")
        else:
            self.set_status(f"That {singular.lower()} was already deleted.")

    def set_status(self, text):
        self.status.configure(text=text)

    def close(self):
        self.db.close()
        self.destroy()


if __name__ == "__main__":
    ensure_db()

    login_app = LoginApp()
    login_app.mainloop()

    if login_app.user is not None:
        app = ShopApp(login_app.user)
        app.mainloop()