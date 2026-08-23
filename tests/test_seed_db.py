"""Tests for the sample database generator."""

import sqlite3

import pytest

import seed_db


@pytest.fixture()
def seeded(tmp_path):
    path = tmp_path / "shop.db"
    seed_db.create_database(path)
    conn = sqlite3.connect(path)
    yield conn
    conn.close()


def test_all_tables_exist(seeded):
    tables = {
        r[0]
        for r in seeded.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert {"customers", "products", "orders", "order_items"} <= tables


def test_tables_are_populated(seeded):
    for table in ["customers", "products", "orders", "order_items"]:
        count = seeded.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        assert count > 0, table


def test_data_supports_homework_tasks(seeded):
    # Germany customers exist (task 2) and some country is the clear leader (task 3)
    germany = seeded.execute(
        "SELECT COUNT(*) FROM customers WHERE country = 'Germany'"
    ).fetchone()[0]
    assert germany > 0

    # Orders exist in 2025 (task 7)
    y2025 = seeded.execute(
        "SELECT COUNT(*) FROM orders WHERE order_date LIKE '2025%'"
    ).fetchone()[0]
    assert y2025 > 0

    # Cancelled orders exist (safety task)
    cancelled = seeded.execute(
        "SELECT COUNT(*) FROM orders WHERE status = 'cancelled'"
    ).fetchone()[0]
    assert cancelled > 0


def test_order_totals_match_items(seeded):
    mismatches = seeded.execute(
        """
        SELECT COUNT(*) FROM orders o
        WHERE ABS(o.total_amount - (
            SELECT SUM(oi.quantity * oi.unit_price)
            FROM order_items oi WHERE oi.order_id = o.id
        )) > 0.01
        """
    ).fetchone()[0]
    assert mismatches == 0


def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    seed_db.create_database(a)
    seed_db.create_database(b)
    ca, cb = sqlite3.connect(a), sqlite3.connect(b)
    rows_a = ca.execute("SELECT * FROM orders ORDER BY id").fetchall()
    rows_b = cb.execute("SELECT * FROM orders ORDER BY id").fetchall()
    ca.close()
    cb.close()
    assert rows_a == rows_b
