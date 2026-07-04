"""Tests for the Insurance & Protection Vault router (/api/insurance)."""
from datetime import date, timedelta


def _life_policy(**over):
    body = {
        "type": "life",
        "insurer": "AIA",
        "premium": 25000,
        "billing_cycle": "yearly",
        "renewal_date": "2026-12-01",
        "coverage_amount": 1000000,
    }
    body.update(over)
    return body


# --- CRUD ---

def test_create_policy_basics(client):
    resp = client.post("/api/insurance", json=_life_policy())
    assert resp.status_code == 200
    p = resp.json()
    assert p["type"] == "life"
    assert p["insurer"] == "AIA"
    assert p["premium"] == 25000
    assert p["active"] is True
    assert p["tax_deductible"] is False  # FR-7 default off
    assert p["subscription_id"]  # FR-5 linked subscription id present


def test_create_requires_positive_premium(client):
    resp = client.post("/api/insurance", json=_life_policy(premium=0))
    assert resp.status_code == 400


def test_create_rejects_negative_coverage(client):
    resp = client.post("/api/insurance", json=_life_policy(coverage_amount=-1))
    assert resp.status_code == 400


def test_create_rejects_bad_type(client):
    resp = client.post("/api/insurance", json=_life_policy(type="spaceship"))
    assert resp.status_code == 400


def test_create_rejects_bad_date(client):
    resp = client.post("/api/insurance", json=_life_policy(renewal_date="2026-13-99"))
    assert resp.status_code == 400


def test_update_policy(client):
    created = client.post("/api/insurance", json=_life_policy()).json()
    body = _life_policy(premium=30000)
    resp = client.put(f"/api/insurance/{created['id']}", json=body)
    assert resp.status_code == 200
    assert resp.json()["premium"] == 30000


def test_update_nonexistent_returns_404(client):
    resp = client.put("/api/insurance/nope", json=_life_policy())
    assert resp.status_code == 404


# --- Soft delete (FR-3) + subscription linking (FR-5/FR-6) ---

def test_subscription_auto_created_on_policy_create(client):
    created = client.post("/api/insurance", json=_life_policy()).json()
    subs = client.get("/api/subscriptions").json()
    sub = next(s for s in subs if s["id"] == created["subscription_id"])
    assert sub["amount"] == 25000
    assert sub["billing_cycle"] == "yearly"
    assert sub["billing_day"] == 1  # from renewal_date 2026-12-01 -> day 1
    assert sub["active"] is True


def test_soft_delete_hides_policy_and_deactivates_subscription(client):
    created = client.post("/api/insurance", json=_life_policy()).json()
    resp = client.delete(f"/api/insurance/{created['id']}")
    assert resp.status_code == 200

    # Hidden by default (FR-3)
    ids = [p["id"] for p in client.get("/api/insurance").json()]
    assert created["id"] not in ids
    # Shown with include_inactive
    all_ids = [p["id"] for p in client.get("/api/insurance?include_inactive=true").json()]
    assert created["id"] in all_ids
    # Not hard-deleted
    inactive = next(p for p in client.get("/api/insurance?include_inactive=true").json()
                    if p["id"] == created["id"])
    assert inactive["active"] is False
    # Linked subscription deactivated, no orphan (FR-6)
    sub = next(s for s in client.get("/api/subscriptions").json()
               if s["id"] == created["subscription_id"])
    assert sub["active"] is False


def test_edit_premium_syncs_subscription(client):
    created = client.post("/api/insurance", json=_life_policy()).json()
    client.put(f"/api/insurance/{created['id']}", json=_life_policy(premium=40000))
    sub = next(s for s in client.get("/api/subscriptions").json()
               if s["id"] == created["subscription_id"])
    assert sub["amount"] == 40000


# --- Tax guardrails (FR-7..FR-10) ---

def test_tax_flag_blocked_for_protection_only_types(client):
    for t in ("travel", "auto", "gadget", "home"):
        resp = client.post("/api/insurance", json=_life_policy(
            type=t, tax_deductible=True, tax_deduction_bucket="health_self"))
        assert resp.status_code == 400, t
        assert "not PIT-deductible" in resp.json()["detail"]


def test_life_deductible_defaults_amount_to_premium(client):
    resp = client.post("/api/insurance", json=_life_policy(
        tax_deductible=True, tax_deduction_bucket="life"))
    assert resp.status_code == 200
    p = resp.json()
    assert p["tax_deductible"] is True
    assert p["tax_deductible_amount"] == 25000  # defaulted to premium (FR-10)


def test_deductible_requires_bucket(client):
    resp = client.post("/api/insurance", json=_life_policy(tax_deductible=True))
    assert resp.status_code == 400


def test_accident_requires_health_portion_amount(client):
    # No amount -> rejected (FR-9)
    resp = client.post("/api/insurance", json=_life_policy(
        type="accident", tax_deductible=True, tax_deduction_bucket="health_self"))
    assert resp.status_code == 400
    # With explicit health portion -> allowed, uses that amount (not full premium)
    resp = client.post("/api/insurance", json=_life_policy(
        type="accident", tax_deductible=True, tax_deduction_bucket="health_self",
        tax_deductible_amount=5000))
    assert resp.status_code == 200
    assert resp.json()["tax_deductible_amount"] == 5000


def test_non_deductible_clears_tax_fields(client):
    resp = client.post("/api/insurance", json=_life_policy(
        tax_deductible=False, tax_deduction_bucket="life", tax_deductible_amount=999))
    p = resp.json()
    assert p["tax_deductible"] is False
    assert p["tax_deduction_bucket"] is None
    assert p["tax_deductible_amount"] is None


def test_invalid_bucket_rejected(client):
    resp = client.post("/api/insurance", json=_life_policy(
        tax_deductible=True, tax_deduction_bucket="made_up"))
    assert resp.status_code == 400


# --- Document path safety ---

def test_document_path_traversal_rejected(client):
    resp = client.post("/api/insurance", json=_life_policy(document_path="../../etc/passwd"))
    assert resp.status_code == 400


def test_document_path_sanitised_to_files_dir(client):
    resp = client.post("/api/insurance", json=_life_policy(document_path="policy.pdf"))
    assert resp.json()["document_path"] == "files/policy.pdf"


# --- Renewals (FR-14) ---

def test_renewals_sorted_by_date(client):
    d1 = (date.today() + timedelta(days=30)).isoformat()
    d2 = (date.today() + timedelta(days=5)).isoformat()
    d3 = (date.today() + timedelta(days=60)).isoformat()
    client.post("/api/insurance", json=_life_policy(insurer="A", renewal_date=d1))
    client.post("/api/insurance", json=_life_policy(insurer="B", renewal_date=d2))
    client.post("/api/insurance", json=_life_policy(insurer="C", renewal_date=d3))
    rows = client.get("/api/insurance/renewals").json()
    dates = [r["renewal_date"] for r in rows]
    assert dates == sorted(dates)
    assert dates[0] == d2
    assert rows[0]["days_until_renewal"] == 5


# --- Claims (FR-12/FR-13) ---

def test_claim_create_list_and_status(client):
    policy = client.post("/api/insurance", json=_life_policy()).json()
    pid = policy["id"]
    claim = client.post(f"/api/insurance/{pid}/claims", json={
        "date": "2026-05-01", "amount_claimed": 8000, "amount_paid": 6000,
    }).json()
    assert claim["status"] == "submitted"

    listed = client.get(f"/api/insurance/{pid}/claims").json()
    assert len(listed["claims"]) == 1
    assert listed["totals"]["claimed"] == 8000
    assert listed["totals"]["paid"] == 6000

    # Update status (FR-12)
    resp = client.put(f"/api/insurance/{pid}/claims/{claim['id']}", json={"status": "paid"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "paid"


def test_claim_bad_status_rejected(client):
    policy = client.post("/api/insurance", json=_life_policy()).json()
    resp = client.post(f"/api/insurance/{policy['id']}/claims", json={
        "date": "2026-05-01", "status": "banana"})
    assert resp.status_code == 400


def test_claim_on_missing_policy_404(client):
    resp = client.post("/api/insurance/nope/claims", json={"date": "2026-05-01"})
    assert resp.status_code == 404


# --- AI tool path (FR-18/FR-19) ---

def test_ai_tool_add_policy_applies_guardrails(client):
    from routers.chat import _execute_tool
    # travel can never be deductible even via the AI tool
    res = _execute_tool("add_insurance_policy", {
        "type": "travel", "insurer": "Bangkok Insurance", "premium": 1500,
        "tax_deductible": True, "tax_deduction_bucket": "health_self"})
    assert res["ok"] is False
    assert "not PIT-deductible" in res["error"]


def test_ai_tool_add_policy_success(client):
    from routers.chat import _execute_tool
    res = _execute_tool("add_insurance_policy", {
        "type": "health", "insurer": "Muang Thai", "premium": 20000})
    assert res["ok"] is True
    assert res["type"] == "health"
    # Confirm it created a linked subscription too via list tool
    listed = _execute_tool("list_insurance", {})
    assert any(p["insurer"] == "Muang Thai" for p in listed["policies"])
