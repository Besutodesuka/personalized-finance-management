"""Payment slips: what a picture from a banking app says. It is read on this Mac and never saved.

What cannot be read stays empty, because the owner checks every slip before it is saved.
"""
import json
import re
import subprocess
from datetime import date, timedelta

from config import SLIP_READER
from statement_parser import normalize_date, parse_amount

DATE = re.compile(r"(?<!\d)\d{1,2}(?:([/\-.])\d{1,2}\1|\s*[A-Za-zก-๙.]{3,10}\s*)(?:\d{4}|\d{2})(?!\d)")
NUMBER = re.compile(r"(?<![\d.,])\d[\d,]*\.\d{2}(?!\d)")
AMOUNT = re.compile(r"จำนวน(?:เงิน)?|ยอด(?:โอน|ชำระ|เงิน)|Amount|Total", re.I)
NOT_THE_AMOUNT = re.compile(r"ค่าธรรมเนียม|คงเหลือ|\bFee\b|Balance", re.I)
TO = re.compile(r"^(?:ไปยัง|ไปที่|ถึง|ผู้รับเงิน|ผู้รับ|To\b)[\s:]*", re.I)
NOTE = re.compile(r"(?:บันทึกช่วยจำ|บันทึก|\bNote\b|\bMemo\b)[\s:\-]*", re.I)
# Not "Ref.1" of a bill: that is the customer number, the same every month.
REFERENCE = re.compile(r"(?:รหัสอ้างอิง|เลขที่อ้างอิง|หมายเลขอ้างอิง|เลขที่รายการ|\bRef(?:erence)?\.?(?: ?(?:ID|No\.?|Code))?|Transaction ID)[\s:]*", re.I)
CODE = re.compile(r"[A-Za-z0-9]{8,}")
ACCOUNT = re.compile(r"(?:[\dxX*•×]+-){3,}[\dxX*•×]+|[xX*•×]+-(?:[\dxX*•×]+-)+[\dxX*•×]+")
BANK = re.compile(r"ธนาคาร|กรุงไทย|กรุงเทพ|กสิกร|ไทยพาณิชย์|กรุงศรี|ทหารไทย|ออมสิน|พร้อมเพย์|PromptPay|Krungthai|Bangkok Bank|KBank|Kasikorn|SCB|TTB|Bank\b", re.I)
SLIP_QR = re.compile(r"00\d\d0006000001")  # the code for checking a slip, and no other QR code on it


class SlipError(Exception):
    """The picture cannot be read."""


class NoReader(SlipError):
    """Only macOS can read a picture."""


def recognize(raw: bytes) -> dict:
    """The rows of text and the QR codes of a picture."""
    if not SLIP_READER.exists():
        raise NoReader("Reading photos needs the app to run on a Mac, started with run.sh")
    try:
        done = subprocess.run([SLIP_READER], input=raw, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired as e:
        raise SlipError("Reading this photo took too long. Try again.") from e
    if done.returncode:
        raise SlipError("This file is not a picture that can be read")
    return json.loads(done.stdout)


def _beside(lines: list[str], label: re.Pattern) -> list[str]:
    """What stands after a label, or in the next row when the label stands alone."""
    found = []
    for line, below in zip(lines, [*lines[1:], ""]):
        if at := label.search(line):
            found.append(line[at.end():].strip() or below)
    return found


def _date(lines: list[str]) -> str | None:
    newest = (date.today() + timedelta(days=1)).isoformat()
    days = (normalize_date(m.group()) for line in lines for m in DATE.finditer(line))
    return next((d for d in days if d and d <= newest), None)


def _amount(lines: list[str]) -> float | None:
    usable = [line for above, line in zip(["", *lines], lines)
              if not NOT_THE_AMOUNT.search(line) and not (NOT_THE_AMOUNT.search(above) and not NUMBER.search(above))]
    labelled = [m.group() for text in _beside(usable, AMOUNT) if (m := NUMBER.search(text))]
    numbers = [parse_amount(n) for n in labelled[:1] or [n for line in usable for n in NUMBER.findall(line)]]
    return max(numbers, default=None)


def _receiver(lines: list[str]) -> str:
    if named := [t for t in _beside(lines, TO) if t]:
        return named[0]
    accounts = [i for i, line in enumerate(lines) if ACCOUNT.search(line)]
    if len(accounts) < 2:
        return ""  # one account is the sender's
    between = lines[accounts[0] + 1:accounts[1]]
    return next((t for t in between if len(t) > 2 and not BANK.match(t)), "")


def parse(found: dict) -> dict:
    # macOS writes "ำ" as two signs.
    lines = [line.replace("\u0e4d\u0e32", "\u0e33").strip() for line in found["lines"]]
    note = next((line[m.end():] for line in lines if (m := NOTE.search(line))), "")
    printed = next((m.group() for text in _beside(lines, REFERENCE) if (m := CODE.match(text))), None)
    return {"date": _date(lines), "amount": _amount(lines),
            "description": ", ".join(t for t in (_receiver(lines), note) if t),
            "slip_ref": next((q for q in found["qr"] if SLIP_QR.match(q)), printed)}
