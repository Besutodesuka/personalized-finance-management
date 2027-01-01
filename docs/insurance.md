# 🛡️ Insurance & Protection Vault — Research, Requirements & Design Handoff

Working spec for **Feature #1** of the [Expense Tracker roadmap](../FEATURES.md). Three parts:

1. **Tax research** — how Thai personal income tax (PIT) treats insurance, and **what is *not*
   deductible** for this app's persona.
2. **Functional requirements** — what the Insurance & Protection Vault must do.
3. **Design handoff prompt** — a ready-to-paste brief for Claude to produce wireframes and a
   high-fidelity prototype.

> ⚠️ **All THB figures and caps below are illustrative, based on the 2024 tax year (PND.90/91).**
> Thai Revenue Department limits change annually. Treat every number as a **year-versioned,
> configurable setting** (`tax_rules (year, key) → value`) — never hard-code. **Verify against the
> current tax year** before relying on any figure. Last reviewed: 2026-06.

---

## Part 1 — How Thai tax treats insurance (and what doesn't count)

### 1.1 The persona

From `FEATURES.md`: a **🇹🇭 Thai citizen**, **salaried software engineer** (likely **15–25%+
marginal** bracket), who **travels**, **eats out**, plays **sport / does activities**, moves around
on **transport** (incl. motorbike), and wants to **maximize financial gain**.

The key insight that drives this feature: **most of the insurance this person actually buys is *not*
tax-deductible.** Their highest-variance risks (travel, road, gadgets) are exactly the policies the
Revenue Department gives **nothing** back for. Only life and health premiums pay back at tax time.
The Vault must make this distinction obvious so the user doesn't assume "insurance = deduction."

### 1.2 The Thai PIT deduction mechanics (insurance-relevant)

PIT is progressive (0–35%). Deductions reduce **taxable income**, so each deductible ฿1 is worth
`marginal_rate` THB back (≈ ฿0.15–0.35 for this user). Insurance-related deductions:

| Deduction bucket | Cap (2024, illustrative) | Conditions (verify yearly) |
|---|---|---|
| **Life insurance — self** | ฿100,000 | Policy term ≥ 10 years; issued by a **Thai-registered** insurer; if it pays back during the term, payout ≤ 20% of annual premium. |
| **Health insurance — self** | ฿25,000 | **Shares the ฿100,000 ceiling with life** — life + health combined cannot exceed ฿100,000. |
| **Health insurance — parents** | ฿15,000 | Each parent's assessable income ≤ ฿30,000/yr; taxpayer (or spouse) is the child; can be split between siblings. |
| **Pension / annuity life insurance** | 15% of income, max ฿200,000 | Counts inside the **combined retirement ceiling of ฿500,000** shared with RMF / SSF / ThaiESG / PVD / GPF / NSF. |
| **Social Security (SSO, ม.33)** | actual, up to ฿9,000 | Mandatory salaried contribution; auto for an employed engineer. |

> These are the **only** insurance lines that reduce PIT. Everything else is pure protection spend.

### 1.3 What is NOT deductible — mapped to this persona ⛔

| Policy this user likely holds | Persona trigger | Deductible? | Note |
|---|---|:--:|---|
| **Travel insurance** | Travels often | ❌ No | No PIT relief — buy it for protection, not tax. |
| **Auto / motorbike insurance** (พ.ร.บ. + voluntary) | Thai roads / transport | ❌ No | Neither compulsory (พ.ร.บ.) nor voluntary motor premiums are deductible. |
| **Mobile / gadget insurance** | Engineer, devices | ❌ No | Consumer-electronics cover — no relief. |
| **Condo / home / fire insurance** | Housing | ❌ No | The *premium* isn't deductible. (Separately, **mortgage loan interest** is deductible up to ฿100,000 — that's a loan line, not insurance, and belongs to Tax Optimizer #2.) |
| **Standalone Personal Accident (PA)** | Sport / activities / road | ⚠️ Mostly No | Pure-accident premiums generally don't qualify. Only the **health portion** of a policy/rider qualifies under the ฿25,000 health bucket — requires the insurer's premium breakdown. |
| **Critical-illness / cancer riders** | — | ⚠️ Depends | Qualifies under the health bucket **only** if classified by the insurer as health insurance — needs the official allocation. |

**Design consequence:** the persona's most-bought policies (travel, motor, gadget, PA) return ฿0 at
tax time. So the Vault must **not** imply tax savings by default. `tax_deductible` defaults to **off**,
and the UI separates **deductible** from **protection-only** policies clearly. For PA / riders, the
deductible amount is the **health-classified portion only**, entered explicitly — not the whole premium.

### 1.4 Handoff to Tax Optimizer (#2)

Only deductible policies feed the Tax Optimizer, and only up to their caps:

- Life + self-health → the shared **฿100,000** ceiling (with the life/health split rule).
- Parents' health → its own **฿15,000** cap.
- Pension/annuity → the **฿500,000 combined retirement** ceiling.

The Vault is the **source of truth** for insurance deductions; the Optimizer reads them, applies the
caps, and shows remaining headroom. Caps live in `tax_rules`, not in this feature.

---

## Part 2 — Functional Requirements: Insurance & Protection Vault

### 2.1 Goal & scope

A single place to record every protection policy, surface **renewals** before they lapse, flag the
**few** deductible premiums correctly, and nudge on **coverage gaps** — reusing the app's existing
`subscriptions`, alerts, and AI-tool primitives. Self-hosted, THB-native, single-user.

**In scope:** policy CRUD, claims log, premium → subscription linking, renewal reminders, tax flag +
deductible-amount capture, coverage-gap nudges, document attachments, AI tools.
**Out of scope:** computing the actual tax saving (Tax Optimizer #2), buying/quoting policies,
multi-user/sharing.

### 2.2 Data model

Per `FEATURES.md`, with additions to support the tax nuance from Part 1.

```sql
CREATE TABLE insurance_policies (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL,                 -- health | life | accident | travel | auto | gadget | home | pension
  insurer TEXT NOT NULL,
  policy_number TEXT,
  premium REAL NOT NULL,
  billing_cycle TEXT DEFAULT 'yearly',
  renewal_date TEXT,                  -- YYYY-MM-DD
  coverage_amount REAL,              -- sum insured
  beneficiary TEXT,
  deductible REAL,                  -- policy excess (NOT the tax field)
  tax_deductible INTEGER DEFAULT 0, -- 0 = protection-only (DEFAULT); 1 = PIT-deductible
  tax_deduction_bucket TEXT,        -- life | health_self | health_parent | pension | null
  tax_deductible_amount REAL,       -- portion that qualifies (e.g. health part of a PA rider)
  subscription_id TEXT,             -- auto-created recurring bill
  document_path TEXT,               -- local file (Cross-cutting: file storage)
  notes TEXT,
  active INTEGER DEFAULT 1
);

CREATE TABLE insurance_claims (
  id TEXT PRIMARY KEY,
  policy_id TEXT NOT NULL,
  date TEXT NOT NULL,
  amount_claimed REAL,
  amount_paid REAL,
  status TEXT DEFAULT 'submitted',  -- submitted | approved | paid | rejected
  notes TEXT
);
```

### 2.3 Functional requirements

**Policies (CRUD)**
- **FR-1** Create / read / update / delete a policy with all fields in 2.2.
- **FR-2** `type` is one of: health, life, accident, travel, auto, gadget, home, pension.
- **FR-3** Soft-delete via `active = 0`; inactive policies hidden by default, shown via a toggle.
- **FR-4** Validation: `premium > 0`; `renewal_date` a valid future-or-past date; `coverage_amount ≥ 0`.

**Premium ↔ subscription linking**
- **FR-5** On create, auto-create a linked **subscription** (existing engine) using `premium` +
  `billing_cycle`, so premiums appear in the dashboard/budget like any recurring bill. Store
  `subscription_id`.
- **FR-6** Editing premium/cycle updates the linked subscription; deleting/deactivating the policy
  deactivates its subscription. No orphan subscriptions.

**Tax flagging (drives Part 1 correctness)**
- **FR-7** `tax_deductible` defaults to **0 (off)**. UI must not imply tax savings unless explicitly enabled.
- **FR-8** Only `life`, `health`, `pension` types may set `tax_deductible = 1`. travel / auto /
  gadget / home are **blocked** from the tax flag, with an inline reason ("not PIT-deductible in Thailand").
- **FR-9** For `accident` and riders, allow `tax_deductible = 1` **only** with an explicit
  `tax_deductible_amount` (the health-classified portion) — not the full premium.
- **FR-10** When `tax_deductible = 1`, require `tax_deduction_bucket`. Default `tax_deductible_amount`
  to the premium for pure life/health, editable.
- **FR-11** Expose deductible policies (bucket + amount) for the Tax Optimizer (#2) to consume.
  Cap enforcement (฿100k / ฿15k / ฿500k) lives in #2, not here.

**Claims**
- **FR-12** Log claims against a policy (date, claimed, paid, status, notes); list per policy; update status.
- **FR-13** Show per-policy claim totals (claimed vs paid).

**Renewals & alerts**
- **FR-14** Compute next renewal per policy; list upcoming renewals sorted by date (`next_renewals`).
- **FR-15** Fire renewal reminders at **30 / 7 / 1 days** before `renewal_date` via the alerts
  feature (#6). Degrade gracefully if alerts not configured (in-app banner only).

**Coverage-gap nudges**
- **FR-16** Rule-based nudges, e.g.: *"You travel often but hold no travel/PA policy"*; *"Health
  cover ฿X is below your annual medical-spend trend."* Nudges are advisory, dismissible, never block.

**Documents**
- **FR-17** Attach a PDF/photo per policy via Cross-cutting file storage (`data/files/`); store
  `document_path`; view/download/replace. Self-hosted only.

**AI tools** (existing `CHAT_TOOLS` pattern)
- **FR-18** `add_insurance_policy`, `list_insurance`, `log_insurance_claim`, `next_renewals`.
- **FR-19** `add_insurance_policy` applies the same tax-flag guardrails (FR-7–FR-10): never marks
  travel/auto/gadget/home deductible; asks for the health portion on PA.

**API**
- **FR-20** `GET/POST /api/insurance` · `PUT/DELETE /api/insurance/{id}` ·
  `GET/POST /api/insurance/{id}/claims` · `GET /api/insurance/renewals`.

### 2.4 Non-functional requirements
- **NFR-1 Privacy:** fully self-hosted; documents stay local; no external calls in this feature.
- **NFR-2 Year-versioned config:** any cap/threshold reads from `tax_rules (year, key)`; none in code.
- **NFR-3 Reuse:** build on `subscriptions`, alerts (#6), file storage, AI-tool pattern — additive, not a rewrite.
- **NFR-4 Graceful degradation:** works with alerts/file-storage absent (banners instead of pushes).
- **NFR-5 THB-native**, follows the app's existing UI conventions and Sidebar pattern.

### 2.5 Acceptance criteria (samples)
- Creating a yearly health policy auto-creates a matching subscription visible on the dashboard. *(FR-5)*
- Setting a **travel** policy's tax flag is impossible; UI shows the "not PIT-deductible" reason. *(FR-8)*
- A **PA** policy can be deductible only after entering a health-portion amount; that amount (not the
  full premium) is what the Tax Optimizer reads. *(FR-9, FR-11)*
- A policy renewing in 7 days appears in `next_renewals` and triggers a reminder if alerts are on. *(FR-14, FR-15)*

---

## Part 3 — Design handoff prompt (Claude — wireframe + high-fidelity prototype)

> Paste the block below into Claude (or Claude design) to generate the artifacts. It is
> self-contained: persona, context, screens, components, states, and the critical tax-UX rules.

```
ROLE
You are a senior product designer. Design the "Insurance & Protection Vault" page for a
self-hosted, privacy-first personal finance web app (THB-native, single-user). Deliver
(1) low-fidelity wireframes, then (2) a high-fidelity interactive prototype.

PRODUCT CONTEXT
- App: envelope-budgeting expense tracker with a local AI chat assistant. Stack: Next.js 15 +
  React 19 + TypeScript + Tailwind CSS 3 + Chart.js. Match this stack in the hi-fi prototype.
- Existing nav: left Sidebar with Dashboard, Expenses, Wallets, Subscriptions, Categories, Chat.
  Add a new "🛡️ Insurance" item. Reuse existing Modal and WalletTag-style components and the app's
  visual language (clean, rounded cards, emoji-led section headers, THB ฿ formatting).
- Currency: THB only. Light + dark mode.

PERSONA
Thai salaried software engineer, ~15–25% marginal tax bracket. Travels, eats out, plays sport,
rides a motorbike, wants to maximize financial gain. Holds a mix of policies: health, life, travel,
motorbike, gadget, maybe PA and condo.

CRITICAL UX TRUTH (must shape the design)
In Thailand, MOST of this user's policies are NOT tax-deductible. Only LIFE and HEALTH (self +
parents) and PENSION premiums reduce income tax. Travel, auto/motorbike, gadget, home, and pure
personal-accident premiums give ZERO tax relief. The UI must:
  - NEVER imply tax savings by default (tax flag defaults OFF).
  - Visually separate "Tax-deductible" policies from "Protection-only" policies.
  - Block the tax flag on travel/auto/gadget/home with an inline reason.
  - For PA/riders, capture only the health-classified PORTION as deductible, not the full premium.
  - Show deduction caps as progress (Life+Health share ฿100,000; Parents' health ฿15,000;
    Pension inside the ฿500,000 retirement ceiling) — all shown as configurable, year-versioned.

SCREENS TO DESIGN
1. Vault overview
   - Card grid of policies grouped/badged by type (health, life, accident, travel, auto, gadget,
     home, pension). Each card: insurer, type icon, premium + cycle, sum insured, renewal date,
     and a clear "Tax-deductible ✓" vs "Protection only" badge.
   - A renewal timeline / upcoming-renewals strip (30/7/1-day urgency states).
   - A "coverage-vs-spend" chart and coverage-gap nudge banners
     (e.g. "You travel often but have no travel policy").
   - A tax-deduction summary widget: progress bars toward the deductible caps, with a "feeds Tax
     Optimizer" link. Make clear which spend does NOT count.
2. Add / Edit policy modal
   - Fields: type, insurer, policy number, premium, billing cycle, renewal date, sum insured,
     beneficiary, policy deductible (excess), notes, document upload.
   - Tax section: a toggle that is OFF by default; when type is travel/auto/gadget/home the toggle is
     disabled with a reason; when type is life/health/pension it enables a bucket selector and a
     deductible-amount field; for accident it forces an explicit health-portion amount.
3. Policy detail / claims
   - Policy summary + attached document preview + a claims table (date, claimed, paid, status:
     submitted/approved/paid/rejected) with "add claim".
4. Empty state + AI hint
   - First-run empty vault with a CTA and a hint that the chat assistant can add policies
     ("add my AISample health policy, ฿25,000/yr").

STATES & DETAILS
- Show loading, empty, and error states. Show renewal urgency colors. Mobile-responsive (PWA-friendly).
- Accessibility: labels, focus order, contrast in both themes.
- Use realistic Thai sample data (insurers like AIA, Muang Thai, Bangkok Insurance, Viriyah; THB
  amounts). Mark every tax cap/number as "configurable / illustrative".

DELIVERABLES
A) Low-fi wireframes (layout + hierarchy + flows) for all 4 screens.
B) High-fidelity, interactive prototype (Tailwind + React component code) for the Vault overview and
   the Add/Edit policy modal, including the tax-flag guardrail behavior described above.
C) A short rationale of key UX decisions, especially how the design prevents the user from assuming
   non-deductible policies save tax.
```

---

*Living document. Verify all Thai tax figures against the current Revenue Department announcements
before implementation. Feeds: Tax Optimizer (#2). Depends on: file storage + alerts (#6).*
