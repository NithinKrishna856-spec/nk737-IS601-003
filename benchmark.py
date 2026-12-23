"""Time the API's lookups on the 10,000 sample orders, without and with indexes.

Run: python benchmark.py
"""
import json
import os
import random
import sqlite3
import statistics
import tempfile
import time

import init_db

LOOKUPS = 1000

QUERIES = {
    "Customer by phone": "SELECT * FROM customers WHERE phone = ? LIMIT 10",
    "Orders by customer": "SELECT * FROM orders WHERE customer_id = ? LIMIT 10",
    "Orders in a one-day window": "SELECT * FROM orders WHERE timestamp >= ? AND timestamp <= ? LIMIT 10",
}


def load_orders(con, orders):
    customers = {}
    for order in orders:
        if order["phone"] not in customers:
            cur = con.execute("INSERT INTO customers(name, phone) VALUES(?, ?)", (order["name"], order["phone"]))
            customers[order["phone"]] = cur.lastrowid
        con.execute("INSERT INTO orders(customer_id, timestamp, notes) VALUES(?, ?, ?)",
                    (customers[order["phone"]], order["timestamp"], order["notes"]))
    con.commit()
    return customers


def median_microseconds(con, sql, params):
    times = []
    for p in params:
        start = time.perf_counter()
        con.execute(sql, p).fetchall()
        times.append((time.perf_counter() - start) * 1e6)
    return statistics.median(times)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "example_orders.json"), encoding="utf-8") as f:
        orders = json.load(f)

    with tempfile.TemporaryDirectory() as folder:
        init_db.DATABASE_FILE = os.path.join(folder, "bench.sqlite")
        init_db.create_tables()
        con = sqlite3.connect(init_db.DATABASE_FILE)
        customers = load_orders(con, orders)
        print(f"{len(orders)} orders, {len(customers)} customers, {LOOKUPS} lookups each (median)\n")

        rng = random.Random(1)
        sample = [rng.choice(orders) for _ in range(LOOKUPS)]
        params = {
            "Customer by phone": [(o["phone"],) for o in sample],
            "Orders by customer": [(customers[o["phone"]],) for o in sample],
            "Orders in a one-day window": [(str(o["timestamp"]), str(o["timestamp"] + 86400)) for o in sample],
        }

        for name in ("idx_customers_phone", "idx_orders_customer_id", "idx_orders_timestamp"):
            con.execute(f"DROP INDEX {name}")
        before = {q: median_microseconds(con, sql, params[q]) for q, sql in QUERIES.items()}
        for statement in init_db.INDEXES:
            con.execute(statement)
        after = {q: median_microseconds(con, sql, params[q]) for q, sql in QUERIES.items()}
        con.close()

    for q in QUERIES:
        print(f"{q:28} {before[q]:8.1f} us -> {after[q]:6.1f} us   {100 * (1 - after[q] / before[q]):.0f}% less time")


if __name__ == "__main__":
    main()
