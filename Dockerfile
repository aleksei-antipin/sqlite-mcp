FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py seed_db.py shop.db ./

ENV SHOP_DB_PATH=/app/shop.db

# MCP stdio server: run with `docker run -i --rm shop-db-mcp`
ENTRYPOINT ["python", "server.py"]
