"""Read-only MCP server for the shop.db SQLite database.

Exposes three tools over stdio:
  - list_tables     — overview of every table (rows, columns, purpose)
  - describe_table  — full schema of one table plus sample rows
  - query           — run a single read-only SELECT with pagination

The database is never modified: queries are validated to be SELECT-only,
the connection is opened in read-only mode (mode=ro) and PRAGMA query_only
is set, so even a statement that slips past validation cannot write.

The database path comes from the SHOP_DB_PATH environment variable, or
defaults to shop.db next to this file.
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

DEFAULT_LIMIT = 50
MAX_LIMIT = 500
SAMPLE_ROWS = 3

READ_ONLY_MESSAGE = (
    "This database is read-only. Only a single SELECT (or WITH ... SELECT) "
    "statement is allowed; INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, "
    "PRAGMA, ATTACH and other modifying statements are rejected."
)

# Descriptions surfaced by list_tables so an agent understands the schema
# without extra round-trips. Tables outside this map get an empty description.
TABLE_DESCRIPTIONS = {
    "customers": (
        "Shop customers: first_name, last_name, email, phone, registration "
        "date (created_at). There is no country column — location can only be "
        "inferred from phone country codes or email domains."
    ),
    "products": "Product catalog: name, category, unit price, stock quantity, created_at.",
    "orders": (
        "Customer orders: references customers(id) via customer_id; has "
        "order_date, status (new/processing/shipped/completed/cancelled) and "
        "total_amount. Cancelled orders are usually excluded from revenue."
    ),
    "order_items": (
        "Line items of each order: references orders(id) via order_id and "
        "products(id) via product_id; has quantity and unit_price at time of sale. "
        "Revenue for an item is quantity * unit_price."
    ),
}

_READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

mcp = MCPServer("shop-db")


def _db_path() -> Path:
    """Resolve the database path from SHOP_DB_PATH or the script directory."""
    env = os.environ.get("SHOP_DB_PATH")
    path = Path(env).expanduser() if env else Path(__file__).resolve().parent / "shop.db"
    if not path.is_file():
        raise ValueError(
            f"Database file not found at '{path}'. Put shop.db next to server.py, "
            "or set the SHOP_DB_PATH environment variable to its full path. "
            "A sample database can be generated with: python seed_db.py"
        )
    return path


def _connect() -> sqlite3.Connection:
    """Open the database strictly read-only (mode=ro + PRAGMA query_only)."""
    conn = sqlite3.connect(f"file:{_db_path()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


_LEADING_COMMENTS = re.compile(r"^(?:\s+|--[^\n]*\n?|/\*.*?\*/)+", re.DOTALL)


def _validate_read_only(sql: str) -> str:
    """Reject anything that is not a SELECT/WITH statement, with a clear message."""
    stripped = sql.strip()
    if not stripped:
        raise ValueError("Empty query. Provide a single SELECT statement.")
    body = _LEADING_COMMENTS.sub("", stripped)
    first_word = re.match(r"[A-Za-z]+", body)
    if not first_word or first_word.group(0).upper() not in ("SELECT", "WITH"):
        raise ValueError(READ_ONLY_MESSAGE)
    return stripped


def _json_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return f"<binary: {len(value)} bytes>"
    return value


def _table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@mcp.tool(
    title="List database tables",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def list_tables() -> dict[str, Any]:
    """List every table in the shop database with its row count, column names
    and a short description of what the table contains.

    Call this first to discover the database structure. Returns the customers,
    products, orders and order_items tables and how they relate. Use
    describe_table for full column types and foreign keys, and query to read data.
    """
    conn = _connect()
    try:
        tables = []
        for name in _table_names(conn):
            quoted = _quote_identifier(name)
            columns = [r["name"] for r in conn.execute(f"PRAGMA table_info({quoted})")]
            row_count = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
            tables.append(
                {
                    "name": name,
                    "row_count": row_count,
                    "columns": columns,
                    "description": TABLE_DESCRIPTIONS.get(name, ""),
                }
            )
        return {
            "tables": tables,
            "relationships": (
                "customers 1-N orders (orders.customer_id); "
                "orders 1-N order_items (order_items.order_id); "
                "products 1-N order_items (order_items.product_id)"
            ),
        }
    except sqlite3.Error as exc:
        raise ValueError(f"SQL error: {exc}") from None
    finally:
        conn.close()


@mcp.tool(
    title="Describe one table",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def describe_table(
    table_name: Annotated[
        str, Field(description="Exact table name as returned by list_tables, e.g. 'orders'.")
    ],
) -> dict[str, Any]:
    """Show the full schema of one table: columns with types, NOT NULL and
    primary-key flags, foreign keys, plus up to 3 sample rows so the data
    format is visible.

    Use after list_tables to learn exact column names and types before
    writing SQL for the query tool.
    """
    conn = _connect()
    try:
        names = _table_names(conn)
        if table_name not in names:
            raise ValueError(
                f"Table '{table_name}' not found. Available tables: {', '.join(names)}."
            )
        quoted = _quote_identifier(table_name)
        columns = [
            {
                "name": r["name"],
                "type": r["type"],
                "nullable": not r["notnull"],
                "primary_key": bool(r["pk"]),
            }
            for r in conn.execute(f"PRAGMA table_info({quoted})")
        ]
        foreign_keys = [
            {
                "column": r["from"],
                "references_table": r["table"],
                "references_column": r["to"] or "id",
            }
            for r in conn.execute(f"PRAGMA foreign_key_list({quoted})")
        ]
        sample_rows = [
            {k: _json_value(v) for k, v in dict(row).items()}
            for row in conn.execute(f"SELECT * FROM {quoted} LIMIT {SAMPLE_ROWS}")
        ]
        return {
            "table": table_name,
            "columns": columns,
            "foreign_keys": foreign_keys,
            "sample_rows": sample_rows,
        }
    except sqlite3.Error as exc:
        raise ValueError(f"SQL error: {exc}") from None
    finally:
        conn.close()


@mcp.tool(
    title="Run a read-only SQL query",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def query(
    sql: Annotated[
        str,
        Field(
            description=(
                "A single SQLite SELECT statement (WITH ... SELECT is allowed). "
                "JOINs, GROUP BY and aggregate functions are supported. "
                "Any data-modifying statement is rejected — the database is read-only."
            )
        ),
    ],
    limit: Annotated[
        int,
        Field(
            description=f"Maximum rows to return, 1-{MAX_LIMIT} (default {DEFAULT_LIMIT}). "
            "Prefer aggregating in SQL over fetching many raw rows.",
        ),
    ] = DEFAULT_LIMIT,
    offset: Annotated[
        int,
        Field(description="Rows to skip for pagination (default 0). Use next_offset from a truncated result."),
    ] = 0,
) -> dict[str, Any]:
    """Execute a read-only SQL query against the shop database and return the
    matching rows as JSON objects.

    Returns: columns (list of names), rows (list of objects), row_count,
    truncated (true when more rows exist beyond the limit) and, when
    truncated, next_offset for fetching the next page.

    Use list_tables / describe_table first to learn the schema. For questions
    like totals, top-N or revenue, aggregate in SQL (SUM, COUNT, GROUP BY,
    ORDER BY, LIMIT) instead of fetching raw rows.
    """
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}, got {limit}.")
    if offset < 0:
        raise ValueError(f"offset must be >= 0, got {offset}.")

    validated = _validate_read_only(sql)
    conn = _connect()
    try:
        cursor = conn.execute(validated)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        for _ in range(offset):
            if cursor.fetchone() is None:
                break
        rows = [
            {k: _json_value(v) for k, v in dict(row).items()}
            for row in cursor.fetchmany(limit)
        ]
        truncated = cursor.fetchone() is not None

        result: dict[str, Any] = {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
        }
        if truncated:
            result["next_offset"] = offset + len(rows)
            result["hint"] = (
                "More rows exist. Re-run with offset=next_offset for the next page, "
                "or aggregate/filter in SQL to narrow the result."
            )
        return result
    except sqlite3.ProgrammingError:
        raise ValueError(
            "Only a single SQL statement is allowed per call. "
            "Remove everything after the first statement."
        ) from None
    except sqlite3.OperationalError as exc:
        message = str(exc)
        if "readonly" in message.lower() or "read-only" in message.lower():
            raise ValueError(READ_ONLY_MESSAGE) from None
        raise ValueError(
            f"SQL error: {message}. Check the query syntax and that all table/column "
            "names exist (use list_tables and describe_table to verify)."
        ) from None
    except sqlite3.Error as exc:
        raise ValueError(f"SQL error: {exc}") from None
    finally:
        conn.close()


if __name__ == "__main__":
    mcp.run()  # stdio transport
