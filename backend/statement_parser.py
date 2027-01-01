"""Bank e-statement parsing: decrypt -> column-aware row extraction -> merchant rules.

Pure functions only (no FastAPI, no DB, no AI). Text-layer PDFs only; scanned statements are out
of scope by design (no OCR engine in the image).

Column positions matter: `extract_text()` collapses the withdrawal and deposit
columns into one stream, which makes a debit indistinguishable from a credit. So we
read words with their x coordinates and bucket them by the header's column ranges.
"""
from __future__ import annotations

import io
import os
import re
import threading
from datetime import datetime

import pdfplumber
from pypdf import PdfReader, PdfWriter


class StatementError(Exception):
    """Bad password or unreadable statement; callers map it to HTTP 400."""


# --- Decryption ---

def decrypt(pdf_bytes: bytes, password: str = "") -> bytes:
    """Return decrypted PDF bytes. Raises StatementError on a wrong password.

    The decrypted pages are re-serialized because pdfplumber (pdfminer.six) has
    weaker AES-256 support than pypdf — pypdf owns the crypto, pdfplumber only
    ever sees a plain PDF.
    """
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception as e:  # noqa: BLE001 - any pypdf failure is "not a PDF" to the caller
        raise StatementError(f"Not a readable PDF: {e}") from e

    if reader.is_encrypted:
        try:
            opened = reader.decrypt(password or "")
        except Exception as e:  # noqa: BLE001 - unsupported cipher, bad key, etc.
            raise StatementError("Incorrect PDF password") from e
        if not opened:
            raise StatementError("Incorrect PDF password")

    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# --- Pages as pictures ---

_drawing = threading.Lock()  # pdfium, which draws the pages, must not be used by two threads at once


def page_count(pdf_bytes: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf_bytes)).pages)


def page_image(pdf_bytes: bytes, number: int) -> bytes:
    """One page as a PNG. Pages count from 1."""
    out = io.BytesIO()
    with _drawing, pdfplumber.open(io.BytesIO(pdf_bytes), pages=[number]) as pdf:
        pdf.pages[0].to_image(resolution=150).original.save(out, "PNG")
    return out.getvalue()


# --- Bank detection ---

BANK_PROFILES: dict[str, tuple[str, ...]] = {
    "scb": ("ไทยพาณิชย์", "SCB", "SIAM COMMERCIAL"),
    "bbl": ("ธนาคารกรุงเทพ", "BANGKOK BANK", "BUALUANG"),
    "ktb": ("กรุงไทย", "KRUNGTHAI", "KRUNG THAI"),
    "ttb": ("ทีเอ็มบีธนชาต", "TMBTHANACHART", "TTB"),
}


def detect_bank(pdf_bytes: bytes) -> str:
    """Best-effort issuer from the first page. Unknown layouts fall back to
    'generic', which uses the same shared column aliases."""
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            if not pdf.pages:
                return "generic"
            text = (pdf.pages[0].extract_text() or "").upper()
    except Exception:  # noqa: BLE001 - detection is advisory, never fatal
        return "generic"
    # The issuer stands in the heading; the other banks are named further down, on transfer lines.
    first = {text.find(m.upper()): bank for bank, markers in BANK_PROFILES.items() for m in markers if m.upper() in text}
    return first[min(first)] if first else "generic"


# --- Column layout ---

# Aliases are shared across the supported banks (SCB/BBL/KTB/ttb all print the
# same five columns under Thai or English headers). A bank with a genuinely
# different layout gets its own entry here rather than new parsing code.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("date", "วันที่", "วันที่/เวลา", "วันทำรายการ", "วันเดือนปี",
             "transactiondate", "postingdate"),
    "time": ("time", "เวลา"),
    "description": ("description", "รายการ", "รายละเอียด", "details", "transaction",
                    "particulars", "channel", "ช่องทาง"),
    "withdrawal": ("withdrawal", "withdraw", "debit", "ถอน", "ถอนเงิน", "เดบิต",
                   "รายการถอน", "ถอนเงินโอนออก", "จำนวนเงินถอน"),
    "deposit": ("deposit", "credit", "ฝาก", "ฝากเงิน", "เครดิต",
                "รายการฝาก", "ฝากเงินโอนเข้า", "จำนวนเงินฝาก"),
    "balance": ("balance", "คงเหลือ", "ยอดคงเหลือ", "ยอดเงินคงเหลือ", "ยอดคงเหลือบัญชี"),
    # Not used for values, but KTB prints a branch code hard against the balance
    # column; without a column of its own it lands in `balance`.
    "branch": ("branch", "สาขา", "รหัสสาขา"),
}

# Header/footer noise that sits in the transaction band on some statements.
NOISE_RE = re.compile(
    r"ยอดยกมา|ยกไป|brought\s*forward|carried\s*forward|page\s*\d|หน้า\s*\d|"
    r"^total\b|^รวม|statement|continued|"
    r"ถนน.*แขวง",  # the bank's own address in the page footer
    re.IGNORECASE,
)

DATE_NUMERIC_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$")
DATE_TEXT_RE = re.compile(r"^(\d{1,2})[\s/\-.]*([A-Za-zก-๙.]{3,10})[\s/\-.]*(\d{2,4})$")
AMOUNT_RE = re.compile(r"^-?\d[\d,]*\.?\d*-?$")

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "มค": 1, "กพ": 2, "มีค": 3, "เมย": 4, "พค": 5, "มิย": 6,
    "กค": 7, "สค": 8, "กย": 9, "ตค": 10, "พย": 11, "ธค": 12,
    "มกร": 1, "กุม": 2, "มีน": 3, "เมษ": 4, "พฤษ": 5, "มิถ": 6,  # written in full
    "กรก": 7, "สิง": 8, "กัน": 9, "ตุล": 10, "พฤศ": 11, "ธัน": 12,
}


def _norm_token(text: str) -> str:
    """Strip punctuation/space so 'ถอน/โอนออก' and 'Withdrawal:' match aliases."""
    return re.sub(r"[^0-9A-Za-zก-๙]", "", text or "").lower()


def resolve_year(year: int) -> int:
    """Normalize Buddhist-era and 2-digit years to a Gregorian year.

    2567 -> 2024. Two digits are ambiguous: 67 would be a future Gregorian year,
    so it is read as BE 2567; 24 stays 2024.
    """
    if year >= 2400:
        return year - 543
    if year < 100:
        gregorian = 2000 + year
        if gregorian > datetime.now().year + 1:
            return 2500 + year - 543
        return gregorian
    return year


def normalize_date(text: str) -> str | None:
    """Parse one statement date cell into YYYY-MM-DD, or None if it isn't a date."""
    raw = (text or "").strip()
    if not raw:
        return None

    m = DATE_NUMERIC_RE.match(raw)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = DATE_TEXT_RE.match(raw.replace(" ", ""))
        if not m:
            return None
        day, year = int(m.group(1)), int(m.group(3))
        month = MONTHS.get(_norm_token(m.group(2))[:3]) or MONTHS.get(_norm_token(m.group(2))[:2])
        if not month:
            return None

    try:
        return datetime(resolve_year(year), month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_amount(text: str) -> float | None:
    """'1,234.50' -> 1234.5. Returns None for anything that isn't a number."""
    raw = (text or "").strip().replace("฿", "").replace("THB", "")
    if not AMOUNT_RE.match(raw):
        return None
    raw = raw.replace(",", "")
    negative = raw.endswith("-")  # some statements trail the minus sign
    raw = raw.rstrip("-")
    try:
        value = float(raw)
    except ValueError:
        return None
    return -value if negative else value


def _group_lines(words: list[dict], tolerance: float = 3.0) -> list[list[dict]]:
    """Bucket words into visual lines by their `top` coordinate."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if lines and abs(w["top"] - lines[-1][0]["top"]) <= tolerance:
            lines[-1].append(w)
        else:
            lines.append([w])
    for line in lines:
        line.sort(key=lambda w: w["x0"])
    return lines


def _classify_header(token: str) -> str | None:
    """Which column a header word names, or None.

    Longest alias wins — Thai headers nest: KTB's `รายการถอน` (withdrawal) starts
    with `รายการ` (description), so first-match-wins would file both money columns
    under description and the header would be rejected outright.
    """
    if not token:
        return None
    best_col, best_len = None, 0
    for col, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            norm = _norm_token(alias)
            if norm and len(norm) > best_len and (token == norm or token.startswith(norm)):
                best_col, best_len = col, len(norm)
    return best_col


def _find_columns(line: list[dict]) -> dict[str, tuple[float, float]] | None:
    """If `line` is a column header, return each column's x range.

    A header must carry a date column plus at least one money column — that rules
    out the account-summary block above the transaction table.
    """
    found: dict[str, tuple[float, float]] = {}
    for w in line:
        col = _classify_header(_norm_token(w["text"]))
        if not col:
            continue
        if col in found:  # multi-word header: widen the range
            found[col] = (min(found[col][0], w["x0"]), max(found[col][1], w["x1"]))
        else:
            found[col] = (w["x0"], w["x1"])
    if "date" not in found:
        return None
    if not ({"withdrawal", "deposit", "balance"} & set(found)):
        return None
    return found


def _bucket_by_column(line: list[dict], cols: dict[str, tuple[float, float]]) -> dict[str, str]:
    """Assign each word to a column using midpoints between adjacent headers.

    Money columns are right-aligned under left/centre-aligned headers, so a
    contains-check on the header range would drop them; midpoint boundaries
    keep each amount with its own column.
    """
    ordered = sorted(cols.items(), key=lambda kv: kv[1][0])
    bounds = [
        (ordered[i][1][1] + ordered[i + 1][1][0]) / 2
        for i in range(len(ordered) - 1)
    ]
    buckets: dict[str, list[str]] = {name: [] for name, _ in ordered}
    for w in line:
        centre = (w["x0"] + w["x1"]) / 2
        idx = 0
        while idx < len(bounds) and centre >= bounds[idx]:
            idx += 1
        buckets[ordered[idx][0]].append(w["text"])
    return {name: " ".join(parts).strip() for name, parts in buckets.items()}


def _is_money(token: str) -> bool:
    """Statements print satang on every amount; an account number has none."""
    return bool(re.search(r"\.\d{2}-?$", token)) and parse_amount(token) is not None


def _last_amount(cell: str) -> float | None:
    """Amounts sit at the end of a cell; ignore any stray text before them."""
    return next((parse_amount(t) for t in reversed(cell.split()) if _is_money(t)), None)


def extract_rows(pdf_bytes: bytes, bank: str = "generic", max_rows: int = 2000) -> list[dict]:
    """Extract transaction rows from a decrypted statement.

    A line whose date cell parses opens a new row; a line without one continues
    the previous row's description (statements wrap long merchant names).
    """
    rows: list[dict] = []
    cols: dict[str, tuple[float, float]] | None = None
    # Set STATEMENT_DEBUG=<path> to dump each page's grouped lines with their x
    # positions and header matches — the fastest way to add an unseen bank layout.
    debug = os.getenv("STATEMENT_DEBUG")

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            continues = False  # a page's own heading never belongs to the last row of the page before
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            if debug:
                with open(debug, "a", encoding="utf-8") as fh:
                    fh.write(f"\n===== PAGE: {len(words)} words, {len(page.images)} images =====\n")
                    for i, dl in enumerate(_group_lines(words)[:45]):
                        hit = _find_columns(dl)
                        mark = f"  <== HEADER {sorted(hit)}" if hit else ""
                        cells = " | ".join(f"{w['text']}@{w['x0']:.0f}" for w in dl)
                        fh.write(f"[{i:02d}] {cells}{mark}\n")
            for line in _group_lines(words):
                header = _find_columns(line)
                if header:
                    cols = header  # later pages repeat the header; keep the newest
                    continue
                if cols is None:
                    continue

                cells = _bucket_by_column(line, cols)
                text = " ".join(w["text"] for w in line)
                date = normalize_date(cells.get("date", ""))

                if date is None:
                    # Continuation line for the row above (never for noise).
                    desc = cells.get("description", "").strip()
                    if continues and desc and not NOISE_RE.search(text):
                        rows[-1]["description"] = f"{rows[-1]['description']} {desc}".strip()
                    continue
                if NOISE_RE.search(text):
                    continue

                withdrawal = _last_amount(cells.get("withdrawal", ""))
                deposit = _last_amount(cells.get("deposit", ""))
                # A statement never debits and credits the same line; when the
                # layout blurs the two, the withdrawal column wins.
                if withdrawal:
                    amount, direction = withdrawal, "debit"
                elif deposit:
                    amount, direction = deposit, "credit"
                else:
                    continue

                rows.append({
                    "date": date,
                    # A long payee name runs into the empty space of the money column.
                    "description": " ".join([*cells.get("description", "").split(),
                                             *(t for t in cells.get("withdrawal", "").split() if not _is_money(t))]),
                    "amount": abs(amount),
                    "direction": direction,
                    "balance": _last_amount(cells.get("balance", "")),
                    "raw": text,
                })
                continues = True
                if len(rows) >= max_rows:
                    return rows
    return rows


# --- Categorization ---

# Deterministic merchant rules run first: repeatable, instant, and they cover the
# bulk of a Thai statement. A name must start where a word starts: DAISO is not AIS. Only the leftovers go to the AI.
# Each rule names the categories it fits, best first: older books do not have all of them.
RULES: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (re.compile(r"(?<![A-Z])(?:7[\-\s]?ELEVEN|CP ALL|SEVEN ELEVEN|LOTUS|TESCO|BIG ?C|MAKRO|GOURMET|VILLA MARKET|TOPS\b)"), ("Groceries",)),
    (re.compile(r"(?<![A-Z])(?:GRAB ?FOOD|LINE ?MAN|ROBINHOOD|FOODPANDA)"), ("Food Delivery", "Dining Out")),
    (re.compile(r"(?<![A-Z])(?:PTT\b|BANGCHAK|SHELL\b|ESSO\b|CALTEX|EXPRESSWAY)"), ("Car & Fuel", "Transport")),
    (re.compile(r"(?<![A-Z])(?:GRAB|BOLT|BTS\b|MRT\b|BEM\b|TAXI)"), ("Transport",)),
    (re.compile(r"(?<![A-Z])(?:STARBUCKS|CAFE ?AMAZON|AMAZON CAFE|COFFEE|KAMU|INTHANIN|PUNTHAI)"), ("Cafe",)),
    (re.compile(r"(?<![A-Z])(?:NETFLIX|SPOTIFY|YOUTUBE|DISNEY|HBO\b|APPLE\.COM|ICLOUD)"), ("Subscriptions", "Entertainment")),
    (re.compile(r"(?<![A-Z])(?:STEAM(?:\b|GAMES|POWERED)|PLAYSTATION)"), ("Entertainment",)),
    (re.compile(r"(?<![A-Z])(?:\bMEA\b|\bPEA\b|METROPOLITAN ELECTRIC|WATERWORKS)"), ("Utilities",)),
    (re.compile(r"(?<![A-Z])(?:TRUE(?:\b|MOVE|ONLINE)|AIS\b|DTAC|NT ?TELECOM|3BB)"), ("Phone & Internet", "Utilities")),
    (re.compile(r"(?<![A-Z])(?:MCDONALD|KFC|BURGER|PIZZA|SUSHI|SHABU|MK ?RESTAURANT|RESTAURANT|FOODCOURT|FOOD COURT)"), ("Dining Out",)),
    (re.compile(r"(?<![A-Z])(?:AGODA|BOOKING\.COM|AIRBNB|HOTEL|RESORT|TRAVELOKA)"), ("Travel", "Hotel")),
    (re.compile(r"(?<![A-Z])(?:THAI AIRWAYS|AIRASIA|BANGKOK AIRWAYS|NOK ?AIR|LION ?AIR|AIRLINE|\bTG\d)"), ("Travel", "Flight")),
]


def _match_category(name: str, categories: list[dict]) -> dict | None:
    """Exact then substring match — same resolution order as
    `_find_or_create_category` in routers/chat.py, so the AI chat and the importer
    land expenses in the same place. Never creates a category."""
    if not name:
        return None
    lowered = name.lower()
    for c in categories:
        if c["name"].lower() == lowered:
            return c
    for c in categories:
        if lowered in c["name"].lower():
            return c
    return None


def apply_rules(rows: list[dict], categories: list[dict]) -> list[dict]:
    """Tag rows whose description matches a merchant rule. The matched category
    carries its own wallet_id, so the wallet is never a second guess."""
    for row in rows:
        if row.get("category_id"):
            continue
        text = (row.get("description") or "").upper()
        for pattern, names in RULES:
            if pattern.search(text):
                cat = next(filter(None, (_match_category(name, categories) for name in names)), None)
                if cat:
                    row["category_id"] = cat["id"]
                    row["wallet_id"] = cat["wallet_id"]
                    row["matched_by"] = "rule"
                break
    return rows


# Deposits get a source instead of a spending category. Thai statements label
# these consistently enough that rules alone cover them; unknown falls to
# "transfer", the overwhelmingly common case on a personal account.
INCOME_SOURCE_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"เงินเดือน|SALARY|PAYROLL|เงินได้"), "salary"),
    (re.compile(r"ดอกเบี้ย|INTEREST"), "interest"),
    (re.compile(r"เงินปันผล|DIVIDEND|กองทุน|MUTUAL|SET\b"), "investment"),
    (re.compile(r"คืนเงิน|REFUND|REVERSAL|ยกเลิก"), "refund"),
]


def guess_income_source(description: str) -> str:
    text = (description or "").upper()
    for pattern, source in INCOME_SOURCE_RULES:
        if pattern.search(text):
            return source
    return "transfer"


def is_credit_card(text: str) -> bool:
    """A card bill names the card and asks for a payment; a bank statement may only name the card."""
    t = text.upper()
    return any(w in t for w in ("CREDIT CARD", "บัตรเครดิต")) and any(
        w in t for w in ("MINIMUM PAYMENT", "PAYMENT DUE", "ขั้นต่ำ", "ครบกำหนดชำระ", "วันที่ครบกำหนด"))


def count_dated_lines(text: str) -> int:
    """About how many transactions a card statement has: lines that start with a day and hold an amount."""
    return len(re.findall(r"(?m)^\s*\d{1,2}[/\-. ]\S+.*\d\.\d\d", text))


def extract_text(pdf_bytes: bytes) -> str:
    """All text with its columns kept apart by spaces."""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = [page.extract_text(layout=True) or "" for page in pdf.pages]
    return "\n".join(line.rstrip() for page in pages for line in page.splitlines() if line.strip())
