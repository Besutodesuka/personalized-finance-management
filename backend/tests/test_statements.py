"""Tests for reading bank statement PDFs (statement_parser). The API is in test_statement_upload.py.

Real bank PDFs can't be committed (they're personal financial data), so the
fixtures build encrypted, column-laid-out PDFs at test time with reportlab-free
raw PDF drawing via pypdf + pdfplumber's own reader.
"""
import io

import pytest

import statement_parser
from pdf_helper import pdf_with_lines
from statement_parser import (
    StatementError,
    _bucket_by_column,
    _find_columns,
    normalize_date,
    parse_amount,
)


# --- Synthetic statement PDF ---

# Column x positions mimic an SCB passbook statement:
# Date | Description | Withdrawal | Deposit | Balance
STATEMENT_LINES = [
    (60, 700, "Statement of account - SCB"),
    (60, 660, "Date"), (140, 660, "Description"),
    (330, 660, "Withdrawal"), (420, 660, "Deposit"), (500, 660, "Balance"),
    (60, 640, "01/08/2567"), (140, 640, "7-ELEVEN SUKHUMVIT"),
    (340, 640, "120.50"), (505, 640, "9,879.50"),
    (60, 620, "02/08/2567"), (140, 620, "GRAB TRANSPORT"),
    (340, 620, "85.00"), (505, 620, "9,794.50"),
    (60, 600, "03/08/2567"), (140, 600, "SALARY TRANSFER"),
    (425, 600, "30,000.00"), (505, 600, "39,794.50"),
]


@pytest.fixture
def plain_pdf():
    return pdf_with_lines(STATEMENT_LINES)


@pytest.fixture
def encrypted_pdf(plain_pdf):
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(plain_pdf)).pages:
        writer.add_page(page)
    writer.encrypt("s3cret")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# --- Unit: dates and amounts ---

@pytest.mark.parametrize("raw,expected", [
    ("01/08/2567", "2024-08-01"),   # Buddhist era -> Gregorian
    ("01/08/67", "2024-08-01"),     # 2-digit BE: 2067 is future, so read as 2567
    ("15/03/2024", "2024-03-15"),
    ("15/03/24", "2024-03-15"),
    ("5 Aug 2024", "2024-08-05"),
    ("not a date", None),
    ("32/01/2024", None),
    ("", None),
])
def test_normalize_date(raw, expected):
    assert normalize_date(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("1,234.50", 1234.5), ("120.50", 120.5), ("0", 0.0),
    ("100.00-", -100.0), ("abc", None), ("", None),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


# --- Unit: column layout ---

def _word(text, x0, top=100.0):
    return {"text": text, "x0": x0, "x1": x0 + 8 * len(text), "top": top}


def test_find_columns_needs_date_and_money():
    header = [_word("Date", 60), _word("Description", 140),
              _word("Withdrawal", 330), _word("Deposit", 420), _word("Balance", 500)]
    cols = _find_columns(header)
    assert set(cols) == {"date", "description", "withdrawal", "deposit", "balance"}
    # An account-summary line is not a header.
    assert _find_columns([_word("Account", 60), _word("Name", 140)]) is None


def test_find_columns_thai_headers():
    header = [_word("Date", 60), _word("Withdrawal", 330), _word("Balance", 500)]
    cols = _find_columns(header)
    assert cols is not None and "withdrawal" in cols


def test_bucket_separates_withdrawal_from_deposit():
    cols = {"date": (60, 90), "description": (140, 210),
            "withdrawal": (330, 385), "deposit": (420, 460), "balance": (500, 540)}
    line = [_word("01/08/2567", 60), _word("7-ELEVEN", 140), _word("120.50", 340)]
    cells = _bucket_by_column(line, cols)
    assert cells["withdrawal"] == "120.50"
    assert cells["deposit"] == ""
    assert cells["description"] == "7-ELEVEN"


# --- Unit: decrypt + extract ---

def test_decrypt_wrong_password(encrypted_pdf):
    with pytest.raises(StatementError, match="Incorrect PDF password"):
        statement_parser.decrypt(encrypted_pdf, "wrong")


def test_decrypt_right_password(encrypted_pdf):
    out = statement_parser.decrypt(encrypted_pdf, "s3cret")
    assert out.startswith(b"%PDF")


def test_decrypt_rejects_non_pdf():
    with pytest.raises(StatementError):
        statement_parser.decrypt(b"just some bytes", "")


def test_extract_rows(plain_pdf):
    rows = statement_parser.extract_rows(plain_pdf)
    assert len(rows) == 3
    assert rows[0]["date"] == "2024-08-01"
    assert rows[0]["amount"] == 120.5
    assert rows[0]["direction"] == "debit"
    assert "7-ELEVEN" in rows[0]["description"]
    assert rows[2]["direction"] == "credit"  # salary landed in the deposit column
    assert rows[2]["amount"] == 30000.0


def test_detect_bank(plain_pdf):
    assert statement_parser.detect_bank(plain_pdf) == "scb"


def test_a_bank_named_on_a_transfer_line_is_not_the_issuer():
    pdf = pdf_with_lines([(60, 740, "KRUNGTHAI BANK account statement"), (60, 700, "PromptPay to SCB x1234")])
    assert statement_parser.detect_bank(pdf) == "ktb"


def test_apply_rules_sets_category_and_wallet():
    categories = [
        {"id": "c1", "name": "Groceries", "wallet_id": "w1"},
        {"id": "c2", "name": "Transport", "wallet_id": "w1"},
    ]
    rows = [{"description": "7-ELEVEN SUKHUMVIT"}, {"description": "UNKNOWN SHOP"}]
    statement_parser.apply_rules(rows, categories)
    assert rows[0]["category_id"] == "c1" and rows[0]["wallet_id"] == "w1"
    assert "category_id" not in rows[1]


# --- Krungthai layout ---
#
# KTB nests its Thai headers: รายการถอน (withdrawal) starts with รายการ
# (description). First-match-wins filed both money columns under description, the
# header failed its "needs a money column" check, and every page yielded 0 rows.
# Geometry below mirrors a real KTB statement; the transactions are invented.

def _w(text, x0, x1, top=100.0):
    return {"text": text, "x0": x0, "x1": x1, "top": top}


KTB_HEADER = [
    _w("วันที่/เวลา", 40, 75), _w("รายการ", 82, 120),
    _w("รายละเอียด/หมายเลขเช็ค", 210, 300), _w("รายการถอน", 341, 380),
    _w("รายการฝาก", 405, 444), _w("ยอดเงินคงเหลือ", 471, 525), _w("สาขา", 542, 560),
]


def test_classify_header_prefers_the_longest_alias():
    from statement_parser import _classify_header
    assert _classify_header("รายการถอน") == "withdrawal"
    assert _classify_header("รายการฝาก") == "deposit"
    assert _classify_header("รายการ") == "description"
    assert _classify_header("ยอดเงินคงเหลือ") == "balance"
    assert _classify_header("วันที่เวลา") == "date"


def test_find_columns_ktb_header():
    cols = _find_columns(KTB_HEADER)
    assert cols is not None
    assert {"date", "description", "withdrawal", "deposit", "balance", "branch"} <= set(cols)
    # The money columns must not have been absorbed into description.
    assert cols["description"][1] < cols["withdrawal"][0]


def test_bucket_ktb_debit_row():
    cols = _find_columns(KTB_HEADER)
    line = [
        _w("01/07/69", 40, 75), _w("จ่ายค่าสินค้า/บริการ", 82, 138), _w("(MORPSW)", 140, 175),
        _w("002-BILLERID", 210, 265), _w("170.00", 357, 380),
        _w("27,695.26", 487, 525), _w("183", 545, 558),
    ]
    cells = _bucket_by_column(line, cols)
    assert normalize_date(cells["date"]) == "2026-07-01"  # BE 2569
    assert parse_amount(cells["withdrawal"].split()[-1]) == 170.0
    assert cells["deposit"] == ""
    assert parse_amount(cells["balance"].split()[-1]) == 27695.26
    assert cells["branch"] == "183"          # branch code kept out of balance
    assert "002-BILLERID" in cells["description"]


def test_bucket_ktb_credit_row():
    cols = _find_columns(KTB_HEADER)
    line = [
        _w("02/07/69", 40, 75), _w("รับโอนเงิน", 82, 130),
        _w("5,000.00", 415, 444), _w("32,695.26", 487, 525), _w("183", 545, 558),
    ]
    cells = _bucket_by_column(line, cols)
    assert cells["withdrawal"] == ""
    assert parse_amount(cells["deposit"].split()[-1]) == 5000.0


# --- Real-file problems, seen in the August Krungthai statement ---

def test_page_footer_is_not_part_of_the_last_row():
    lines = STATEMENT_LINES + [(60, 580, "")]
    pdf = pdf_with_lines(lines)
    footer = "ธนาคารกรุงไทย จำกัด มหาชน ถนนสุขุมวิท แขวงคลองเตยเหนือ เขตวัฒนา"
    assert statement_parser.NOISE_RE.search(footer)
    assert statement_parser.extract_rows(pdf)[-1]["description"] == "SALARY TRANSFER"


@pytest.mark.parametrize("text, expected", [
    ("DAISO SIAM", None), ("LAPTOPS 4 YOU", None), ("AIS PAYMENT", "u"), ("PAY*AIS", "u"),
])
def test_rules_match_whole_names(text, expected):
    cats = [{"id": "u", "name": "Utilities", "wallet_id": "w"}, {"id": "g", "name": "Groceries", "wallet_id": "w"}]
    row = statement_parser.apply_rules([{"description": text}], cats)[0]
    assert row.get("category_id") == expected


def test_card_bill_is_told_apart_from_a_bank_statement():
    assert statement_parser.is_credit_card("ใบแจ้งยอดบัตรเครดิต วันครบกำหนดชำระ 02/01/70")
    assert not statement_parser.is_credit_card("Krungthai statement  จ่ายบัตรเครดิต BBL 9,000.00")


def test_next_page_header_is_not_part_of_the_last_row():
    from pypdf import PdfReader, PdfWriter
    second = [(60, 740, "Account 981"), (140, 740, "KRUNGTHAI BRANCH")] + [
        (x, y, t.replace("01/08/2567", "04/08/2567")) for x, y, t in STATEMENT_LINES[1:10]]
    writer = PdfWriter()
    for lines in (STATEMENT_LINES, second):
        writer.add_page(PdfReader(io.BytesIO(pdf_with_lines(lines))).pages[0])
    buf = io.BytesIO()
    writer.write(buf)
    rows = statement_parser.extract_rows(buf.getvalue())
    assert [r["description"] for r in rows] == ["7-ELEVEN SUKHUMVIT", "GRAB TRANSPORT", "SALARY TRANSFER",
                                                "7-ELEVEN SUKHUMVIT"]


def test_long_payee_name_reaching_the_money_column_is_kept():
    """Two people must not become the same payee because the name was cut."""
    lines = STATEMENT_LINES[:6] + [
        (60, 640, "01/08/2567"), (140, 640, "TR To SOMSRI"), (270, 640, "0811112222"),
        (340, 640, "120.50"), (505, 640, "9,879.50"),
        (60, 620, "02/08/2567"), (140, 620, "TR fr"), (270, 620, "0811112222"),
        (425, 620, "20.50"), (505, 620, "9,900.00")]
    rows = statement_parser.extract_rows(pdf_with_lines(lines))
    assert [(r["description"], r["amount"], r["direction"]) for r in rows] == [
        ("TR To SOMSRI 0811112222", 120.5, "debit"), ("TR fr 0811112222", 20.5, "credit")]


@pytest.mark.parametrize("name, category", [
    ("STEAMBOAT BUFFET", None), ("TOPSHOP", None), ("AISLE", None),
    ("TOPS MARKET", "Groceries"), ("AIS 5G", "Utilities"), ("BTS SKYTRAIN", "Transport"), ("TRUEMOVE H", "Utilities"),
    ("STEAMGAMES.COM", "Entertainment"), ("LOTUSS", "Groceries"), ("GRABTAXI", "Transport"),
])
def test_merchant_rules_match_whole_short_names(name, category):
    cats = [{"id": c, "name": c, "wallet_id": "w"} for c in ("Entertainment", "Groceries", "Utilities", "Transport")]
    assert statement_parser.apply_rules([{"description": name}], cats)[0].get("category_id") == category
