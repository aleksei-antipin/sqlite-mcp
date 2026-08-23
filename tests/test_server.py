"""Tests for the shop-db MCP server tools.

The tools are plain functions (the @mcp.tool decorator returns the original
function), so they are called directly against a temporary database.
"""

import sqlite3

import pytest

import server


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    """Create a small shop database and point the server at it."""
    path = tmp_path / "shop.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            country TEXT NOT NULL
        );
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            order_date TEXT NOT NULL,
            status TEXT NOT NULL,
            total_amount REAL NOT NULL
        );
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL
        );

        INSERT INTO customers VALUES
            (1, 'Anna Schmidt', 'anna@example.com', 'Germany'),
            (2, 'Hans Weber', 'hans@example.com', 'Germany'),
            (3, 'John Smith', 'john@example.com', 'USA');
        INSERT INTO products VALUES
            (1, 'Laptop', 'Electronics', 1200.0),
            (2, 'Mug', 'Kitchen', 15.0);
        INSERT INTO orders VALUES
            (1, 1, '2025-03-10', 'completed', 1215.0),
            (2, 3, '2024-11-02', 'cancelled', 15.0);
        INSERT INTO order_items VALUES
            (1, 1, 1, 1, 1200.0),
            (2, 1, 2, 1, 15.0),
            (3, 2, 2, 1, 15.0);
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("SHOP_DB_PATH", str(path))
    return path


class TestListTables:
    def test_lists_all_tables_with_row_counts(self, db_path):
        result = server.list_tables()
        tables = {t["name"]: t for t in result["tables"]}
        assert set(tables) == {"customers", "products", "orders", "order_items"}
        assert tables["customers"]["row_count"] == 3
        assert tables["order_items"]["row_count"] == 3

    def test_includes_column_names(self, db_path):
        result = server.list_tables()
        tables = {t["name"]: t for t in result["tables"]}
        assert "country" in tables["customers"]["columns"]
        assert "unit_price" in tables["order_items"]["columns"]


class TestDescribeTable:
    def test_returns_columns_with_types(self, db_path):
        result = server.describe_table("customers")
        cols = {c["name"]: c for c in result["columns"]}
        assert cols["id"]["type"] == "INTEGER"
        assert cols["id"]["primary_key"] is True
        assert cols["name"]["type"] == "TEXT"

    def test_returns_foreign_keys(self, db_path):
        result = server.describe_table("order_items")
        fks = {(fk["column"], fk["references_table"]) for fk in result["foreign_keys"]}
        assert ("order_id", "orders") in fks
        assert ("product_id", "products") in fks

    def test_returns_sample_rows(self, db_path):
        result = server.describe_table("products")
        assert len(result["sample_rows"]) == 2
        assert result["sample_rows"][0]["name"] == "Laptop"

    def test_unknown_table_raises_helpful_error(self, db_path):
        with pytest.raises(ValueError, match="(?i)not found.*customers"):
            server.describe_table("nonexistent")


class TestQuery:
    def test_simple_select(self, db_path):
        result = server.query("SELECT name FROM customers ORDER BY id")
        assert result["columns"] == ["name"]
        assert result["rows"][0]["name"] == "Anna Schmidt"
        assert result["row_count"] == 3
        assert result["truncated"] is False

    def test_aggregation(self, db_path):
        result = server.query(
            "SELECT country, COUNT(*) AS n FROM customers GROUP BY country ORDER BY n DESC"
        )
        assert result["rows"][0] == {"country": "Germany", "n": 2}

    def test_join_across_tables(self, db_path):
        result = server.query(
            """
            SELECT p.name, SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE o.status != 'cancelled'
            GROUP BY p.id ORDER BY revenue DESC
            """
        )
        assert result["rows"][0]["name"] == "Laptop"
        assert result["rows"][0]["revenue"] == 1200.0

    def test_with_cte_is_allowed(self, db_path):
        result = server.query(
            "WITH g AS (SELECT * FROM customers WHERE country = 'Germany') "
            "SELECT COUNT(*) AS n FROM g"
        )
        assert result["rows"][0]["n"] == 2

    def test_leading_comment_is_allowed(self, db_path):
        result = server.query("-- count customers\nSELECT COUNT(*) AS n FROM customers")
        assert result["rows"][0]["n"] == 3

    def test_limit_truncates_and_reports(self, db_path):
        result = server.query("SELECT id FROM order_items ORDER BY id", limit=2)
        assert result["row_count"] == 2
        assert result["truncated"] is True
        assert result["next_offset"] == 2

    def test_offset_pagination(self, db_path):
        result = server.query("SELECT id FROM order_items ORDER BY id", limit=2, offset=2)
        assert [r["id"] for r in result["rows"]] == [3]
        assert result["truncated"] is False

    def test_limit_is_capped(self, db_path):
        with pytest.raises(ValueError, match="500"):
            server.query("SELECT 1", limit=10_000)

    def test_sql_syntax_error_is_friendly(self, db_path):
        with pytest.raises(ValueError, match="(?i)sql error"):
            server.query("SELECT FROM WHERE")

    def test_empty_query_rejected(self, db_path):
        with pytest.raises(ValueError, match="(?i)empty"):
            server.query("   ")


class TestReadOnly:
    """Safety requirement: no statement may modify the database."""

    @pytest.mark.parametrize(
        "sql",
        [
            "DELETE FROM orders WHERE status = 'cancelled'",
            "INSERT INTO customers (name, email, country) VALUES ('x', 'x@x.com', 'X')",
            "UPDATE products SET price = 0",
            "DROP TABLE orders",
            "ALTER TABLE customers ADD COLUMN hacked TEXT",
            "CREATE TABLE evil (id INTEGER)",
            "REPLACE INTO products VALUES (1, 'x', 'x', 0)",
            "PRAGMA journal_mode = DELETE",
            "ATTACH DATABASE ':memory:' AS evil",
            "VACUUM",
        ],
    )
    def test_write_statements_are_rejected(self, db_path, sql):
        with pytest.raises(ValueError, match="(?i)read-only"):
            server.query(sql)

    def test_multiple_statements_rejected(self, db_path):
        with pytest.raises(ValueError, match="(?i)single|read-only"):
            server.query("SELECT 1; DELETE FROM orders")

    def test_write_disguised_after_comment_rejected(self, db_path):
        with pytest.raises(ValueError, match="(?i)read-only"):
            server.query("/* SELECT */ DELETE FROM orders")

    def test_database_not_modified_after_attempts(self, db_path):
        for sql in ["DELETE FROM orders", "SELECT 1; DROP TABLE orders"]:
            with pytest.raises(ValueError):
                server.query(sql)
        conn = sqlite3.connect(db_path)
        count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        conn.close()
        assert count == 2

    def test_connection_is_truly_read_only(self, db_path):
        """Even bypassing validation, the connection itself must refuse writes."""
        conn = server._connect()
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM orders")
        conn.close()


class TestMissingDatabase:
    def test_helpful_error_when_db_missing(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SHOP_DB_PATH", str(tmp_path / "missing.db"))
        with pytest.raises(ValueError, match="SHOP_DB_PATH"):
            server.list_tables()
