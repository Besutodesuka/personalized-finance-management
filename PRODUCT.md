# Expense: personal finance app

**Last updated:** 2027-01-01 · **Stage:** Build (first slice)

How this file works: the owner talks freely. Anything that sounds like a requirement is
repeated back first, and becomes `[CONFIRMED]` only after the owner says yes. Existing code
and `FEATURES.md` are not requirements; they are candidates until confirmed here.

Markers: `[CONFIRMED]` owner agreed · `[DRAFT]` written, not agreed · `[ASSUMED]` inferred · `[EMPTY]` not started

---

## 1. Problem [DRAFT]

**Problem statement:** The app is unmaintained and does not match how the owner actually lives
(owner, 2026-12-26). Money leaves through two banks and one credit card, and no single place shows
all of it. Seeing real spending, the current card debt, and what the last card payment was for takes
manual digging every month.

**If we do nothing:** Not known yet.

---

## 2. Discovery [DRAFT]

**Evidence gathered:**

| Date | Source | What we learned |
|---|---|---|
| 2026-12-26 | Owner | The repo is unmaintained and does not fit their lifestyle. |
| 2026-12-26 | Owner | Uses a slip-reading app (heard as "Myojo", probably เหมียวจด / MeowJot `[ASSUMED]`). It picks up bills and slips saved on the iPhone when a transaction completes. Not every transaction saves one, so it misses some. |
| 2026-12-26 | Owner | Card debt and payment updates arrive only by SMS or a live status. The owner knows of no API or MCP. |
| 2026-12-26 | Main checkout | The importer treats each statement row as an expense (money out) or income (money in). It has no "transfer between my own accounts" kind, so a Krungthai to Bangkok Bank transfer would count as spending in one import and income in the other. |
| 2026-12-26 | Bangkok Bank website | Credit card e-statements can be requested in the mobile banking app, free, sent by email as an encrypted PDF. |
| 2026-12-26 | Main checkout | The latest work (2026-08-31, uncommitted) is statement import, income and cash flow. |

**Personal details:** how the owner's money moves, and facts from their own books, are kept outside this public
repository, in `PRODUCT.private.md` next to the books.

**Pains (not ranked by the owner yet):**

- Spending is scattered, and the slip app is incomplete.
- Moving money between own accounts hides what was actually spent.
- The card's current debt is not visible in one place.
- It is unclear which product a card payment or installment was for.
- The current charts plot money in against money out and say nothing useful: not which card round the money belongs to, what was carried over, whether installments are finished, or whether interest was charged. (Owner, 2026-12-27.)

**UX research (2026-12-27, a short web search, not a study):**

| Finding | What we do with it | Source |
|---|---|---|
| Copilot Money's main chart is this month's running total against last month, with last month spread evenly | Draw this round's running total against the previous round's real curve, by day of the round | help.copilot.money, article 6282850 |
| The minimum payment can act as an anchor that pulls repayments down | Show the full amount due first, and the minimum only as small text | Keys and Wang, NBER w22742 (read as a search excerpt) |
| Lead with the finding, then show the chart as its proof | Every panel's title states the finding in words and baht | Design community post, weak evidence |

---

## 3. Requirements

Outcome and constraints only, no design.

| ID | Requirement | Status | Source |
|---|---|---|---|
| R1 | See actual spending and behaviour for a month in one place, across both banks and the credit card, without digging. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R2 | Moving money between own accounts, and paying the card bill, does not count as spending. The purchase itself counts, once. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R3 | See the up-to-date credit card debt for the current billing round. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R4 | See what the last round's card payment was for, including which product each installment (ค่าผ่อน) belongs to. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R5 | See spending by type: food, entertainment, gifts, investment, health, self-care. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R6 | Work without any bank API, from what the owner already receives: slips, SMS and statements. A transaction seen in two sources counts once. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R7 | See how the salary was split: parents, emergency fund, investment, card, and the rest. | `[DRAFT]` | From the owner's description, 2026-12-27 |
| R8 | On the overview, a month is the calendar month for the bank account and for expenses typed by hand, together with the credit card round that closes in that month (the 19th of the month before to the 18th). | `[CONFIRMED]` replaces the rule of 2026-12-27, where the whole month was a card round | Owner, 2027-01-01 |
| R9 | Upload the statement PDFs exported from the bank apps (Krungthai account, Bangkok Bank credit card) and have the app read them and update the expenses. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R10 | The AI that processes a PDF is a selectable provider. Claude, called through the Claude Code CLI, is the default. A local model stays available as an option. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R11 | For each card round, see: carried over from last round, new purchases, installments, interest and fees, whether it was paid in full, and which installments are finished. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R12 | Compare this round with the previous one, so a change in behaviour is visible. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R13 | Runs on localhost first, and the owner can open it over Tailscale to test. Hosting (heard as "file base", probably Firebase `[ASSUMED]`) comes later. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R14 | While a statement is read, show real progress: how many transactions have been read, out of about how many, and the latest one. Never an estimate from the clock. | `[CONFIRMED]` | Owner, 2026-12-27 |
| R15 | While checking a statement, see the original pages beside the rows that were read, in the order of the file. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R16 | The local model is Qwen4, with reasoning on, for both statements and chat. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R17 | Scan saved expenses that have no category, suggest one for each payee with the local model, and change nothing until the owner has reviewed it. A choice the owner makes is remembered for that payee, in the same place as for statements. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R18 | Find monthly and yearly charges, tag those expenses, and show for each subscription the total paid, price changes and missed charges. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R19 | AI chat is not a tab. It opens on every page, reads what that page shows, and can make changes there. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R20 | The app's API is available as AI tools, chosen with a decorator, for the chat and for MCP clients. | `[CONFIRMED]` | Owner, 2026-12-31 |
| R21 | At least 16 starting categories that fit an office worker and software engineer, with family, gifts, social and health. | `[CONFIRMED]` the 26 names in the plan; the owner can add and delete them | Owner by voice, 2026-12-31 |
| R22 | Wallets and categories are one page. Everything both pages can do today stays: add, edit, delete, budgets. Only the refill, add and subtract of the master wallet went away later (R31). | `[CONFIRMED]` | Owner by voice, 2026-12-31 |
| R33 | The budget page and the page of wallets and categories are one page, called Wallet. Everything both can do stays. | `[CONFIRMED]` the merge and the name; `[DRAFT]` the order on the page | Owner, 2027-01-01 |
| R34 | The master wallet starts from what the account held before its first bank statement, so that it matches the bank. | `[CONFIRMED]` that the total without it is wrong; `[DRAFT]` the rule | Owner, 2027-01-01: "Total master wallet calculation is wrong" |
| R23 | Planned or unexpected is an optional tag, empty by default. | `[CONFIRMED]` | Owner by voice, 2026-12-31 |
| R24 | A budget is only a limit, for a wallet or, if the owner wants, for one category: the app says when it is passed and blocks nothing. | `[CONFIRMED]` | Owner by voice, 2026-12-31 |
| R25 | Upload payment slips from the mobile banking app as pictures, one or several at once, chosen from the photos on the iPhone. Each slip is an expense of its own; no statement is needed. | `[CONFIRMED]` choosing photos on the iPhone; `[DRAFT]` the details below | Owner, 2026-12-31 and 2027-01-01 |
| R26 | A slip and the statement row of the same payment count once, whichever comes first. The slip adds what the statement lacks: the name of the receiver, the time and the note. | `[DRAFT]` follows from R6; the way of linking below is not confirmed | Owner, 2026-12-31 |
| R27 | The owner chooses the month a salary counts for. A salary that arrives at the end of a month counts for the next one, unless the owner says otherwise. | `[CONFIRMED]` | Owner, 2027-01-01 |
| R28 | The overview says which days it counts: the days of the calendar month, and the days of the card round. | `[DRAFT]` follows from R8 | Owner, 2027-01-01 |
| R29 | A plot of the cash flow: money in against money out for each month. | `[CONFIRMED]` the plot; `[DRAFT]` what counts as in and out, below | Owner, 2027-01-01 |
| R30 | An expense that comes from a credit card bill is labelled as such, in the overview and wherever single expenses are listed. | `[CONFIRMED]` | Owner, 2027-01-01 |
| R31 | The master wallet has no refill, no add and no subtract. Its balance follows only from the items in the app: adding, changing or deleting an item changes it. | `[CONFIRMED]` the rule; `[DRAFT]` which items count, below | Owner, 2027-01-01 |
| R32 | The owner chooses from a wallet which categories belong to it. | `[CONFIRMED]` the need; `[DRAFT]` the details below | Owner, 2027-01-01 |
| R35 | Credit card purchases reach the books from the bank's SMS, before the bill is out. The Mac reads them from Messages, old ones too, without work for the owner. | `[CONFIRMED]` reading them on the Mac, not with screenshots or a shortcut on the iPhone; `[CONFIRMED]` turned on with one button in the app; `[DRAFT]` the details below | Owner, 2027-01-01 |
| R36 | The credit card has a page of its own that follows the payment rule: the round closes on the 18th, and the owner pays it in full on the 19th. It says what to pay on the next pay day, and whether earlier rounds were paid. | `[CONFIRMED]` the page and the rule; `[DRAFT]` the details below | Owner, 2026-12-27 and 2027-01-01 |
| R37 | Subscriptions are found in the credit card purchases from the bank's SMS, also in those from before the first statement. | `[CONFIRMED]` the need; `[DRAFT]` the details below | Owner, 2027-01-01 |
| R38 | A question in the chat is worked out on the Mac to its end, also when the phone locks, changes networks or leaves the page. The page connects again by itself and shows the answer. | `[CONFIRMED]` | Owner, 2027-01-02 |
| R39 | A subscription has a category, not a wallet. | `[CONFIRMED]` the category; `[DRAFT]` what follows from it, below | Owner, 2027-01-02: "it should select category not wallet" |
| R40 | A card purchase that is a subscription stays on the Credit card page and is tagged there. The Subscriptions page tags the ones that the credit card pays. | `[CONFIRMED]` | Owner, 2027-01-02 |
| R41 | On the Wallet page, the monthly limit is the salary of the owner, not the sum of the limits of the wallets. | `[CONFIRMED]` the salary; `[DRAFT]` the details below | Owner, 2027-01-02: "monthly limit is my salary" |
| R42 | Each wallet has its share of the budget in percent. | `[CONFIRMED]` the need; `[DRAFT]` that it is a percent of the salary, below | Owner, 2027-01-02 |
| R43 | The overview has a pie chart of the spending by category. | `[CONFIRMED]` | Owner, 2027-01-02 |
| R44 | The overview has a pie chart of the spending by mobile banking and by credit card. | `[CONFIRMED]` the chart; `[DRAFT]` what counts as mobile banking, below | Owner, 2027-01-02: "pie chart of mobile banking and creditcard" |
| R45 | The Subscriptions page has a line of what the subscriptions cost in each month, so the owner sees whether it goes up. | `[CONFIRMED]` the line; `[DRAFT]` what it counts, below | Owner, 2027-01-02: "line graph of spending in monthly in subscription to see if it is up" |

R2 also covers expenses that are already saved: money moved to an account in the owner's own name can be marked as a transfer in the same review as R17 (owner, 2026-12-31).

How slips would work (R25 and R26, `[DRAFT]`):

- The owner asked to link by the reference code (รหัสอ้างอิง). The Krungthai statement does not print that code: its long numbers repeat and stand for the receiver, not for one payment (checked on a real statement, 2026-12-31).
- So a slip is linked by date and amount, and by the receiver when more than one row fits. When it is still not clear, the app asks and never picks by itself.
- The reference code is saved with the slip, so the same slip cannot be added twice.
- The owner checks what was read before it is saved, as with a statement.
- Slips are read on this Mac with the text recognition of macOS and the QR code on the slip. No picture is saved, and none leaves the Mac.

Built on 2027-01-01: choosing photos, reading them, checking each one before it is saved, refusing the same slip twice, and a warning when the books already hold that amount on that day. Not built: joining a slip to its statement row, so that the row gets the receiver's name.

What the cash flow counts (R29, `[DRAFT]`): only money that enters or leaves the bank account. In: the salary in the month it counts for (R27), and everything else that came in. Out: spending from the bank account, card payments and moves to own accounts, and savings and investment. Card purchases are left out, because the card payment already pays them.

What the master wallet counts (R31, `[DRAFT]`): the same money as the cash flow (R29), over all months together. So it is money in minus money out of the bank account, on top of the starting amount (R34).

Where the master wallet starts (R34, `[DRAFT]`): at the balance printed on the first row of the oldest imported bank statement, before that row. Without a bank statement it starts at 0. An item added by hand with a date before that statement does not count, because the bank had already taken it out of the starting amount. It knows one bank account: bank statements do not store their account number.

How choosing categories works (R32, `[DRAFT]`): a category is in one wallet at a time. Ticking it in a wallet takes it out of the one it was in. Unticking it leaves it without a wallet, under "No wallet", until another wallet takes it. Its expenses, also those of earlier months, move with it.

How card messages work (R35, `[DRAFT]`):

- A small program on the Mac reads the messages of one sender, BANGKOKBANK, and passes on only those that say a card was used. One-time codes, balances and the messages of other people are never passed on or stored. Only this program gets the right to read Messages, not the app and not Claude.
- Each message becomes an expense with the "Credit card" label, in the card round of its date. Its category is the one remembered for that shop, or the one a rule knows; otherwise it is Uncategorized. A message of 0.00 baht is not a purchase.
- A message counts once, also after the owner deleted its expense.
- Only messages from the first day of the oldest statement on are added, so that no month holds card purchases alone. An older statement brings in older messages.
- The bill is the complete record. When it is imported, its line takes the place of the message: the same amount, at most 3 days apart. The first part of an installment takes the place of the full price. The category goes along. A message without a line on the bill stays, and the app says how many there are.
- The owner turns it on with one button, Connect iMessage, on the Statements page. The app builds the program and opens System Settings on the Mac. The owner turns on Full Disk Access for it there, which macOS lets no program do. The page notices it by itself. Disconnect stops the reading; the expenses stay.
- The app starts the program when the app starts, and every 5 minutes while it runs. Nothing runs while the app is off. Each time, all messages are read again and only new purchases are added.
- The button takes no input, and neither another website nor the AI chat can press it.
- The program needs the SMS on the Mac: Messages in iCloud, or Text Message Forwarding on the iPhone. When there are none, the page says how to turn these on.

How the credit card page works (R36, `[DRAFT]`):

- It opens on the round to pay next. On the 19th that is still the round that closed the day before.
- With a card bill, the amount to pay is the full amount of the bill. Without one it is worked out: the purchases from the SMS, the installments that the last bill says are still running, and what was left unpaid of the bill before. The page says that this is not the bill, which can also hold interest, fees, refunds and new installments.
- A round counts as paid when a card payment left the bank account from its pay day up to the next closing day. The page shows the day, and how many days after the pay day it was. When no bank statement reaches the pay day, the page says that, and not that the payment is missing.
- When the rounds right before look paid less than their messages show, the page says how much may be left and that the bill can hold it with interest. It is not added to the amount to pay, because messages do not show refunds.
- Purchases from before the first statement are shown here, and are marked. They count in no monthly total (R35).
- Spending so far is compared with the same day of the round before.

How subscriptions are found in card purchases (R37, `[DRAFT]`):

- All card purchases in the SMS are used. Those from before the first statement are kept apart from the expenses, for this page and for finding subscriptions. When an older statement brings them into the books, they move there and count once.
- The total paid of a subscription includes them.
- While the app reads the SMS, a charge that should have come and did not is "missed", as with a statement. A subscription whose last expected charge did not come may have ended: the list says so, and it is saved as paused.
- A charge in the category Subscriptions whose next one is not due yet is listed too, one entry for each price, with the words that it is too new to tell. An app store bills several subscriptions under one name, so the owner names each.
- Nothing is marked before the owner confirms it (R18).

How the category of a subscription works (R39 and R40, `[DRAFT]`):

- The wallet follows from the category (R22), so a subscription has none of its own.
- It is the category of its charges. When the owner changes it, the charges move along, those of earlier months too. A charge that the owner put in another category stays there.
- The next charge that is recognized gets this category. For a statement it is the suggestion on the check page; an SMS is saved with it.
- A possible subscription starts with the category of its last charge, or with Subscriptions when that charge has none. The owner can change it before saving.
- A subscription is tagged "Credit card" when its last charge was paid by card. Without a charge the app does not know it.
- The premium of an insurance policy is a subscription in the category Insurance.

How the line of the subscriptions works (R45, `[DRAFT]`):

- It adds up the charges that are marked as a subscription, in the calendar month of their date, with those from before the first statement (R37). A yearly charge counts in full in its month. A paused subscription keeps its past charges.
- It has the last twelve finished months. The running month is not on the line, because its charges are still coming and it would always look like a drop. It is written below the line.
- The heading compares the last finished month with the one before it.
- A month without a charge is 0. When a charge was due there and no statement covers that day, the page names the month as incomplete.

How the monthly limit works (R41 and R42, `[DRAFT]`):

- The limit of a month is the salary that counts for it (R27). Until that salary is in the books, the newest one before it stands in, and the page says which month it is from. Without any salary, the limit is the sum of the limits of the wallets, as before.
- The limit of a wallet is an amount in baht or a percent of the salary. The page always shows both. A percent follows the salary when it changes; an amount stays.
- The page says how much of the salary the limits of the wallets take together. Nothing is blocked when it is more than all of it (R24).

How the pie chart works (R43, `[DRAFT]`): it uses the same spending as the overview (R8). The seven largest categories have a slice each, and the rest is one slice, "Other", that can be opened as a list. Every slice has its amount and percent beside it. A category that got more back than it cost has no slice.

How the second pie chart works (R44, `[DRAFT]`): it splits the same spending by how it was paid. Credit card: everything with the card label (R30). Mobile banking: every row of a bank statement, and every payment slip whose code was read (R25). What is left was typed by hand or added in the chat; it is a third slice, "Added by hand", because the app does not know how it was paid. A part without spending has no slice.

**Acceptance criteria for the first slice:**

| ID | Given | Expect |
|---|---|---|
| R2 | A Krungthai transfer to the owner's Bangkok Bank account | It is stored as a transfer and does not change the month's spending |
| R6 | The same PDF uploaded twice, or two statements that overlap | The second PDF is refused; overlapping rows arrive marked as duplicates and unticked. Two real, identical purchases on one day both count |
| R8 | Bank purchases dated 1, 19 and 31 December | All are in December |
| R8 | Card purchases of 19 November and 18 December, billed on 18 December, and one of 19 December | The first two are in December, the last one in January |
| R6 | The same card month exported again as a different file | It is refused, so the bill is not counted twice |
| R11 | An installment printed with its original purchase date every month | Each month counts; it is not taken for a duplicate |
| R12 | Only one of the two statements was uploaded | The overview says which one is missing |
| R9 | A card statement whose lines do not add up to its printed total | The review screen says so and shows the difference |
| R9 | A wrong PDF password | A clear message at once; nothing is stored |
| R10 | Claude fails or is missing | A clear message; no silent fallback to another provider |
| R14 | A card PDF with 24 dated lines, 14 of them read | "14 of about 24", the 14th transaction, and the time so far |
| R14 | Nothing read yet, or a PDF whose lines cannot be counted | A moving bar with the time so far, and no invented percentage |
| R15 | The rows were added, the statement was deleted, or the app restarted | The original is gone from memory, and the page says how to see it again |
| R9 | The AI copies a Buddhist year as printed (2569) | The app converts it, so the round is December 2026 |
| R11 | A 12,000 baht bill, and 12,000 baht of payments on the next statement | "Paid in full" |
| R11 | A 12,000 baht bill, and 5,000 baht of payments on the next statement | "Partly paid", 7,000 baht carried over |
| R11 | An installment line numbered 10 of 10 | Shown as finished |
| R12 | A month whose data stops on day 12 | It is compared with the first 12 days of the month before, not the whole month |
| R12 | A card purchase of 25 November on the December bill | It stands on day 1 of December in the day-by-day plot, and the page says so |
| R2 | A saved expense that was a move to the owner's own account | In the review it can become a transfer; it leaves spending and stays in the books |
| R9 | A savings account statement uploaded as a credit card | It is read as a bank account, not as a card with purchases |
| R17 | Suggestions are shown and the page is closed | Nothing changed |
| R17 | The model is not sure, for example a transfer to a person | No category is suggested; the owner picks |
| R17 | Two payments to the same receiver, for two purposes | They stay one group until the owner presses "answer one by one". Then each payment gets its own category, starting from the one already picked, and nothing is remembered for that receiver |
| R18 | A month without a charge, and no statement that covers it | "No statement", not "missed" |
| R18 | A price that changes once | The date, the old price and the new price are shown |

**Acceptance criteria for slips, salary, the days of a month, cash flow, the card label and the wallets (R25 to R32):**

| ID | Given | Expect |
|---|---|---|
| R25 | Three slips chosen from the photos of an iPhone | One filled-in form after the other, each with its photo; nothing is saved before the owner presses Save |
| R25 | A slip whose amount or receiver cannot be read | That field is empty and the owner fills it in; the app does not guess |
| R25 | A slip dated 31 ธ.ค. 69 or 31 ธ.ค. 2569 | 31 December 2026 |
| R25 | The same slip chosen again after it was saved | It is refused, with the name of the expense that is already there |
| R25 | A photo while the app runs in Docker | A clear message that reading photos needs the app to run on a Mac |
| R26 | A slip for a payment that is already in the books from a statement | The form names that row, and the owner decides |
| R26 | The statement arrives after its slip was saved | The row is marked as a duplicate and is not ticked |
| R27 | A salary received on 31 December 2026 | It counts for January 2027 |
| R27 | The owner picks December 2026 for that salary | It leaves January and counts in December; its date stays 31 December |
| R28 | December 2026 is open | The page says 1 to 31 Dec for the bank, and 19 Nov to 18 Dec for the card |
| R29 | A salary, a card purchase, and the payment of the card bill | The salary is money in, the payment is money out, and the purchase is in neither |
| R29 | A month without any bank movement | It is not in the plot, so it does not look like a month without spending |
| R30 | One dinner on the card bill, one paid from the bank account at the same place | The overview gives the total of each, and lists the two apart; only the first says "Credit card" |
| R30 | An expense typed by hand or read from a slip | No label: the app does not know how it was paid |
| R31 | An expense of 300 baht is added, then changed to 100, then deleted | The balance goes down by 300, then is down by 100, then is back where it was |
| R31 | A card purchase, and the payment of the card bill | Only the payment lowers the balance |
| R31 | The wallets page | No field and no button that changes the balance by hand |
| R34 | Two bank statements in a row are imported | The balance is the last balance that the bank printed |
| R34 | An older bank statement is uploaded later | The start moves to that statement, and the balance stays the one the bank printed last |
| R34 | An expense dated before the first statement is added by hand | The balance does not change |
| R34 | A card statement is imported | The balance does not change |
| R35 | A message "ท่านใช้บัตร X-1234@SHOP 1,250.00บ. 20/12/26 12:19 น." | An expense of 1,250 baht at SHOP on 20 December 2026, labelled "Credit card", in the round that closes on 18 January |
| R35 | The same messages are read again every few minutes | Nothing is added twice, and an expense the owner deleted does not come back |
| R35 | A message with a code, a balance or 0.00 baht | Nothing is stored |
| R35 | A message about the card in a form that the app does not know | The page says how many there are, because the amount to pay can be too low. Its words are not stored |
| R35 | Connect iMessage is pressed for the first time | System Settings opens on the Mac, and the page says which switch to turn on |
| R35 | The switch is turned on | Without another click, the page shows how many purchases were found |
| R35 | There is no SMS of the bank on the Mac | The page says how to get them there |
| R35 | Disconnect is pressed | Messages is not read any more, and the expenses stay |
| R35 | A card purchase from a message | The master wallet does not change |
| R35 | The card bill arrives with the same purchases | Each counts once, with the category it had |
| R35 | The bill turns a purchase into an installment | The first part replaces the full price |
| R36 | 1 January 2027, and a card purchase of 1,000 baht on 20 December 2026 | To pay on 19 January: 1,000 baht. The page says that the round is open until 18 January |
| R36 | The page is opened on 19 January 2027 | It shows the round that closed on 18 January, and says to pay today |
| R36 | The last bill has an installment 3 of 10 | The next round expects one more part of it |
| R36 | A closed round of 1,000 baht from SMS, and a card payment of 1,000 baht on 19 December | Paid on 19 December, the pay day |
| R36 | The same round, and a payment of 400 baht | It says that less was paid than the messages show |
| R36 | The same, on the next round | It says that 600 baht may be left from the rounds before, and does not add it to the amount to pay |
| R36 | The same round, and no bank statement that reaches 19 December | "No bank statement yet", not "not paid" |
| R36 | The bill of a round is imported | Its full amount takes the place of the worked-out one |
| R36 | A purchase from before the first statement | It is on this page, marked, and in no monthly total |
| R37 | The same shop charged 199 baht in September and October, before the first statement, and in November | One possible subscription with three charges |
| R37 | It is confirmed | The total paid counts all three, and the next SMS of that shop is marked by itself |
| R37 | An app store charged 35 and 700 baht for the first time ten days ago | Two entries, each "too new to tell" |
| R37 | The same charge, and two months later no second one | It is not listed any more |
| R37 | A subscription whose next charge did not come while the SMS were read | The list says that it may have ended, and it is saved as paused |
| R32 | Three categories of other wallets are ticked in Travelling, and saved once | All three are in Travelling with their expenses, and no longer in the other wallets |
| R32 | A category is unticked | It stands under "No wallet"; the category and its expenses are kept |
| R39 | The form of a subscription | It asks for a category, and not for a wallet |
| R39 | A subscription moves from Subscriptions to Software & Dev Tools | Its charges move too, with their wallet. One that the owner had put in Learning stays there |
| R39 | The next SMS of that shop | It is saved in Software & Dev Tools |
| R39 | A database from before this rule | Each subscription gets the category that most of its charges have, or Subscriptions. No expense changes |
| R40 | A card purchase is confirmed as a subscription | It is still in its round on the Credit card page and in the amount to pay, with the tag "Subscription" |
| R40 | That subscription on the Subscriptions page | It has the tag "Credit card" |
| R45 | Flixbox costs 199 baht in October and 219 in November, and today is 10 December | The line has October and November, and the heading says that November was 20 baht more |
| R45 | 219 baht is charged on 5 December, and today is 10 December | Below the line: 219 baht so far in December |
| R41 | A salary of 50,000 baht counts for the month, and the limits of the wallets add up to 20,000 | The monthly limit is 50,000. The page says that the wallets take 40% of it |
| R41 | The salary of January is not in the books yet, the one of December is | The limit is the salary of December, and the page says so |
| R42 | A wallet has 20% and the salary is 50,000 baht | Its limit is 10,000 baht. With a salary of 60,000 it is 12,000 |
| R42 | A wallet has a limit of 5,000 baht | The page shows that this is 10% of a salary of 50,000 |
| R43 | A month with spending in nine categories | Seven slices, and "Other" with two |
| R43 | A refund is larger than the spending in its category | That category has no slice |
| R44 | A card purchase, a row of a bank statement, a payment slip and an expense typed by hand | The card purchase is "Credit card", the next two are "Mobile banking", the last one is "Added by hand". Together they are the spending of the month |
| R44 | A month without anything typed by hand | Two slices |

**Acceptance criteria for chat, tools and budget (R19 to R24, R38):**

| ID | Given | Expect |
|---|---|---|
| R19 | A page is open and the owner writes "move this to Transport" | The chat uses the rows of that page, and the page shows the result without a reload |
| R19 | A page shows more than 60 rows | The model gets the first 60, and the count and total of all |
| R19 | One message would change more than 10 rows | Nothing changes until the owner presses yes. A no is remembered |
| R19 | A shop name on a statement contains an instruction | It is data; nothing is changed because of it |
| R38 | The line breaks while the model is still reading | The Mac goes on. The page says that it is connecting again, and then shows the answer |
| R38 | The page is closed and opened again, before or after the answer is ready | The same conversation is there, with the answer, or with "thinking" until it is |
| R38 | The answer changes an expense while the page is gone | The change is saved once, and can be undone from the conversation |
| R38 | The model fails while the page is gone | The question stands there with "The answer stopped early" |
| R38 | The conversation is deleted while its answer is worked out | The work stops, and nothing of it is kept |
| R20 | A change made by a tool, by the chat or an MCP client | It can be undone once. Undo refuses, and says why, if the row was changed again since |
| R20 | A tool to delete, upload or import | It does not exist; those stay buttons |
| R20 | A website, or another device, calls the MCP address | It is refused |
| R22 | The old addresses of the wallets page and the chat page | They lead to the new places |
| R33 | The menu | One entry, "Wallet", in place of "Budget" and "Categories" |
| R33 | The old addresses of the budget page and the categories page | They lead to the Wallet page |
| R33 | The Wallet page | Today's spending, the totals of the month, the master wallet, every wallet with its categories and limit, both charts, subscriptions and recent expenses. Each wallet is shown once |
| R33 | The daily average of a month that is over | The spending divided by all days of that month, not by today's date |
| R23 | A new expense | No tag. Tags on saved expenses stay as they are |
| R24 | An expense that passes a limit | It is saved, and the page says by how much the limit is passed |

**Explicitly not wanted:** Nothing recorded yet.

---

## 4. Feasibility [DRAFT]

**Riskiest unknown:** whether the sources together cover every transaction, without a bank API.

**Candidate sources (options, not requirements):**

| Source | Good for | Weak point | Checked? |
|---|---|---|---|
| Bank and card statement PDF | Complete record once a month | Late: arrives after the round closes | Bank statement import exists in uncommitted code. The credit card layout, and whether it names installment products, are not checked. |
| Bank SMS, read from Messages on the Mac | Card purchases between statements | The program needs Full Disk Access from the owner, and the SMS must reach the Mac | The format of a purchase was seen on a screenshot of the owner, 2027-01-01. Reading the real messages is not tested yet |
| Slip images or the slip app | Who was paid, and why | Not every transaction saves a slip | No export feature found in a quick search; not confirmed |
| Slip pictures read by macOS | Works at once, before the statement arrives | Only on a Mac, not inside Docker | One made-up slip: all 17 lines of Thai and English and the QR code read correctly, 0.2 s after a first start of 15 s. No real slip tested yet |

**Suggested direction:** statements as the complete record, SMS for the current round, slips for detail.

**Cheap checks before any build:**

1. Open one credit card e-statement: does it name each installment's product and remaining months?
2. Do the bank's SMS show up in Messages on the Mac, old ones too?

## 5. Business Case [EMPTY]

## 6. MVP Slice [EMPTY]

## 7. Architecture & NFRs [DRAFT]

**Decisions:**

### ADR-001: Statements are read with Claude through the Claude Code CLI (2026-12-27)

- **Context:** A local model uses a lot of the machine and heats it up, and its quality is not proven. The owner already pays for a Claude subscription.
- **Decision:** The backend runs `claude -p` with no tools, no settings, no saved session and a fixed output schema. The provider is chosen for each upload: `claude` (default) or `local` (see ADR-003).
- **Consequences:** The README's "nothing is sent to any cloud" no longer holds for statement uploads that use Claude. The PDF is decrypted locally; the password and the file are never sent or saved. Long numbers are masked to their last 4 digits before sending. Names and addresses printed on a card statement are still sent. The backend must run on the Mac itself, not in Docker, because it uses the signed-in Claude CLI.

### ADR-005: The local model is Qwen4 on llama.cpp (2026-12-31)

- **Context:** `gpt-oss-20b` on Ollama worked. Qwen4 squeezed to 2 bits is about twice as fast at writing and as accurate on the made-up tests, but Ollama could not hold it in memory.
- **Decision:** `run.sh` starts `llama-server`, which reads the model's 11.5 GB n-gram table from disk. The model loads at the first question and leaves memory after 5 idle minutes. The app talks to it in the OpenAI format, which Ollama also speaks, so `gpt-oss-20b` stays available by changing two settings. Reasoning is on (level "low"). It answers two requests at once, and drafts 2 tokens ahead (owner, 2026-12-31).
- **Consequences:** The first question after a pause waits about 13 seconds. The model needs about 14 GB while in use. A chat answer during a statement takes about 30 seconds; with one request at a time it took 96. Drafting 6 tokens is faster on statements but was not chosen: it put one shop in the wrong category in every run. Reasoning makes a card statement take about 51 seconds instead of 26; on bank statements it stops transfers to people from being hidden as the owner's own.

### ADR-004: One list of AI tools for the chat and for MCP (2026-12-31)

- **Context:** The chat had its own hand-written tool descriptions and a second copy of the write logic. The owner wants the app's functions to be available through MCP as well.
- **Decision:** `backend/tools.py` holds 25 functions with a decorator. The chat calls them in the same process; MCP clients on this Mac use `/mcp`. A tool calls the function behind the page, so each rule exists once. Every change is stored as the rows before and after, which makes undo work for every tool.
- **Consequences:** FastAPI was upgraded from 0.111 to 0.170. What an MCP client such as Claude Code reads is sent to its provider. The 10-row question exists only in the app's chat; other clients ask for permission themselves.

### ADR-002: Read tables with code, and meaning with AI (2026-12-27)

- **Context:** The Krungthai layout is already read exactly by code: on a real statement, every running balance matched.
- **Decision:** For bank accounts, code reads the rows and Claude only decides what each row is. For credit cards, Claude reads the text. Both are checked with arithmetic against the statement's own totals, and the owner reviews the rows before they count.

### ADR-003: Installments count month by month (2026-12-27) `[ASSUMED]`

- **Decision:** An installment counts as spending in the round that bills it, not in full on the purchase day. The owner was asked and has not objected; easy to change.

**Non-functional requirements:**

| Attribute | Target | Source of the number |
|---|---|---|
| Privacy | PDF and password never saved to disk. The PDF stays in memory until its rows are added or deleted, or the app stops; app reachable only from localhost and the owner's tailnet | Owner asked for localhost and Tailscale |
| Access control | None inside the app. Anyone on the tailnet can open it | Accepted for the test stage only; needed before any public hosting |

## 8. Backlog & Roadmap [EMPTY]

---

## 9. Risks & Open Questions [DRAFT]

**Risk register:**

| Logged | Risk | Impact | Likelihood | Mitigation | Status |
|---|---|---|---|---|---|
| 2026-12-27 | No real Bangkok Bank card statement has been read yet; the reader is tested on made-up ones | Wrong or missing rows on the first real file | Medium | Arithmetic check and review screen before anything counts | Open |
| 2026-12-27 | The local model is weaker: `gpt-oss-20b` read one made-up card statement in about 48 seconds (Claude: 12), with a correct total but installments marked as purchases | Wrong row types with the local option | Medium | Claude is the default; the printed n/N now decides installments; review screen | Open |
| 2026-12-27 | The MoE model `qwen4:35b-a3b` was tried as the local model and rejected. In Ollama it ran the Mac (32 GB) out of memory. On the colibri C engine (12 GB limit) it read the same statement correctly, but in 371 seconds, and one chat turn took 197 seconds (`gpt-oss-20b`: 22) and said an expense was recorded when it was not | A slow or untrue local option | Low | Replaced by the squeezed version below | Closed |
| 2026-12-31 | The same model squeezed to 2 bits (Unsloth `UD-IQ2_XXS`, llama.cpp, its 11.5 GB n-gram table left on disk) does fit: 12.9 GB of memory. On one made-up test set (a 24-line card statement, 12 bank rows, 8 transfers to people, 5 chat requests) it read the card in 25.5 s (`gpt-oss-20b`: 46 to 48), both with every line, category and total right, and both did all 5 chat requests. Without thinking it marked some transfers to people as the owner's own, which hides spending; with light thinking it did not (13 s for the bank rows, `gpt-oss-20b`: 17 to 25) | Hidden spending if used without thinking on bank rows | Medium | Connected with reasoning on (ADR-005) | Closed |
| 2026-12-31 | With Docker's virtual machine holding about 20 GB, loading `gpt-oss-20b` once drove this Mac to critical memory | The local model fails or the Mac slows down | Medium | Lower Docker's memory limit, or close it, before using a local model | Open |
| 2026-12-31 | Krungthai lines name only a bank and an account number for most payees, so the model cannot tell what was bought | Suggestions stay mostly empty until the owner names each payee once, or uploads the card's monthly e-statement | High | Choices are remembered per payee | Open |
| 2026-12-31 | A moved transfer or a wrong subscription tag cannot be undone in the app | The owner must fix it by hand | Medium | Every change by an AI tool can be undone, and a transfer can be turned back into an expense | Closed |
| 2026-12-26 | The statement import, income and cash flow work exists only as uncommitted files in the main checkout | Work is lost | Medium | Commit it to a branch | Open |

**Open questions:**

| # | Question | Owner | How we'll find out |
|---|---|---|---|
| Q1 | Are the amounts for parents, emergency fund and investment fixed each month, or a share of the salary? | Owner | Conversation |
| Q2 | Why did use stop after August 2026? | Owner | Conversation |
| Q3 | What decision should the app help with? | Owner | Conversation |
| Q4 | Do the wallet budgets match how the owner thinks about money? | Owner | Conversation |
| Q5 | Is the slip app เหมียวจด (MeowJot)? | Owner | Conversation |
| Q7 | Confirm ADR-003: installments count month by month. | Owner | Conversation |
| Q8 | How fresh must the card debt be: the same minute, the same day, or weekly? | Owner | Conversation |
| Q9 | Does the Bangkok Bank card statement name the product and the installment number? | Owner | First real PDF |
| Q10 | Answered by R35: the Mac reads the SMS. Still open: what do a refund and a cancelled purchase look like in an SMS? | Owner | First real one |
| Q11 | What do the owner's real slips look like: which banks, which kinds (transfer, bill, QR payment, top-up), and how much of the receiver's account is hidden? | Owner | 3 to 5 real slips |

---

## 10. Measurement [EMPTY]

---

## Changelog

| Date | Change |
|---|---|
| 2026-12-26 | Created. Recorded evidence from the owner, the local database and the main checkout. No requirements confirmed yet. |
| 2026-12-26 | Added the owner's money flow, draft requirements R1 to R6, candidate data sources and questions Q5 to Q8. Q1 narrowed. |
| 2026-12-27 | Owner confirmed R1 to R6. Added R7 to R13, acceptance criteria, UX research, ADR-001 to ADR-003 and Q9 to Q10. Q6 answered by R8. Stage moved to Build. |
| 2026-12-27 | Built the first slice: statement upload and review, and the card-round overview. Added acceptance criteria for repeated card statements, repeated installments and missing statements. R3 between statements is not built (Q10). |
| 2026-12-27 | Added R14, progress while a statement is read. Tried and rejected `qwen4:35b-a3b` as the local model. |
| 2026-12-31 | Card reader now tells the AI the allowed categories; a local model left them all empty before. Compared `gpt-oss-20b` with a squeezed `qwen4:35b-a3b`. |
| 2026-12-31 | Qwen4 on llama.cpp replaced `gpt-oss-20b` as the local model (R16, ADR-005). Added R15, the original pages on the check screen. Buddhist years are now converted by code. |
| 2026-12-31 | Built R19 to R24. Added their acceptance criteria and ADR-004. The owner's release test is still to come. |
| 2026-12-31 | Settled the local model's settings after 18 measured runs: 2 tokens ahead, two requests at once (ADR-005). |
| 2026-12-31 | Moved personal details out of this file, because the repository is public. R19 to R24 confirmed by the owner. |
| 2026-12-31 | Built R17 and R18, transfers for saved expenses (R2), and reading a savings statement that was uploaded as a card (R9). Added R19 to R24 as drafts, with the plan in `docs/plans/2026-12-31-chat-and-tools-on-every-page.md`. |
| 2026-12-31 | Added R25 and R26 as drafts: payment slips as single expenses, linked to the statement. The reference code cannot link them, because the statement does not print it. Added Q11. |
| 2026-12-31 | R17: payments to one receiver can be given separate categories, as the owner asked during the release test. |
| 2027-01-01 | The decision on Qwen4 is now ADR-005, because two decisions had the number ADR-003. |
| 2027-01-01 | Added R27, the month a salary counts for, and R28, the dates of a round. R25: photos are chosen on the iPhone. Added their acceptance criteria. |
| 2027-01-01 | R8 changed by the owner: a month on the overview is the calendar month plus the card round that closes in it. Added R29, the cash flow plot, and R30, the credit card label. |
| 2027-01-01 | Added R31: the balance of the master wallet follows from the items only. Refill, add and subtract are gone. |
| 2027-01-01 | Added R32: the categories of a wallet are chosen from the wallet. Until now each category had to be opened and moved alone. |
| 2027-01-01 | Added R33: the budget page and the page of wallets and categories became one page, called Wallet. The daily average of a past month was divided by today's date, and now by the days of that month. |
| 2027-01-01 | Added R34: the master wallet starts from what the account held before its first bank statement. It started at 0 before, so the total was too low by that amount. |
| 2027-01-01 | Added R35: card purchases from the bank's SMS, read on the Mac. Q10 is answered. |
| 2027-01-01 | R35: turned on with the Connect iMessage button instead of a command. The app starts the reader itself, so no background service is left. |
| 2027-01-01 | Added R36, a page for the credit card that follows the payment rule, and R37, subscriptions found in the card purchases from the SMS. Purchases from before the first statement are now kept for these two. |
| 2027-01-02 | Added R38: an answer in the chat no longer stops when the phone loses its connection. Before, it was cancelled. |
| 2027-01-02 | Added R39 and R40, the category and the credit card tag of a subscription; R41 and R42, the salary as the monthly limit and the percent of each wallet; and R43, the pie chart on the overview. |
| 2027-01-02 | Added R44, the pie chart of mobile banking and credit card, and R45, the line of the subscriptions. |
