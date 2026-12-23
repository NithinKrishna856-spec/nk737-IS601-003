import os
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import init_db
import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Each test gets its own empty database, so db.sqlite is never touched."""
    monkeypatch.chdir(tmp_path)
    init_db.create_tables()
    return TestClient(main.app)


def add_customer(client, name="Asha", phone="555-555-0101"):
    return client.post("/customers", json={"name": name, "phone": phone}).json()["id"]


def add_item(client, name="Masala Dosa", price=9.99):
    return client.post("/items", json={"name": name, "price": price}).json()["id"]


def add_order(client, customer_id, item_ids, timestamp=100):
    order = {"customer_id": customer_id, "timestamp": timestamp, "notes": "extra spicy", "item_ids": item_ids}
    return client.post("/orders", json=order).json()["id"]


def test_customer_create_read_update_delete(client):
    id = add_customer(client)
    assert client.get(f"/customers/{id}").json() == {"id": id, "name": "Asha", "phone": "555-555-0101"}

    client.put(f"/customers/{id}", json={"name": "Ravi", "phone": "555-555-0102"})
    assert client.get(f"/customers/{id}").json()["name"] == "Ravi"

    client.delete(f"/customers/{id}")
    assert "error" in client.get(f"/customers/{id}").json()


def test_customer_requires_phone(client):
    assert client.post("/customers", json={"name": "Asha"}).status_code == 422


def test_customer_filters_and_limit(client):
    add_customer(client, "Asha", "555-555-0101")
    add_customer(client, "Ravi", "555-555-0102")
    assert [c["name"] for c in client.get("/customers?phone=555-555-0102").json()["customers"]] == ["Ravi"]
    assert [c["name"] for c in client.get("/customers?name=ash").json()["customers"]] == ["Asha"]
    assert len(client.get("/customers?limit=1").json()["customers"]) == 1


def test_item_create_read_update_delete(client):
    id = add_item(client)
    assert client.get(f"/items/{id}").json() == {"id": id, "name": "Masala Dosa", "price": 9.99}

    client.put(f"/items/{id}", json={"name": "Onion Dosa", "price": 11.5})
    assert client.get(f"/items/{id}").json()["price"] == 11.5

    client.delete(f"/items/{id}")
    assert "error" in client.get(f"/items/{id}").json()


def test_item_price_filter(client):
    add_item(client, "Plain Dosa", 7)
    add_item(client, "Special Dosa", 15)
    items = client.get("/items?min_price=10&max_price=20").json()["items"]
    assert [i["name"] for i in items] == ["Special Dosa"]


def test_order_create_read_update_delete(client):
    customer = add_customer(client)
    plain, onion = add_item(client, "Plain Dosa", 7), add_item(client, "Onion Dosa", 9)
    id = add_order(client, customer, [plain, onion])

    order = client.get(f"/orders/{id}").json()
    assert order["order"]["customer_id"] == customer
    assert {i["name"] for i in order["items"]} == {"Plain Dosa", "Onion Dosa"}

    client.put(f"/orders/{id}", json={"customer_id": customer, "timestamp": 200, "item_ids": [onion]})
    assert [i["name"] for i in client.get(f"/orders/{id}").json()["items"]] == ["Onion Dosa"]

    client.delete(f"/orders/{id}")
    assert "error" in client.get(f"/orders/{id}").json()


def test_orders_filtered_by_customer(client):
    asha, ravi = add_customer(client, "Asha", "1"), add_customer(client, "Ravi", "2")
    item = add_item(client)
    add_order(client, asha, [item])
    ravis = add_order(client, ravi, [item])
    assert [o["id"] for o in client.get(f"/orders?customer_id={ravi}").json()["orders"]] == [ravis]


@pytest.mark.parametrize("query", [
    "SELECT * FROM customers WHERE phone = '1'",
    "SELECT * FROM orders WHERE customer_id = 1",
    "SELECT * FROM orders WHERE timestamp >= '1' AND timestamp <= '2'",
])
def test_lookups_use_an_index(client, query):
    with main.connect_database() as con:
        plan = con.execute("EXPLAIN QUERY PLAN " + query).fetchall()
    assert "USING INDEX" in plan[0]["detail"]
