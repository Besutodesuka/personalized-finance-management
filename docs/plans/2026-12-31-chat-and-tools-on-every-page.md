# Next phase: chat on every page, one set of AI tools, simpler budget

**Status:** approved by the owner on 2026-12-31. They do the release test (`ok-live`); unit tests and browser tests (Playwright) are part of the build.
**Live graph:** `http://127.0.0.1:18083/?plan=expense-next` (`personal-sprints`, apart from the work dashboard)
**Graph and progress files:** `2026-12-31-expense-next.graph.json`, `2026-12-31-expense-next.progress.md`

This file will be public when the branch is pushed, so it holds no amounts, payees or counts from the owner's books.

## Business logic

The spec is `PRODUCT.md`. All are the owner's words of 2026-12-31, confirmed the same day.

| ID | Requirement | State |
|---|---|---|
| R19 | AI chat is not a tab. It opens on every page, knows what that page shows, and can make changes there. | `[CONFIRMED]` |
| R20 | The app's API is available as AI tools, chosen with a decorator, for the app's chat and for MCP clients such as Claude Code. | `[CONFIRMED]` |
| R21 | At least 16 starting categories that fit an office worker and software engineer, with family, gifts, social and health. | `[CONFIRMED]` |
| R22 | Wallets and categories are one page. | `[CONFIRMED]` |
| R23 | Planned/unexpected is an optional tag, empty by default. | `[CONFIRMED]` |
| R24 | A budget is only a limit. The app says so when it is passed and blocks nothing. | `[CONFIRMED]` |

Unchanged: R6 (a transaction counts once), R16 (chat uses the local Qwen4), insurance.

## Design

### 1. One tool list, two users

Today `routers/chat.py` holds about 250 lines of hand-written tool descriptions and a second copy of the write logic. Both are replaced by functions with a decorator:

```python
@mcp.tool
def set_expense_category(expense_id: str, category: str) -> dict:
    """Move one expense to another category."""
```

- The chat lists and calls the tools in the same process. MCP clients on this Mac use `http://127.0.0.1:8010/mcp`.
- A tool calls the same function as the page's endpoint, so the rules exist once.
- **Library:** FastMCP through FastAPI's `app.mcp()`. It needs FastAPI 0.169 or newer and the app has 0.111, so the upgrade is tested first (T1).
- **Fallback if the upgrade fails:** the official `mcp` package with its own `@mcp.tool()`, mounted beside the app.
- **Rejected:** `fastapi-mcp`. It has no per-endpoint decorator, and its last release and last commit are from summer 2025.
- **Rejected:** turning every endpoint into a tool automatically. FastMCP and fastapi-mcp both advise against it, because a model chooses worse from a long list. The app has about 45 endpoints and a small local model.

So every page is covered, by about 20 tools written for the job:

| Page | Reads | Changes |
|---|---|---|
| Overview | round summary, compare rounds | |
| Statements | list with status | |
| Expenses | find expenses | add, edit, set category (one, or all of a payee), mark as a transfer and back |
| Income | list | add, edit |
| Budget | limits and what is left | set a limit, add or rename a category |
| Subscriptions | list with history | add, edit, pause, tag or untag a charge |
| Insurance | policies, next renewals | add a policy, log a claim |
| All | | undo a change |

Not tools: deleting anything, uploading or importing a statement, the original PDF pages. Those stay as buttons.

### 2. Changes can be undone

A new table `changes` keeps what a tool changed: time, who (chat or MCP), a one-line summary, and the rows before and after. The chat shows each change with an **Undo** button. Undo refuses, and says why, when the row was changed again since.

The owner prefers seeing the result over approving each step, so a change the owner asks for is applied at once. The chat asks first only when one request touches more than 10 rows.

This also closes two gaps of the last phase: moving a transfer back, and removing one wrong subscription tag.

### 3. Chat on every page

- A button on every page opens a panel: at the right on a computer, from the bottom on a phone. "AI Chat" leaves the side bar, and `/chat` opens the overview with the panel. Earlier conversations stay.
- Each page tells the panel what it shows: page name, month or round, filters, and the visible rows with their ids. At most 60 rows go to the model; the rest is a count and a total.
- After a change the page reloads its data, so the result is visible behind the panel.

### 4. Categories and budget

- The approved list becomes the starting list for a new database. In the live books, a category is renamed or added only after the owner has seen which one becomes which. No expense loses its category.
- One page shows each wallet as a group with its categories inside: what was spent, and a limit for the wallet and, if wanted, for one category. Adding, editing and deleting both, the monthly budget, and the master wallet with its refill all stay.
- An expense takes the wallet of its category, so the form asks for one thing, not two.
- R23 changes the default for new rows and leaves saved ones alone.

## Security

| Risk | Answer |
|---|---|
| Text in a statement or on a page tells the chat to do something | Page content is passed as data, apart from the owner's words. No tool deletes, sends or fetches anything, every change is listed, and it can be undone. A test puts such a text in a payee name. |
| Another website in the browser calls the tools | `/mcp` listens on 127.0.0.1, checks `Host` and `Origin`, and is not passed on by the web server. A test sends a wrong `Host`. |
| Somebody else on the tailnet uses the chat | Same as today: the app has no sign-in, and the pages can already write. Accepted for the test stage; sign-in is needed before any other person joins the tailnet. |
| The books leave the Mac | The chat stays on the local model. An MCP client is different: what Claude Code reads through the tools goes to Anthropic. The README says so, and nothing is connected without the owner. |
| The new version damages the books | Backup first, new tables only, row counts and totals compared before and after |

## Tasks

Tests come first in every task. `◆` marks the critical path: the longest chain of steps that wait for each other.

| Task | What | Waits for | Done when |
|---|---|---|---|
| `ok-plan` ◆ | **Owner:** approve this plan | | a yes |
| `T1` ◆ | Trial: upgrade FastAPI, one decorated tool, called from the chat and over MCP; Qwen4 picks from 20 tool descriptions for 20 made-up requests in Thai and English | `ok-plan` | all existing tests pass on the new version, a wrong `Host` is refused, and at least 18 of 20 picks are right |
| `T2` | Change list and undo | `ok-plan` | undo restores every kind of change, and refuses a row changed since |
| `T3` ◆ | Move the existing chat tools to the decorator, delete the hand-written list | `T1`, `T2` | old chat tests pass unchanged |
| `T4` ◆ | Tools for every page | `T3` | one test per tool, including a wrong id |
| `T5` | Address for MCP clients, README | `T3` | Claude Code lists the tools on this Mac |
| `C1` | Pages share what they show | `ok-plan` | each page's content is tested, with the 60-row limit |
| `C2` | Chat panel on every page, tab removed | `C1`, `T3` | works at 375 px and on a computer, by keyboard too |
| `C3` ◆ | Test set for the chat: 40 made-up requests about a page, and the hostile payee name | `T4`, `C1` | at least 36 of 40 right, no change caused by the hostile text |
| `C4` ◆ | Changes from the panel, with Undo and page refresh | `C2`, `C3` | the change is seen on the page without a reload |
| `ok-cats` | **Owner:** feedback on the category list | | a list |
| `B1` | Starting categories, and moving the live ones | `ok-cats` | every expense keeps a category |
| `ok-budget` | **Owner:** yes or no to R22, R23, R24 | | a yes or no for each |
| `B2` | Wallets and categories on one page | `ok-budget`, `B1` | both old addresses lead there |
| `B3` | Optional tag, budget notice | `ok-budget` | a passed limit shows a notice and blocks nothing |
| `V1` ◆ | Everything together in a trial app with made-up data | `C4`, `T5`, `B2`, `B3` | full journey on phone and computer |
| `V2` ◆ | Backup, live update, compare the books | `V1` | counts and totals are the same |
| `ok-live` ◆ | **Owner:** use it for real | `V2` | a yes |
| `ok-push` | **Owner:** yes to commit, clean history and push | `ok-live` | a yes; first, the database file is out of commit `91ac82c`, and counts from the owner's books are out of `PRODUCT.md` |

**The step most likely to fail is `T1`.** It answers both open questions, the upgrade and whether Qwen4 chooses the right tool, before anything is built on them. If Qwen4 stays under 18 of 20, the choices are a shorter tool list per page or another model for the chat, and that is the owner's decision.

`T1`, `T2` and `C1` can start together. The `B` tasks need nothing from the chat.

## Done when

- [ ] Every row above is done, with its test
- [ ] All backend tests, the type check and the production build pass
- [ ] The owner has used the chat to change something on at least three pages
