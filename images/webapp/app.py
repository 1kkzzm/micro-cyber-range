"""Vulnerable shop app — CỐ Ý dính SQL injection ở /products?id=.

Flag được orchestrator ghi vào /app/data/flag.txt SAU khi container start, nên
bảng `secrets` được nạp lười (lazy) ở request đầu tiên.
"""

import sqlite3
from pathlib import Path

from flask import Flask, request

app = Flask(__name__)
DB = sqlite3.connect(":memory:", check_same_thread=False)
FLAG_FILE = Path("/app/data/flag.txt")
_seeded = False


def seed() -> None:
    global _seeded
    if _seeded:
        return
    cur = DB.cursor()
    cur.executescript(
        """
        CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, price REAL);
        INSERT INTO products VALUES (1,'Router',120.0),(2,'Switch',80.0),(3,'Firewall',300.0);
        CREATE TABLE secrets(name TEXT, value TEXT);
        """
    )
    flag = FLAG_FILE.read_text().strip() if FLAG_FILE.exists() else "CR{flag-not-injected}"
    cur.execute("INSERT INTO secrets VALUES ('flag', ?)", (flag,))
    DB.commit()
    _seeded = True


@app.get("/")
def index():
    return "<h1>NetShop</h1><a href='/products?id=1'>Products</a>"


@app.get("/products")
def products():
    seed()
    pid = request.args.get("id", "1")
    # LỖ HỔNG CỐ Ý: nối chuỗi trực tiếp vào SQL
    query = f"SELECT id, name, price FROM products WHERE id = '{pid}'"  # noqa: S608
    try:
        rows = DB.execute(query).fetchall()
    except sqlite3.Error as exc:
        return f"DB error: {exc}", 500
    return "<br>".join(f"{r[0]} | {r[1]} | {r[2]}" for r in rows) or "Not found"


@app.get("/about")
def about():
    return "NetShop v1.0"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)  # noqa: S104
