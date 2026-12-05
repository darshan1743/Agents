from fastapi.testclient import TestClient


def test_order_crud_lifecycle(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/orders",
        json={
            "customer_email": "sre@example.com",
            "item_name": "Inference Cluster",
            "quantity": 3,
            "unit_price_cents": 2500,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    order_id = created["id"]
    assert created["status"] == "pending"
    assert created["quantity"] == 3

    get_resp = client.get(f"/api/v1/orders/{order_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["item_name"] == "Inference Cluster"

    list_resp = client.get("/api/v1/orders")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    patch_resp = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "completed"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "completed"


def test_get_missing_order_returns_404(client: TestClient) -> None:
    resp = client.get("/api/v1/orders/99999")
    assert resp.status_code == 404
