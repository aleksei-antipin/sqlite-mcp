# shop-db MCP Server

A read-only [MCP](https://modelcontextprotocol.io) server (stdio transport) that gives an AI agent
access to the `shop.db` SQLite database of an online shop: customers, products, orders and order items.

Built with the official [MCP Python SDK](https://pypi.org/project/mcp/) (v2).

## Метаданные разработки

Проект полностью сгенерирован AI coding agent (Claude Code, модель Fable 5) по спецификации [SPEC.md](SPEC.md).

| Метрика | Значение |
|---|---|
| Размер спецификации в токенах | ≈ 1 800 (cl100k_base; 1 316 в o200k_base) |
| Запустился ли с первого раза | Да — сервер поднялся по stdio и прошёл все 8 задач + safety-проверку с первого запуска |
| Количество вспомогательных запросов | 4 (документация MCP SDK через Context7 — 3, проверка версии на PyPI — 1) |
| Общее количество промптов | 2 (исходная спецификация; подключение реальной shop.db + метаданные) |
| Итоговое количество багов | 0 в коде сервера; 2 мелких во вспомогательных файлах (порядок импортов в тесте, устаревшее имя поля в одноразовом e2e-скрипте), исправлены до коммита |
| Общее количество потраченных токенов | ≈ 145 000 (по счётчику сессии, включая контекст и tool-вызовы) |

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

The server looks for the database at `shop.db` **next to `server.py`** — the provided homework
database is included in the repo. To use another file, set the `SHOP_DB_PATH` environment variable:

```bash
export SHOP_DB_PATH=/path/to/shop.db
```

`seed_db.py` is a development utility that can generate a demo database with a similar schema
(used only if you need throwaway data — it will not touch `shop.db` unless asked to):

```bash
python seed_db.py /tmp/demo.db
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

Note on the provided data: `customers` has no country column (location is only inferable from
phone codes — all numbers are +7 — or email domains), and all orders fall in Feb–Aug 2026.
The schema tools give the agent everything it needs to discover this and answer honestly.

## Database schema

```
customers ──< orders ──< order_items >── products
```

- **customers** (150 rows) — id, first_name, last_name, email, phone, created_at
- **products** (50 rows) — id, name, category, price, stock_quantity, created_at
- **orders** (750 rows) — id, customer_id → customers, order_date, status (new/processing/shipped/completed/cancelled), total_amount
- **order_items** (1900 rows) — id, order_id → orders, product_id → products, quantity, unit_price

## Tests

```bash
uv run pytest
```

36 tests cover the three tools, pagination, error handling, the read-only guarantees
(including multi-statement and comment-disguised writes) and the sample-data generator.

## Project layout

```
server.py        # the MCP server (3 tools, read-only enforcement)
shop.db          # the provided homework database
SPEC.md          # the assignment this project was generated from
seed_db.py       # deterministic demo-database generator (dev utility)
tests/           # pytest suite
.mcp.json        # Claude Code project config
examples/        # config example for Claude Desktop
Dockerfile       # optional containerized run
```
