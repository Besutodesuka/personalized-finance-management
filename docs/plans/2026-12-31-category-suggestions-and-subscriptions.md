# Category suggestions and subscription detection

**Status:** approved by the owner on 2026-12-31, to be built from this plan without the patch.

This file will be public when the branch is pushed, so it holds no amounts, payees or counts from the owner's books.

## Business logic

This is a personal repository without a business-logic repo. The spec is `PRODUCT.md` in this repository; the two requirements below are new and are added there. They build on R6 (a transaction counts once), R9 (statement import) and R16 (the local model is Qwen4). No open mismatch.

| ID | Requirement |
|---|---|
| R17 | Scan saved expenses that have no category, suggest one, and change nothing before the owner has reviewed it. Uses the local Qwen4 through `ai_provider.py`. Reuses the "remembered" choices. |
| R18 | Find monthly and yearly charges, tag those expenses, and show total paid, price changes and missed charges for each subscription. |

Limits: back up the database before the schema change, no test data in the live app, no commit or push without a yes, never commit statements or databases.

Both go into `PRODUCT.md` as `[CONFIRMED]`.

The patch named in the request never arrived and is not used, so its tests cannot be brought over. The tests below replace them.

## Design

### 1. Category suggestions

The order is the one the statement import already uses: **remembered, then keyword rules, then the AI**.

| Step | Code | New or reused |
|---|---|---|
| Pick expenses whose category is Uncategorized or deleted, except interest and fees | `routers/expenses.py` | new query |
| Group them by payee, so each payee is asked once | `_payee_key()` | reused; an expense's sign gives its direction |
| Remembered choices | `_apply_remembered()` | reused |
| Keyword rules | `statement_parser.apply_rules()` | reused |
| Ask Qwen4 about the rest | `statement_ai.classify_bank(..., provider="local")` | reused; only its "expense" answers count |
| Save a choice for next time | the `INSERT OR REPLACE INTO payee_rules` in the import | moved into one small function, called by both |

- `POST /api/expenses/suggestions` returns the suggestions and writes nothing.
- `POST /api/expenses/suggestions/apply` takes the ticked rows. It changes only expenses that are still uncategorized, sets the category and that category's wallet, and is all or nothing.
- As in the import, a choice is remembered only when the owner picked or changed it.
- A payee that the AI is unsure about, such as a transfer to a person, is listed without a suggestion.
- The provider is fixed to `local`. If Qwen4 is not running, the page says so. It never falls back to Claude.
- Screen: a "Suggest categories" button on the Expenses page opens a review list with payee, number of expenses, total, suggested category, and where the suggestion came from.

### 2. Subscription detection

Plain code, no AI: dates and amounts decide.

**Schema** (added by the existing `add_columns()`; old rows stay valid):

| Column | Meaning |
|---|---|
| `expenses.subscription_id` | the tag; empty means not a subscription |
| `subscriptions.payee_key` | lets the next imported statement tag itself |

**Rules**

- Same payee, at least two charges. Every gap is one to three months (within 5 days) for monthly, or a year (within 15 days) for yearly.
- Installments, interest, fees and refunds are left out.
- One payee with two prices on different days (an app store, for example) becomes two candidates.
- A payee whose highest price is more than 1.5 times its lowest is not proposed: a power bill is monthly, but it is not a subscription.
- **Total paid:** the sum of the tagged expenses.
- **Price change:** the date, old price and new price, each time the price differs from the charge before it.
- **Missed charge:** an expected date with no charge, only where an imported statement covers that date. Elsewhere it says "no statement for this month", so missing data is never shown as a missed payment.

**Flow:** "Find subscriptions" on the Subscriptions page lists candidates. The owner ticks them. Each one becomes a new subscription or is linked to an existing one (insurance creates its own already), and its expenses are tagged. Later imports tag matching rows in the same transaction.

**Also changes**

- Deleting a subscription removes the tag from its expenses and keeps the expenses.
- The Budget page adds a yearly price in full to a figure labelled "/mo". It will count one twelfth, because detected yearly charges would make this error larger.

## Threat model

| Risk | Answer |
|---|---|
| Statement text tells the AI to do something | The prompt marks it as data, the model has no tools, and only category names from the owner's list are accepted. The owner reviews every change. |
| Spending data leaves the Mac | Provider fixed to `local` on 127.0.0.1; long numbers are masked first, as in the import |
| A wrong bulk change | Nothing is written before review; the update is one transaction; a backup exists |
| Books or statements reach the public repository | Ignore rules below; tests use made-up names; `git diff --cached --stat` is shown before any commit |
| Someone else on the tailnet presses the buttons | Accepted already for the test stage (`PRODUCT.md`, access control) |

**Repository leaks found while planning**

- `.gitignore` covers `data/*.db` only. It misses `backend/data/*.db`, `-wal` files, backups and PDFs. Add `*.db`, `*.db-*`, `*.db.*`, `*.sqlite*`, `*.pdf` and `example_input/`.
- `backend/data/expense.db` is tracked by the local commit `91ac82c`, which is not on GitHub. It holds default wallets and categories and no expenses. Ignore rules do not affect a tracked file, and pushing that commit would publish it. Before the first push it has to come out of that commit, not only out of a later one.

## Tests, written first and seen failing

| # | Given | Expect |
|---|---|---|
| 1 | Uncategorized expenses, suggestions requested | Suggestions returned, database unchanged |
| 2 | A remembered payee, a keyword payee, an unknown payee | Only the unknown one reaches the AI, with provider `local` |
| 3 | Twenty expenses from one payee | The AI is asked about one row |
| 4 | The AI answers with an unknown category, or "transfer" | No suggestion |
| 5 | The local model is off | A clear message; Claude is not called |
| 6 | Two of three rows ticked | Two change category and wallet; the third does not |
| 7 | A row categorized by hand after the scan | Not overwritten |
| 8 | One bad category among the ticked rows | Nothing changes |
| 9 | The owner changes a suggestion | The next statement import uses that choice |
| 10 | Monthly charges, including the 31st and February | Found as monthly |
| 11 | Two charges a year apart | Found as yearly |
| 12 | Weekly coffee, installments, a refund, a varying power bill | Not found |
| 13 | One payee with two prices | Two candidates |
| 14 | A price that changes once | One price change with date, old and new price |
| 15 | A month without a charge, with and without a statement covering it | "Missed" and "no statement" |
| 16 | The next statement is imported | Its charge is tagged |
| 17 | A subscription is deleted, or a statement is deleted | Expenses kept without a tag; totals follow |
| 18 | A database from before this change | Migrates twice without error, and every old row is unchanged |

**AI check:** about 25 made-up payees through the real Qwen4 on this Mac, compared with a baseline of keyword rules alone. It is free, sends nothing out, and never touches the live database. Pass: no wrong category stated as certain for a transfer to a person, and more payees right than the baseline.

## Order of work

1. Ignore rules.
2. Write the tests above; see them fail.
3. Suggestions: backend, then the Expenses page.
4. Schema, detection and history: backend, then the Subscriptions page.
5. Full test suite, type check, and a production build in a copy of the frontend folder. Building in place would break the running app's styles.
6. Try both features in a separate app with its own data folder, its own ports and made-up data.
7. When the owner agrees: stop the live app, take a second backup, start it, and compare row counts and totals.
8. Update `PRODUCT.md`. No commit until the owner says so.

**Going back:** stop the app, restore the backup, and start the old code. The old code also runs on the new schema, because it names its columns.

## Added while building

- **Transfers between the owner's own accounts.** In the category review, a payee can also be marked as a transfer, with the same purposes as in a statement. The rows move from `expenses` to `transfers` with their date, amount and statement, so spending falls and nothing is lost. A choice the owner makes is remembered for the next statement.
- **A savings statement uploaded as a credit card.** The account that pays the card names the card on every line, so it looked like a card statement. Only an account has a running balance: when the rows add up along one, the file is now read as a bank account, whatever was chosen at upload.

## Left out

Undo inside the app, automatic scanning in the background, reminders before a renewal, and yearly detection from a single charge.
