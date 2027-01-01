"""Pydantic request/response schemas."""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Wallet(BaseModel):
    name: str
    budget: float
    color: str = "#6366f1"
    icon: str = "💰"


class Category(BaseModel):
    name: str
    wallet_id: str
    type: Optional[str] = None  # a tag: daily|subscription|unexpected
    budget: Optional[float] = Field(None, gt=0)  # a monthly limit that only informs


class Expense(BaseModel):
    date: str
    amount: float
    description: str
    category_id: str
    wallet_id: str
    type: Optional[Literal["planned", "unexpected"]] = None


class NewExpense(Expense):
    slip_ref: Optional[str] = Field(None, max_length=300)  # only when it is added, so an edit cannot lose it


class Subscription(BaseModel):
    name: str
    amount: float
    billing_day: int = 1
    billing_cycle: str = "monthly"  # 'monthly' | 'yearly'
    renewal_date: Optional[str] = None  # YYYY-MM-DD, used for yearly
    wallet_id: str
    active: bool = True


class InsurancePolicy(BaseModel):
    type: str  # health|life|accident|travel|auto|gadget|home|pension
    insurer: str
    policy_number: Optional[str] = None
    premium: float
    billing_cycle: str = "yearly"  # 'monthly' | 'yearly'
    renewal_date: Optional[str] = None  # YYYY-MM-DD
    coverage_amount: Optional[float] = None
    beneficiary: Optional[str] = None
    deductible: Optional[float] = None  # policy excess (NOT the tax field)
    tax_deductible: bool = False
    tax_deduction_bucket: Optional[str] = None  # life|health_self|health_parent|pension
    tax_deductible_amount: Optional[float] = None
    document_path: Optional[str] = None
    notes: Optional[str] = None
    # Wallet to charge the auto-created subscription to. Optional; defaults to
    # the first wallet. Stored on the subscription, not on the policy itself.
    wallet_id: Optional[str] = None
    active: bool = True


class InsuranceClaim(BaseModel):
    date: str  # YYYY-MM-DD
    amount_claimed: Optional[float] = None
    amount_paid: Optional[float] = None
    status: str = "submitted"  # submitted|approved|paid|rejected
    notes: Optional[str] = None


class ClaimStatusUpdate(BaseModel):
    status: str  # submitted|approved|paid|rejected


class MasterWalletAdjust(BaseModel):
    amount: float  # positive = add, negative = subtract


class ChatHistoryItem(BaseModel):
    role: str
    content: str


class Screen(BaseModel):
    """What the open page shows, sent along with a chat message."""
    page: str
    title: str
    filters: dict[str, str] = {}
    rows: list[dict[str, str | float | None]] = []
    totals: dict[str, str | float] = {}


class ChatMessage(BaseModel):
    message: str
    screen: Optional[Screen] = None
    session_id: Optional[str] = None
    history: list[ChatHistoryItem] = []


class Income(BaseModel):
    date: str  # YYYY-MM-DD
    amount: float
    description: str
    source: str = "other"  # salary|transfer|refund|interest|investment|other
    wallet_id: Optional[str] = None
    for_month: Optional[str] = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")  # the month a salary counts for
