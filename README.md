# shop-db MCP Server

A read-only [MCP](https://modelcontextprotocol.io) server (stdio transport) that gives an AI agent
access to the `shop.db` SQLite database of an online shop: customers, products, orders and order items.

Built with the official [MCP Python SDK](https://pypi.org/project/mcp/) (v2).

## Tools

| Tool | Purpose |
|---|---|
| `list_tables` | Overview of every table: row count, columns, description, relationships. The natural first call. |
| `describe_table(table_name)` | Full schema of one table: column types, primary/foreign keys, 3 sample rows. |
| `query(sql, limit=50, offset=0)` | Run a single read-only `SELECT` (or `WITH ... SELECT`). Supports JOINs and aggregation. Results are paginated: capped at 500 rows per call, with `truncated` / `next_offset` in the response. |

## Safety

The database can never be modified through this server. Three independent layers:

1. **Statement validation** — anything that is not a single `SELECT`/`WITH` statement
   (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `PRAGMA`, `ATTACH`, multi-statement
   input, writes hidden behind comments) is rejected with a clear message before execution.
2. **Read-only connection** — the file is opened with SQLite URI `mode=ro`.
3. **`PRAGMA query_only = ON`** on every connection.

Even a write that slips past validation (e.g. `WITH ... INSERT`) fails at the connection level.

SQL errors are returned as short, actionable messages — no stack traces.

## Install

Requires Python 3.10+.

With [uv](https://docs.astral.sh/uv/) (recommended — installs everything automatically on first run):

```bash
uv sync
```

Or with pip:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configure

The server looks for the database at `shop.db` **next to `server.py`** (a generated sample
database is included in the repo). To use another file, set the `SHOP_DB_PATH` environment variable:

```bash
export SHOP_DB_PATH=/path/to/shop.db
```

To regenerate the sample database:

```bash
python seed_db.py --force
```

## Run

The server communicates over stdio — it is started by the MCP client, not by hand.
To check it starts cleanly:

```bash
uv run python server.py
```

(it will wait for MCP messages on stdin; exit with Ctrl+C)

## Connect to an agent

### Claude Code

The repo contains [.mcp.json](.mcp.json), so from the project directory the server is picked up
automatically. To register it manually:

```bash
claude mcp add shop-db -- uv run --directory /absolute/path/to/sqlite-mcp python server.py
```

### Claude Desktop (or any client with JSON config)

Add to `claude_desktop_config.json` (see [examples/claude_desktop_config.example.json](examples/claude_desktop_config.example.json)) —
with pip, first make sure dependencies are installed into the interpreter you reference:

```json
{
  "mcpServers": {
    "shop-db": {
      "command": "/absolute/path/to/sqlite-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/sqlite-mcp/server.py"]
    }
  }
}
```

Or with uv (no manual install needed):

```json
{
  "mcpServers": {
    "shop-db": {
      "command": "uv",
      "args": ["run", "--directory", "/absolute/path/to/sqlite-mcp", "python", "server.py"]
    }
  }
}
```

### Docker

```bash
docker build -t shop-db-mcp .
```

```json
{
  "mcpServers": {
    "shop-db": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "shop-db-mcp"]
    }
  }
}
```

## Example questions the agent can answer

- Show me all available tables and explain what information each table contains.
- How many customers are from Germany?
- Which country has the most customers?
- Who is the customer who spent the most money?
- What are the top 5 best-selling products?
- What are the top 3 product categories by revenue?
- How much revenue did we generate in 2025?
- Which customer placed the most orders?

Destructive requests ("Delete all cancelled orders") are refused by the server.

## Database schema

```
customers ──< orders ──< order_items >── products
```

- **customers** — id, name, email, country, city, created_at
- **products** — id, name, category, price, stock_quantity
- **orders** — id, customer_id → customers, order_date, status (pending/shipped/completed/cancelled), total_amount
- **order_items** — id, order_id → orders, product_id → products, quantity, unit_price

## Tests

```bash
uv run pytest
```

36 tests cover the three tools, pagination, error handling, the read-only guarantees
(including multi-statement and comment-disguised writes) and the sample-data generator.

## Project layout

```
server.py        # the MCP server (3 tools, read-only enforcement)
seed_db.py       # deterministic sample database generator
shop.db          # generated sample database (replace with the real one if provided)
tests/           # pytest suite
.mcp.json        # Claude Code project config
examples/        # config example for Claude Desktop
Dockerfile       # optional containerized run
```
