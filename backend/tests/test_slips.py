"""Payment slips from photos (R25, R26). The layouts are made up; no real slip is in this repository."""
import subprocess

import pytest

import slips

QR = "0041000600000101030140225202612311A2B3C4D5E6F7G8H5102TH9104ABCD"
KTB = ["กรุงไทย", "โอนเงินสำเร็จ", "รหัสอ้างอิง A1b2c3d4e5f6g7", "นาย ตัวอย่าง ใจดี", "กรุงไทย", "XXX-X-XX123-4",
       "น.ส. สมมติ รักเรียน", "ธนาคารกสิกรไทย", "XXX-X-XX567-8", "จำนวนเงิน 1,250.00 บาท", "ค่าธรรมเนียม 0.00 บาท",
       "วันที่ทำรายการ 31 ธ.ค. 2569 - 14:05", "บันทึกช่วยจำ ค่าข้าว"]


def read(lines, qr=()):
    return slips.parse({"lines": lines, "qr": list(qr)})


def test_r25_a_transfer_is_read():
    assert read(KTB, [QR]) == {"date": "2026-12-31", "amount": 1250.0, "description": "น.ส. สมมติ รักเรียน, ค่าข้าว",
                               "slip_ref": QR}


@pytest.mark.parametrize("printed, expected", [
    ("31 ธ.ค. 69 14:05", "2026-12-31"), ("31 ธ.ค. 2569", "2026-12-31"), ("31 ธันวาคม 2569", "2026-12-31"),
    ("1 ม.ค. 70", "2027-01-01"), ("31 Dec 2026, 14:05", "2026-12-31"), ("31 Dec 26", "2026-12-31"),
    ("31/12/2026 14:05", "2026-12-31"), ("31/12/2569", "2026-12-31"), ("31-12-69", "2026-12-31"),
    ("31 ก.พ. 2569", None), ("no date here", None),
])
def test_r25_dates(printed, expected):
    assert read([printed])["date"] == expected


@pytest.mark.parametrize("lines, expected", [
    (["จำนวนเงิน", "45.00 บาท", "ค่าธรรมเนียม", "10.00 บาท"], 45.0),   # the value stands under its label
    (["Amount", "THB 1,234.50", "Fee", "0.00"], 1234.5),
    (["ค่าธรรมเนียม 25.00 บาท", "3,000.00"], 3000.0),                   # no label: never the fee
    (["ยอดเงินคงเหลือ 99,999.00", "จำนวนเงิน 20.00"], 20.0),
    (["โอนเงินสำเร็จ"], None),
])
def test_r25_amounts(lines, expected):
    assert read(lines)["amount"] == expected


@pytest.mark.parametrize("lines, expected", [
    (["From", "MR. SAMPLE", "To", "EXAMPLE COFFEE CO., LTD.", "Biller ID 0105500000000"], "EXAMPLE COFFEE CO., LTD."),
    (["ไปยัง ร้านตัวอย่าง", "จำนวนเงิน 20.00"], "ร้านตัวอย่าง"),
    (["นาย ตัวอย่าง ใจดี", "XXX-X-XX123-4"], ""),                        # only the sender: do not guess
])
def test_r25_receivers(lines, expected):
    assert read(lines)["description"] == expected


def test_r25_without_a_qr_code_the_printed_reference_is_used():
    assert read(KTB)["slip_ref"] == "A1b2c3d4e5f6g7"
    assert read(KTB, ["https://example.com/promotion"])["slip_ref"] == "A1b2c3d4e5f6g7"
    assert read(["จำนวนเงิน 20.00"])["slip_ref"] is None


# --- The upload ---

@pytest.fixture
def photo(client, monkeypatch):
    monkeypatch.setattr(slips, "recognize", lambda raw: {"lines": KTB, "qr": [QR]})
    return lambda: client.post("/api/expenses/slip", files={"file": ("slip.jpg", b"picture", "image/jpeg")})


def save(client, slip, **more):
    c = client.get("/api/categories").json()[0]
    return client.post("/api/expenses", json={"category_id": c["id"], "wallet_id": c["wallet_id"], **slip, **more})


def test_r25_reading_a_slip_saves_nothing(client, photo):
    slip = photo().json()
    assert (slip["amount"], slip["already"]) == (1250.0, [])
    assert client.get("/api/expenses").json() == []


def test_r25_the_same_slip_is_refused_the_second_time(client, photo):
    slip = photo().json()
    assert save(client, {k: slip[k] for k in ("date", "amount", "description", "slip_ref")}).status_code == 200
    again = photo()
    assert again.status_code == 409 and "สมมติ" in again.json()["detail"]
    assert save(client, {k: slip[k] for k in ("date", "amount", "description", "slip_ref")}).status_code == 409
    assert len(client.get("/api/expenses").json()) == 1


def test_r25_editing_an_expense_keeps_its_slip(client, photo):
    slip = {k: v for k, v in photo().json().items() if k != "already"}
    saved = save(client, slip).json()
    client.put(f"/api/expenses/{saved['id']}", json={k: saved[k] for k in ("date", "amount", "category_id", "wallet_id")}
               | {"description": "lunch"})
    assert photo().status_code == 409


def test_r26_a_payment_that_is_already_in_the_books_is_named(client, photo):
    save(client, {"date": "2026-12-31", "amount": 1250, "description": "TRANSFER 004-5678"})
    save(client, {"date": "2026-12-30", "amount": 1250, "description": "another day"})
    assert photo().json()["already"] == ["TRANSFER 004-5678"]


def test_r25_reading_needs_a_mac(client, monkeypatch, tmp_path):
    monkeypatch.setattr(slips, "SLIP_READER", tmp_path / "missing")
    r = client.post("/api/expenses/slip", files={"file": ("slip.jpg", b"picture", "image/jpeg")})
    assert r.status_code == 503 and "Mac" in r.json()["detail"]


@pytest.mark.parametrize("fails", [
    lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"not a picture"),
    lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("read-slip", 60)),
])
def test_r25_a_file_that_is_not_a_picture(client, monkeypatch, tmp_path, fails):
    (tmp_path / "reader").touch()
    monkeypatch.setattr(slips, "SLIP_READER", tmp_path / "reader")
    monkeypatch.setattr(slips.subprocess, "run", fails)
    r = client.post("/api/expenses/slip", files={"file": ("slip.jpg", b"%PDF", "image/jpeg")})
    assert r.status_code == 400
