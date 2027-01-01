"""Tests for /api/income."""


def _income(client, date, amount, source="salary", desc="Salary"):
    return client.post("/api/income", json={
        "date": date, "amount": amount, "description": desc, "source": source,
    })


# --- Income CRUD ---

def test_income_crud(client):
    created = _income(client, "2026-08-01", 32000).json()
    assert created["source"] == "salary"
    assert created["wallet_id"] is None  # income need not hit a wallet

    listed = client.get("/api/income?month=2026-08").json()
    assert len(listed) == 1

    updated = client.put(f"/api/income/{created['id']}", json={
        "date": "2026-08-02", "amount": 33000, "description": "Salary + bonus", "source": "salary",
    }).json()
    assert updated["amount"] == 33000

    assert client.delete(f"/api/income/{created['id']}").json() == {"ok": True}
    assert client.get("/api/income").json() == []


def test_income_rejects_bad_source_and_amount(client):
    assert client.post("/api/income", json={
        "date": "2026-08-01", "amount": 100, "description": "X", "source": "gambling",
    }).status_code == 400
    assert client.post("/api/income", json={
        "date": "2026-08-01", "amount": -5, "description": "X", "source": "salary",
    }).status_code == 400


def test_r27_the_month_must_be_a_month_and_is_only_for_a_salary(client):
    body = {"date": "2026-12-31", "amount": 100, "description": "X", "source": "salary"}
    assert client.post("/api/income", json=body | {"for_month": "January"}).status_code == 422
    assert client.post("/api/income", json=body | {"for_month": "2027-13"}).status_code == 422
    assert client.post("/api/income", json=body | {"source": "refund", "for_month": "2027-01"}).json()["for_month"] is None


def test_income_filters_by_source(client):
    _income(client, "2026-08-01", 32000, "salary")
    _income(client, "2026-08-05", 200, "refund")
    assert len(client.get("/api/income?source=refund").json()) == 1


# --- Cash flow ---
