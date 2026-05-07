from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module


@pytest.fixture
def client() -> TestClient:
    return TestClient(main_module.app)


@pytest.fixture
def mocked_resources(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    calls: dict[str, list] = {
        "customer_get": [],
        "order_get": [],
        "orderdetail_get": [],
    }

    customer = SimpleNamespace(
        get=lambda template: calls["customer_get"].append(template)
        or {
            "items": [
                {
                    "customerNumber": 103,
                    "customerName": "Atelier graphique",
                }
            ]
        },
        get_by_id=lambda customer_id: {"customerNumber": int(customer_id)},
        post=lambda new_data: "999",
        put=lambda customer_id, new_data: 1,
        delete=lambda customer_id: 1,
    )

    order = SimpleNamespace(
        get=lambda template: calls["order_get"].append(template)
        or {"items": [{"orderNumber": 10100, "status": "Shipped"}]},
        get_by_id=lambda order_id: {"orderNumber": int(order_id), "status": "Shipped"},
        post=lambda new_data: "10199",
        put=lambda order_id, new_data: 1,
        delete=lambda order_id: 1,
    )

    order_detail = SimpleNamespace(
        get=lambda template: calls["orderdetail_get"].append(template)
        or {
            "items": [
                {
                    "orderNumber": 10100,
                    "productCode": "S10_1678",
                    "quantityOrdered": 30,
                    "priceEach": "95.70",
                    "orderLineNumber": 3,
                }
            ]
        },
        get_by_key=lambda order_number, product_code: {
            "orderNumber": order_number,
            "productCode": product_code,
            "quantityOrdered": 30,
            "priceEach": "95.70",
            "orderLineNumber": 3,
        },
        post=lambda new_data: "10100|S10_1678",
        put_by_key=lambda order_number, product_code, new_data: 1,
        delete_by_key=lambda order_number, product_code: 1,
    )

    monkeypatch.setattr(main_module, "customer_resource", customer)
    monkeypatch.setattr(main_module, "order_resource", order)
    monkeypatch.setattr(main_module, "order_details_resource", order_detail)

    return SimpleNamespace(
        customer=customer, order=order, order_detail=order_detail, calls=calls
    )


def test_assignment_routes_registered() -> None:
    route_methods: dict[str, set[str]] = {}
    for route in main_module.app.routes:
        if not hasattr(route, "methods"):
            continue
        route_methods.setdefault(route.path, set()).update(route.methods or set())

    assert {"GET", "POST"}.issubset(route_methods["/customers"])
    assert {"GET", "PUT", "DELETE"}.issubset(route_methods["/customers/{customerNumber}"])

    assert {"GET", "POST"}.issubset(route_methods["/orders"])
    assert {"GET", "PUT", "DELETE"}.issubset(route_methods["/orders/{orderNumber}"])

    assert {"GET", "POST"}.issubset(route_methods["/orderdetails"])
    assert {"GET"}.issubset(route_methods["/orders/{orderNumber}/orderdetails"])
    assert {"GET", "PUT", "DELETE"}.issubset(
        route_methods["/orders/{orderNumber}/orderdetails/{productCode}"]
    )


def test_customer_collection_routes(client: TestClient, mocked_resources: SimpleNamespace) -> None:
    get_resp = client.get("/customers", params={"city": "NYC"})
    assert get_resp.status_code == 200
    assert mocked_resources.calls["customer_get"] == [{"city": "NYC"}]
    assert get_resp.json()["items"][0]["customerNumber"] == 103

    post_resp = client.post("/customers", json={"customerName": "New Customer"})
    assert post_resp.status_code == 200
    assert post_resp.json() == "999"


def test_customer_item_routes_success(
    client: TestClient, mocked_resources: SimpleNamespace
) -> None:
    get_resp = client.get("/customers/103")
    assert get_resp.status_code == 200
    assert get_resp.json()["customerNumber"] == 103

    put_resp = client.put("/customers/103", json={"customerName": "Updated Name"})
    assert put_resp.status_code == 200
    assert put_resp.json() == {"updated": 1}

    delete_resp = client.delete("/customers/103")
    assert delete_resp.status_code == 200
    assert delete_resp.json() == {"deleted": 1}


def test_customer_item_routes_error_mapping(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing_customer = SimpleNamespace(
        get=lambda template: {"items": []},
        get_by_id=lambda customer_id: (_ for _ in ()).throw(
            ValueError("No customer with customerNumber 404")
        ),
        post=lambda new_data: (_ for _ in ()).throw(ValueError("Bad customer payload")),
        put=lambda customer_id, new_data: 0,
        delete=lambda customer_id: 0,
    )
    monkeypatch.setattr(main_module, "customer_resource", failing_customer)

    assert client.get("/customers/404").status_code == 404
    assert client.post("/customers", json={}).status_code == 400
    assert client.put("/customers/404", json={"customerName": "x"}).status_code == 404
    assert client.delete("/customers/404").status_code == 404


def test_order_routes_success(client: TestClient, mocked_resources: SimpleNamespace) -> None:
    get_resp = client.get("/orders", params={"status": "Shipped"})
    assert get_resp.status_code == 200
    assert mocked_resources.calls["order_get"] == [{"status": "Shipped"}]
    assert get_resp.json()["items"][0]["orderNumber"] == 10100

    post_resp = client.post(
        "/orders",
        json={
            "orderDate": "2026-05-06",
            "requiredDate": "2026-05-20",
            "status": "In Process",
            "customerNumber": 103,
        },
    )
    assert post_resp.status_code == 200
    assert post_resp.json() == "10199"

    get_by_id_resp = client.get("/orders/10100")
    assert get_by_id_resp.status_code == 200
    assert get_by_id_resp.json()["orderNumber"] == 10100

    put_resp = client.put("/orders/10100", json={"status": "Shipped"})
    assert put_resp.status_code == 200
    assert put_resp.json() == {"updated": 1}

    delete_resp = client.delete("/orders/10100")
    assert delete_resp.status_code == 200
    assert delete_resp.json() == {"deleted": 1}


def test_order_routes_error_mapping(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    failing_order = SimpleNamespace(
        get=lambda template: {"items": []},
        get_by_id=lambda order_id: (_ for _ in ()).throw(
            ValueError("No order with orderNumber 404")
        ),
        post=lambda new_data: (_ for _ in ()).throw(ValueError("Bad order payload")),
        put=lambda order_id, new_data: 0,
        delete=lambda order_id: 0,
    )
    monkeypatch.setattr(main_module, "order_resource", failing_order)

    assert client.get("/orders/404").status_code == 404
    assert client.post("/orders", json={}).status_code == 400
    assert client.put("/orders/404", json={"status": "x"}).status_code == 404
    assert client.delete("/orders/404").status_code == 404


def test_order_detail_routes_success(
    client: TestClient, mocked_resources: SimpleNamespace
) -> None:
    all_resp = client.get("/orderdetails", params={"orderNumber": "10100"})
    assert all_resp.status_code == 200
    assert mocked_resources.calls["orderdetail_get"] == [{"orderNumber": 10100}]
    assert all_resp.json()["items"][0]["productCode"] == "S10_1678"

    by_order_resp = client.get("/orders/10100/orderdetails")
    assert by_order_resp.status_code == 200
    assert mocked_resources.calls["orderdetail_get"][-1] == {"orderNumber": 10100}

    get_by_key_resp = client.get("/orders/10100/orderdetails/S10_1678")
    assert get_by_key_resp.status_code == 200
    assert get_by_key_resp.json()["productCode"] == "S10_1678"

    post_resp = client.post(
        "/orderdetails",
        json={
            "orderNumber": 10100,
            "productCode": "S10_1678",
            "quantityOrdered": 30,
            "priceEach": "95.70",
            "orderLineNumber": 3,
        },
    )
    assert post_resp.status_code == 200
    assert post_resp.json() == "10100|S10_1678"

    put_resp = client.put(
        "/orders/10100/orderdetails/S10_1678", json={"quantityOrdered": 50}
    )
    assert put_resp.status_code == 200
    assert put_resp.json() == {"updated": 1}

    delete_resp = client.delete("/orders/10100/orderdetails/S10_1678")
    assert delete_resp.status_code == 200
    assert delete_resp.json() == {"deleted": 1}


def test_order_detail_routes_error_mapping(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing_order_detail = SimpleNamespace(
        get=lambda template: {"items": []},
        get_by_key=lambda order_number, product_code: (_ for _ in ()).throw(
            ValueError("No order detail")
        ),
        post=lambda new_data: (_ for _ in ()).throw(ValueError("Bad order detail payload")),
        put_by_key=lambda order_number, product_code, new_data: 0,
        delete_by_key=lambda order_number, product_code: 0,
    )
    monkeypatch.setattr(main_module, "order_details_resource", failing_order_detail)

    assert client.get("/orders/404/orderdetails/ABC").status_code == 404
    assert client.post("/orderdetails", json={}).status_code == 400
    assert client.put("/orders/404/orderdetails/ABC", json={"quantityOrdered": 1}).status_code == 404
    assert client.delete("/orders/404/orderdetails/ABC").status_code == 404
