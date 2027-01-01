"""Insurance & Protection Vault router (FR-1..FR-20).

The tax-flag guardrails (FR-7..FR-10) and enum allowlists live here as plain
functions so the AI tools in chat.py can reuse the EXACT same validation — the
trust boundary is enforced server-side, never delegated to the client.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException

from db import get_db, insert, new_id, row_to_dict, update
from models import ClaimStatusUpdate, InsuranceClaim, InsurancePolicy

router = APIRouter(prefix="/api/insurance", tags=["insurance"])

# --- Allowlists (reject anything outside these) ---
POLICY_TYPES = {"health", "life", "accident", "travel", "auto", "gadget", "home", "pension"}
BILLING_CYCLES = {"monthly", "yearly"}
CLAIM_STATUSES = {"submitted", "approved", "paid", "rejected"}
TAX_BUCKETS = {"life", "health_self", "health_parent", "pension"}
# Types that may carry tax_deductible=1 with no extra proof.
TAX_ELIGIBLE_TYPES = {"life", "health", "pension"}
# Types the Thai Revenue Department gives ZERO relief for — hard-blocked.
TAX_BLOCKED_TYPES = {"travel", "auto", "gadget", "home"}
# Pure life/health default their deductible amount to the full premium (FR-10).
PREMIUM_DEFAULT_TYPES = {"life", "health"}


class ValidationError(Exception):
    """Raised for any bad input; callers map it to HTTP 400 / tool error."""


def _valid_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False


def _safe_document_path(value: str | None) -> str | None:
    """Never trust a client path. Reject absolute paths / traversal; store only
    a basename under the server-controlled `files/` prefix (DATA_DIR/files)."""
    if value is None or value == "":
        return None
    if value.startswith("/") or value.startswith("\\") or ".." in value:
        raise ValidationError("document_path must be a relative filename without '..'")
    # Keep only the final component, then re-root it under our managed dir.
    name = value.replace("\\", "/").split("/")[-1]
    if not name:
        raise ValidationError("document_path is empty after sanitisation")
    return f"files/{name}"


def validate_and_normalize_policy(data: dict) -> dict:
    """Validate FR-2/FR-4 and apply the tax guardrails (FR-7..FR-10).

    `data` is a plain dict (model_dump or AI-tool args). Returns the cleaned
    field dict ready to persist (without id/subscription_id). Raises
    ValidationError with a human-readable reason on any violation.
    """
    ptype = data.get("type")
    if ptype not in POLICY_TYPES:
        raise ValidationError(
            f"Invalid type '{ptype}'. Must be one of: {', '.join(sorted(POLICY_TYPES))}"
        )

    insurer = (data.get("insurer") or "").strip()
    if not insurer:
        raise ValidationError("insurer is required")

    premium = data.get("premium")
    if premium is None or not isinstance(premium, (int, float)) or premium <= 0:
        raise ValidationError("premium must be > 0")

    cycle = data.get("billing_cycle") or "yearly"
    if cycle not in BILLING_CYCLES:
        raise ValidationError(
            f"Invalid billing_cycle '{cycle}'. Must be one of: {', '.join(sorted(BILLING_CYCLES))}"
        )

    coverage = data.get("coverage_amount")
    if coverage is not None and coverage < 0:
        raise ValidationError("coverage_amount must be >= 0")

    renewal_date = data.get("renewal_date")
    if renewal_date not in (None, "") and not _valid_date(renewal_date):
        raise ValidationError("renewal_date must be a valid YYYY-MM-DD date")

    document_path = _safe_document_path(data.get("document_path"))

    # --- Tax guardrails (the correctness/trust boundary) ---
    tax_deductible = 1 if data.get("tax_deductible") else 0
    bucket = data.get("tax_deduction_bucket") or None
    amount = data.get("tax_deductible_amount")

    if bucket is not None and bucket not in TAX_BUCKETS:
        raise ValidationError(
            f"Invalid tax_deduction_bucket '{bucket}'. Must be one of: "
            f"{', '.join(sorted(TAX_BUCKETS))}"
        )

    if tax_deductible == 1:
        if ptype in TAX_BLOCKED_TYPES:
            raise ValidationError(
                f"'{ptype}' insurance is not PIT-deductible in Thailand; "
                "tax_deductible cannot be set."
            )
        if ptype == "accident":
            # FR-9: only the explicit health-classified PORTION qualifies.
            if amount is None or amount <= 0:
                raise ValidationError(
                    "accident policies need an explicit tax_deductible_amount "
                    "(the health-classified portion) to be tax_deductible"
                )
            if not bucket:
                raise ValidationError(
                    "tax_deduction_bucket is required when tax_deductible is set"
                )
        elif ptype in TAX_ELIGIBLE_TYPES:
            # FR-10: require a bucket; default the amount to premium for life/health.
            if not bucket:
                raise ValidationError(
                    "tax_deduction_bucket is required when tax_deductible is set"
                )
            if amount is None and ptype in PREMIUM_DEFAULT_TYPES:
                amount = premium
        else:  # pragma: no cover - all types covered above
            raise ValidationError(f"'{ptype}' cannot be tax_deductible")
        if amount is not None and amount < 0:
            raise ValidationError("tax_deductible_amount must be >= 0")
    else:
        # Not deductible: keep the supporting fields null so nothing leaks to #2.
        bucket = None
        amount = None

    return {
        "type": ptype,
        "insurer": insurer,
        "policy_number": data.get("policy_number"),
        "premium": float(premium),
        "billing_cycle": cycle,
        "renewal_date": renewal_date or None,
        "coverage_amount": coverage,
        "beneficiary": data.get("beneficiary"),
        "deductible": data.get("deductible"),
        "tax_deductible": tax_deductible,
        "tax_deduction_bucket": bucket,
        "tax_deductible_amount": amount,
        "document_path": document_path,
        "notes": data.get("notes"),
    }


# --- Subscription linking (FR-5/FR-6) ---

def _billing_day(renewal_date: str | None) -> int:
    if renewal_date and _valid_date(renewal_date):
        return date.fromisoformat(renewal_date).day
    return 1


def _pick_wallet_id(conn, wallet_id: str | None) -> str:
    """Resolve the wallet to bill premiums to. Prefer the caller's choice;
    otherwise fall back to the first wallet (subscriptions.wallet_id is NOT NULL)."""
    if wallet_id:
        r = conn.execute("SELECT id FROM wallets WHERE id=?", (wallet_id,)).fetchone()
        if r:
            return r["id"]
        raise ValidationError(f"Wallet '{wallet_id}' not found")
    r = conn.execute("SELECT id FROM wallets ORDER BY rowid LIMIT 1").fetchone()
    if not r:
        raise ValidationError("No wallet exists to charge the premium to")
    return r["id"]


def _sub_name(policy: dict) -> str:
    return f"{policy['insurer']} {policy['type']} insurance"


def _create_linked_subscription(conn, policy: dict, wallet_id: str) -> str:
    sid = new_id()
    insert(conn, "subscriptions", {
        "id": sid,
        "name": _sub_name(policy),
        "amount": policy["premium"],
        "billing_day": _billing_day(policy.get("renewal_date")),
        "billing_cycle": policy["billing_cycle"],
        "renewal_date": policy.get("renewal_date"),
        "wallet_id": wallet_id,
        "active": 1,
    })
    return sid


def _sync_linked_subscription(conn, policy: dict) -> None:
    """Keep the linked subscription in step with premium/cycle/renewal (FR-6)."""
    sub_id = policy.get("subscription_id")
    if not sub_id:
        return
    if not conn.execute("SELECT 1 FROM subscriptions WHERE id=?", (sub_id,)).fetchone():
        return
    update(conn, "subscriptions", sub_id, {
        "name": _sub_name(policy),
        "amount": policy["premium"],
        "billing_day": _billing_day(policy.get("renewal_date")),
        "billing_cycle": policy["billing_cycle"],
        "renewal_date": policy.get("renewal_date"),
        "active": 1 if policy.get("active", 1) else 0,
    })


# --- Serialization ---

def _policy_out(row) -> dict:
    d = row_to_dict(row)  # converts `active` to bool
    if "tax_deductible" in d:
        d["tax_deductible"] = bool(d["tax_deductible"])
    return d


def _get_policy(conn, policy_id: str) -> dict | None:
    r = conn.execute("SELECT * FROM insurance_policies WHERE id=?", (policy_id,)).fetchone()
    return _policy_out(r) if r else None


# --- Shared create helper (used by the router AND the AI tool) ---

def create_policy_record(conn, data: dict) -> dict:
    """Validate, persist the policy + its linked subscription, return the row.

    Raises ValidationError on bad input. `conn` is an open connection so this
    stays one atomic unit of work for both the HTTP route and the chat tool.
    """
    fields = validate_and_normalize_policy(data)
    wallet_id = _pick_wallet_id(conn, data.get("wallet_id"))
    sub_id = _create_linked_subscription(conn, fields, wallet_id)
    item = {
        "id": new_id(),
        **fields,
        "subscription_id": sub_id,
        "active": 1 if data.get("active", True) else 0,
    }
    insert(conn, "insurance_policies", item)
    return _get_policy(conn, item["id"])


# --- Endpoints (FR-20) ---

@router.get("")
def list_policies(include_inactive: bool = False):
    """List policies. Inactive hidden unless include_inactive=true (FR-3)."""
    sql = "SELECT * FROM insurance_policies"
    if not include_inactive:
        sql += " WHERE active = 1"
    with get_db() as conn:
        return [_policy_out(r) for r in conn.execute(sql)]


@router.get("/renewals")
def upcoming_renewals():
    """Active policies with a renewal date, soonest first (FR-14)."""
    today = date.today()
    with get_db() as conn:
        rows = [_policy_out(r) for r in conn.execute(
            "SELECT * FROM insurance_policies "
            "WHERE active = 1 AND renewal_date IS NOT NULL AND renewal_date != '' "
            "ORDER BY renewal_date ASC"
        )]
    for p in rows:
        try:
            p["days_until_renewal"] = (date.fromisoformat(p["renewal_date"]) - today).days
        except (ValueError, TypeError):
            p["days_until_renewal"] = None
    return rows


@router.post("")
def create_policy(policy: InsurancePolicy):
    try:
        with get_db() as conn:
            return create_policy_record(conn, policy.model_dump())
    except ValidationError as e:
        raise HTTPException(400, str(e))


@router.put("/{policy_id}")
def update_policy(policy_id: str, policy: InsurancePolicy):
    try:
        fields = validate_and_normalize_policy(policy.model_dump())
    except ValidationError as e:
        raise HTTPException(400, str(e))
    with get_db() as conn:
        existing = _get_policy(conn, policy_id)
        if not existing:
            raise HTTPException(404, "Policy not found")
        fields["active"] = 1 if policy.active else 0
        update(conn, "insurance_policies", policy_id, fields)
        merged = _get_policy(conn, policy_id)
        # FR-6: keep the linked subscription in sync with premium/cycle/active.
        _sync_linked_subscription(conn, merged)
        return merged


@router.delete("/{policy_id}")
def delete_policy(policy_id: str):
    """Soft-delete (FR-3): active=0, and deactivate the linked subscription (FR-6)."""
    with get_db() as conn:
        policy = _get_policy(conn, policy_id)
        if not policy:
            raise HTTPException(404, "Policy not found")
        update(conn, "insurance_policies", policy_id, {"active": 0})
        sub_id = policy.get("subscription_id")
        if sub_id:
            conn.execute("UPDATE subscriptions SET active = 0 WHERE id = ?", (sub_id,))
    return {"ok": True}


# --- Claims (FR-12/FR-13) ---

@router.get("/{policy_id}/claims")
def list_claims(policy_id: str):
    with get_db() as conn:
        if not conn.execute(
            "SELECT 1 FROM insurance_policies WHERE id=?", (policy_id,)
        ).fetchone():
            raise HTTPException(404, "Policy not found")
        claims = [row_to_dict(r) for r in conn.execute(
            "SELECT * FROM insurance_claims WHERE policy_id=? ORDER BY date DESC", (policy_id,)
        )]
    totals = {
        "claimed": sum(c["amount_claimed"] or 0 for c in claims),
        "paid": sum(c["amount_paid"] or 0 for c in claims),
    }
    return {"claims": claims, "totals": totals}


@router.post("/{policy_id}/claims")
def create_claim(policy_id: str, claim: InsuranceClaim):
    if not _valid_date(claim.date):
        raise HTTPException(400, "claim date must be a valid YYYY-MM-DD date")
    if claim.status not in CLAIM_STATUSES:
        raise HTTPException(
            400, f"Invalid status. Must be one of: {', '.join(sorted(CLAIM_STATUSES))}"
        )
    with get_db() as conn:
        if not conn.execute(
            "SELECT 1 FROM insurance_policies WHERE id=?", (policy_id,)
        ).fetchone():
            raise HTTPException(404, "Policy not found")
        item = {"id": new_id(), "policy_id": policy_id, **claim.model_dump()}
        insert(conn, "insurance_claims", item)
    return item


@router.put("/{policy_id}/claims/{claim_id}")
def update_claim_status(policy_id: str, claim_id: str, body: ClaimStatusUpdate):
    """Update a claim's status (FR-12)."""
    if body.status not in CLAIM_STATUSES:
        raise HTTPException(
            400, f"Invalid status. Must be one of: {', '.join(sorted(CLAIM_STATUSES))}"
        )
    with get_db() as conn:
        r = conn.execute(
            "SELECT 1 FROM insurance_claims WHERE id=? AND policy_id=?", (claim_id, policy_id)
        ).fetchone()
        if not r:
            raise HTTPException(404, "Claim not found")
        row = update(conn, "insurance_claims", claim_id, {"status": body.status})
    return row_to_dict(row)
