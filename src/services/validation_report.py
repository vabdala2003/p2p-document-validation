from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from src.services.documents_validator import ValidationAudit

SUCCESS = "validation_successful.pdf"
FAILURE = "validation_failed.pdf"


def is_validation_report(name: str) -> bool:
    """Recognize current and legacy report names inside validation folders."""
    return name in (SUCCESS, FAILURE) or (
        name.startswith("p2p_validation_report_") and name.lower().endswith(".pdf")
    )


NAVY = "#132F48"
TEAL = "#006B61"
RED = "#A33028"
MUTED = "#50667A"
WIDTH = A4[0] - 84


def _text(value, size=9, color=NAVY, bold=False, right=False):
    """Wrap document values safely, including filenames and OCR messages."""
    style = ParagraphStyle(
        "value",
        fontName="Helvetica-Bold" if bold else "Helvetica",
        fontSize=size,
        leading=size + 3,
        textColor=color,
        alignment=2 if right else 0,
    )
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def _heading(title):
    """Keep each title on the same page as the first data row."""
    heading = _text(title, 12, NAVY, True)
    heading.keepWithNext = True
    heading.spaceBefore = 15
    heading.spaceAfter = 6
    return heading


def _table(headers, rows, widths, numeric=False):
    """Repeat column labels on subsequent pages and highlight discrepancies."""
    data = [
        [
            _text(label, 8, "white", True, numeric and i > 0)
            for i, label in enumerate(headers)
        ]
    ]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), ["#F0F5F8", "#FAFBFC"]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for row_number, (cells, failed) in enumerate(rows, 1):
        if failed:
            style.append(("BACKGROUND", (0, row_number), (-1, row_number), "#FDEAE7"))
        data.append(
            [
                _text(value, 9, RED if failed else NAVY, i == 0, numeric and i > 0)
                for i, value in enumerate(cells)
            ]
        )
    return Table(
        data,
        colWidths=[WIDTH * w / 100 for w in widths],
        style=style,
        repeatRows=1,
        splitInRow=1,
    )


def _values(check, *keys):
    """Distinguish an absent value from a field that does not apply."""
    return [
        (
            "—"
            if key not in check.values
            else "Missing" if check.values[key] in (None, "") else check.values[key]
        )
        for key in keys
    ]


def _comparisons(audit):
    """Group the actual comparisons by document, fulfillment and cost."""
    if audit.references:
        labels = {
            "purchase_order_id": "Order ID",
            "supplier_id": "Supplier ID",
            "invoice_id": "Invoice ID",
            "currency": "Currency",
            "total": "Total",
        }
        rows = [
            ([labels.get(key, key), *_values(check, "PO", "GRN", "SI")], check.reason)
            for key, check in audit.references.items()
        ]
        yield _heading("Document comparison")
        yield _table(
            ["Field", "Purchase order", "Goods receipt", "Supplier invoice"],
            rows,
            [20, 27, 26, 27],
        )
    quantities, prices = [], []
    for sku, checks in audit.items.items():
        if "quantity" in checks and "rejected" in checks:
            qty, rejected = checks["quantity"], checks["rejected"]
            quantities.append(
                (
                    [
                        sku,
                        *_values(
                            qty,
                            "PO_ordered",
                            "GRN_ordered",
                            "GRN_received",
                            "GRN_accepted",
                        ),
                        *_values(rejected, "GRN"),
                        *_values(qty, "SI_invoiced"),
                    ],
                    qty.reason or rejected.reason,
                )
            )
        if "unit_price" in checks and "line_total" in checks:
            unit, total = checks["unit_price"], checks["line_total"]
            prices.append(
                (
                    [sku, *_values(unit, "PO", "SI"), *_values(total, "PO", "SI")],
                    unit.reason or total.reason,
                )
            )
    if quantities:
        yield _heading("Quantities by SKU")
        yield _table(
            [
                "SKU",
                "PO ordered",
                "GRN ordered",
                "Received",
                "Accepted",
                "Rejected",
                "Invoiced",
            ],
            quantities,
            [19, 14, 15, 13, 13, 13, 13],
            True,
        )
    if prices:
        yield _heading("Prices and line totals")
        yield _table(
            [
                "SKU",
                "Unit price · PO",
                "Unit price · SI",
                "Line total · PO",
                "Line total · SI",
            ],
            prices,
            [20] * 5,
            True,
        )


def _story(audit):
    """Lead with the decision and any issues before showing the evidence."""
    count = len(audit.failures)
    status = (
        f"Failed   /   {count} issue{'s' if count != 1 else ''} to review"
        if count
        else "Successful   /   All checks passed"
    )
    yield _text(audit.order, 21, NAVY, True)
    yield Spacer(1, 8)
    yield Table(
        [[_text(status, 12, RED if count else TEAL, True)]],
        colWidths=[WIDTH],
        style=[
            ("BACKGROUND", (0, 0), (-1, -1), "#FDEAE7" if count else "#DFF4ED"),
            ("LINEBEFORE", (0, 0), (0, 0), 3, RED if count else TEAL),
            ("LEFTPADDING", (0, 0), (0, 0), 12),
            ("TOPPADDING", (0, 0), (0, 0), 9),
            ("BOTTOMPADDING", (0, 0), (0, 0), 9),
        ],
    )
    for number, message in enumerate(audit.failures, 1):
        yield Spacer(1, 6)
        yield _text(f"{number}.  {audit.summaries.get(message, message)}", 10, RED)
    if count and not audit.references:
        yield Spacer(1, 8)
        yield _text("Three-way matching could not be completed.", 10, MUTED)
    yield from _comparisons(audit)
    if audit.files:
        yield _heading("Source documents")
        labels = {
            "purchase_order": "PO  ·  Purchase order",
            "goods_receipt_note": "GRN  ·  Goods receipt note",
            "supplier_invoice": "SI  ·  Supplier invoice",
        }
        for key, label in labels.items():
            if key in audit.files:
                yield Table(
                    [[_text(label, 9, MUTED, True), _text(audit.files[key])]],
                    colWidths=[150, WIDTH - 150],
                    splitInRow=1,
                )


def _page(canvas, doc):
    """Identify the order and page even when item tables span several sheets."""
    canvas.setFillColor(NAVY)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(42, 802, "NOVARA")
    canvas.setFont("Helvetica", 9)
    canvas.drawString(109, 802, "/   THREE-WAY MATCH")
    canvas.drawRightString(A4[0] - 42, 802, doc.timestamp)
    canvas.setStrokeColor("#C7D7DC")
    for y in (790, 44):
        canvas.line(42, y, A4[0] - 42, y)
    canvas.setFillColor(MUTED)
    canvas.drawString(42, 27, doc.title[:65])
    canvas.drawRightString(A4[0] - 42, 27, f"Page {doc.page}")


def write_report(order: Path, audit: ValidationAudit) -> Path:
    """Publish a complete PDF and remove any previous opposite result."""
    folder = order / "validation"
    folder.mkdir(parents=True, exist_ok=True)
    failed = bool(audit.failures)
    target = folder / (FAILURE if failed else SUCCESS)
    previous = folder / (SUCCESS if failed else FAILURE)
    timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    with NamedTemporaryFile(dir=folder, delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        doc = SimpleDocTemplate(
            str(staging),
            pagesize=A4,
            title=audit.order,
            leftMargin=36,
            rightMargin=36,
            topMargin=61,
            bottomMargin=50,
        )
        doc.timestamp = timestamp
        doc.build(list(_story(audit)), onFirstPage=_page, onLaterPages=_page)
        staging.replace(target)
        previous.unlink(missing_ok=True)
    finally:
        staging.unlink(missing_ok=True)
    return target
