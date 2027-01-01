"""Build small text-layer PDFs for tests. Real statements are personal data and stay out of git."""
import io

from pypdf import PdfReader, PdfWriter


def pdf_with_lines(lines):
    """One-page PDF from (x, y, text) tuples, keeping exact x positions."""
    ops = ["BT", "/F1 9 Tf"]
    for x, y, text in lines:
        ops.append(f"1 0 0 1 {x} {y} Tm ({text}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def encrypt(pdf, password):
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf)).pages:
        writer.add_page(page)
    writer.encrypt(password, algorithm="AES-256")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def bank_pdf(rows, opening=10000.0):
    """rows: (YYYY-MM-DD, description, signed amount). Prints a running balance."""
    lines = [(60, 740, "KRUNGTHAI BANK account statement 9811234567"),
             (60, 700, "Date"), (140, 700, "Description"), (330, 700, "Withdrawal"),
             (420, 700, "Deposit"), (500, 700, "Balance")]
    y, balance = 680, opening
    for date, desc, amount in rows:
        balance += amount
        yyyy, mm, dd = date.split("-")
        lines += [(60, y, f"{dd}/{mm}/{yyyy}"), (140, y, desc),
                  (340 if amount < 0 else 425, y, f"{abs(amount):,.2f}"), (505, y, f"{balance:,.2f}")]
        y -= 20
    return pdf_with_lines(lines)


def card_pdf(tag="1", lines=()):
    """Only has to look like a card statement; tests fake the AI's reply."""
    return pdf_with_lines([(60, 700, "BANGKOK BANK CREDIT CARD STATEMENT"),
                           (60, 680, "Payment due date"), (60, 660, "Minimum payment"),
                           (60, 640, f"ref {tag}"),
                           *((60, 600 - 20 * i, line) for i, line in enumerate(lines))])
