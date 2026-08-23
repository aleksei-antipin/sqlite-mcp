"""Generate a sample shop.db for development and testing.

The real homework database can be dropped in as a replacement — the MCP
server only assumes the file exists, not this exact data. Generation is
deterministic (fixed random seed) so tests are reproducible.

Usage:
    python seed_db.py [path] [--force]
"""

from __future__ import annotations

import random
import sqlite3
import sys
from pathlib import Path

SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    country TEXT NOT NULL,
    city TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL,
    stock_quantity INTEGER NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'shipped', 'completed', 'cancelled')),
    total_amount REAL NOT NULL
);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL
);
"""

# (country, city, how many customers)
COUNTRIES = [
    ("Germany", "Berlin", 14),
    ("USA", "New York", 10),
    ("France", "Paris", 8),
    ("UK", "London", 7),
    ("Spain", "Madrid", 6),
    ("Italy", "Rome", 5),
]

FIRST_NAMES = [
    "Anna", "Hans", "Marie", "John", "Emma", "Luca", "Sofia", "Pierre",
    "Carmen", "Oliver", "Julia", "Max", "Alice", "David", "Elena", "Tom",
]
LAST_NAMES = [
    "Schmidt", "Weber", "Smith", "Johnson", "Dubois", "Martin", "Garcia",
    "Rossi", "Brown", "Fischer", "Laurent", "Lopez", "Ricci", "Taylor",
]

PRODUCTS = [
    ("Laptop Pro 15", "Electronics", 1499.00),
    ("Smartphone X", "Electronics", 899.00),
    ("Wireless Earbuds", "Electronics", 129.00),
    ("4K Monitor", "Electronics", 349.00),
    ("Mechanical Keyboard", "Electronics", 119.00),
    ("Espresso Machine", "Kitchen", 449.00),
    ("Chef Knife Set", "Kitchen", 189.00),
    ("Blender Max", "Kitchen", 89.00),
    ("Ceramic Mug Set", "Kitchen", 29.00),
    ("Cast Iron Pan", "Kitchen", 59.00),
    ("Running Shoes", "Sports", 139.00),
    ("Yoga Mat", "Sports", 39.00),
    ("Dumbbell Set", "Sports", 199.00),
    ("Tennis Racket", "Sports", 159.00),
    ("Cycling Helmet", "Sports", 79.00),
    ("Novel: The Voyage", "Books", 19.00),
    ("Cookbook Deluxe", "Books", 34.00),
    ("SQL Handbook", "Books", 45.00),
    ("History of Europe", "Books", 39.00),
    ("Sci-Fi Anthology", "Books", 24.00),
    ("Wooden Chess Set", "Toys", 69.00),
    ("Building Blocks XXL", "Toys", 89.00),
    ("RC Car Racer", "Toys", 119.00),
    ("Puzzle 2000pc", "Toys", 25.00),
    ("Plush Bear", "Toys", 19.00),
    ("Winter Jacket", "Clothing", 179.00),
    ("Denim Jeans", "Clothing", 79.00),
    ("Cotton T-Shirt", "Clothing", 25.00),
    ("Leather Belt", "Clothing", 45.00),
    ("Wool Scarf", "Clothing", 35.00),
]

STATUSES = ["completed"] * 12 + ["shipped"] * 3 + ["pending"] * 2 + ["cancelled"] * 3


def create_database(path: Path | str) -> None:
    """Create the shop database at `path`, replacing any existing file."""
    path = Path(path)
    path.unlink(missing_ok=True)

    rng = random.Random(42)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)

    customer_ids = []
    used_emails = set()
    cid = 0
    for country, city, n in COUNTRIES:
        for _ in range(n):
            cid += 1
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            email = f"{name.lower().replace(' ', '.')}.{cid}@example.com"
            assert email not in used_emails
            used_emails.add(email)
            created = f"2023-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
            conn.execute(
                "INSERT INTO customers (id, name, email, country, city, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, name, email, country, city, created),
            )
            customer_ids.append(cid)

    for pid, (name, category, price) in enumerate(PRODUCTS, start=1):
        conn.execute(
            "INSERT INTO products (id, name, category, price, stock_quantity) "
            "VALUES (?, ?, ?, ?, ?)",
            (pid, name, category, price, rng.randint(5, 200)),
        )

    order_id = 0
    item_id = 0
    for _ in range(220):
        order_id += 1
        customer_id = rng.choice(customer_ids)
        year = rng.choice([2024] * 5 + [2025] * 6 + [2026] * 2)
        month = rng.randint(1, 6) if year == 2026 else rng.randint(1, 12)
        date = f"{year}-{month:02d}-{rng.randint(1, 28):02d}"
        status = rng.choice(STATUSES)

        total = 0.0
        items = []
        for product_id in rng.sample(range(1, len(PRODUCTS) + 1), rng.randint(1, 4)):
            item_id += 1
            quantity = rng.randint(1, 3)
            unit_price = PRODUCTS[product_id - 1][2]
            total += quantity * unit_price
            items.append((item_id, order_id, product_id, quantity, unit_price))

        conn.execute(
            "INSERT INTO orders (id, customer_id, order_date, status, total_amount) "
            "VALUES (?, ?, ?, ?, ?)",
            (order_id, customer_id, date, status, round(total, 2)),
        )
        conn.executemany(
            "INSERT INTO order_items (id, order_id, product_id, quantity, unit_price) "
            "VALUES (?, ?, ?, ?, ?)",
            items,
        )

    conn.commit()
    conn.close()


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--force"]
    force = "--force" in sys.argv[1:]
    path = Path(args[0]) if args else Path(__file__).resolve().parent / "shop.db"
    if path.exists() and not force:
        print(f"{path} already exists; pass --force to overwrite.", file=sys.stderr)
        raise SystemExit(1)
    create_database(path)
    print(f"Created {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
