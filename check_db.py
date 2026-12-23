#!/usr/bin/env python3
"""Print a quick summary of the local Twiggy Genie SQLite database."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(APP_DIR / ".env")
except Exception:
    pass

DB_PATH = Path(os.environ.get("TWIGGY_DB_PATH", APP_DIR / "instance" / "twiggy.sqlite3")).expanduser()
if not DB_PATH.is_absolute():
    DB_PATH = (APP_DIR / DB_PATH).resolve()

print("=" * 72)
print("TWIGGY GENIE SQLITE DATABASE")
print("=" * 72)
print(f"File: {DB_PATH}")
if not DB_PATH.exists():
    print("Database file does not exist yet. Start the backend and create an account or session first.")
    raise SystemExit(1)
print(f"Size: {DB_PATH.stat().st_size} bytes")

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

tables = ["users", "tokens", "carts", "confirmations", "orders", "conversation_context"]
print("\nTable counts:")
for table in tables:
    count = cursor.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"  {table:22} {count:5}")

registered = cursor.execute("SELECT COUNT(*) FROM users WHERE email IS NOT NULL").fetchone()[0]
print(f"\nRegistered accounts: {registered}")

print("\nRecent users (newest registered/guest rows):")
rows = cursor.execute(
    "SELECT id, email, city, diet, budget, created_at FROM users "
    "ORDER BY (email IS NULL), created_at DESC LIMIT 10"
).fetchall()
if not rows:
    print("  (no users yet)")
for row in rows:
    label = row["email"] or "(guest/eval)"
    print(f"  {label:34} city={row['city']:10} diet={row['diet']:11} budget=INR {row['budget']}")

print("\nRecent orders:")
rows = cursor.execute(
    "SELECT o.id, o.status, o.total, o.placed_at, u.email "
    "FROM orders o LEFT JOIN users u ON u.id = o.user_id ORDER BY o.placed_at DESC LIMIT 8"
).fetchall()
if not rows:
    print("  (no orders yet)")
for row in rows:
    who = row["email"] or "(guest/eval)"
    print(f"  {row['id']}  {row['status']:12} INR {row['total']:>6}  {who}")

print("\nSaved carts with items:")
rows = cursor.execute(
    "SELECT c.user_id, u.email, c.items FROM carts c LEFT JOIN users u ON u.id = c.user_id "
    "WHERE c.items != '{}' ORDER BY c.updated_at DESC LIMIT 8"
).fetchall()
if not rows:
    print("  (all carts empty)")
for row in rows:
    try:
        items = json.loads(row["items"])
    except Exception:
        items = {}
    print(f"  {row['email'] or row['user_id']}: {items}")

print("\nAdmin/operator view only. The database is never exposed in the app UI or over HTTP.")
print("=" * 72)
conn.close()
