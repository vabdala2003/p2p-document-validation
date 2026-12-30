from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate

from src.services.documents_validator import ValidationAudit

SUCCESS = "validation_successful.pdf"
FAILURE = "validation_failed.pdf"


def is_validation_report(name: str) -> bool:
    """Recognize current and legacy report names inside validation folders."""
    return name in (SUCCESS, FAILURE) or (
        name.startswith("p2p_validation_report_") and name.lower().endswith(".pdf")
    )


def _paragraph(text: str, size: int = 10, color: str = "#243951") -> Paragraph:
    """Keep extracted values and exception text separate from PDF markup."""
    style = ParagraphStyle(
        "entry",
        fontName="Helvetica-Bold" if size > 10 else "Helvetica",
        fontSize=size,
        leading=size + 5,
        textColor=color,
        spaceAfter=7,
    )
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def write_report(order: Path, audit: ValidationAudit) -> Path:
    """Publish a complete PDF and remove any previous opposite result."""
    folder = order / "validation"
    folder.mkdir(parents=True, exist_ok=True)
    failed = bool(audit.failures)
    target = folder / (FAILURE if failed else SUCCESS)
    previous = folder / (SUCCESS if failed else FAILURE)
    timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    story = [
        _paragraph(f"NOVARA   /   THREE-WAY MATCH     {timestamp}"),
        _paragraph(audit.order, 22),
        (
            _paragraph(f"Failed   /   {len(audit.failures)} issue(s)", 15, "#A32828")
            if failed
            else _paragraph("Successful   /   All checks passed", 15, "#006951")
        ),
        _paragraph(
            "PO = Purchase order | GRN = Goods receipt note | SI = Supplier invoice"
        ),
    ]
    if failed:
        story.append(_paragraph("Issues requiring review", 13))
        for number, message in enumerate(audit.failures, 1):
            story.append(_paragraph(f"{number}. {message}", color="#932B24"))
    story.append(_paragraph("Documents and validation steps", 13))
    story.extend(_paragraph(step) for step in audit.steps)
    with NamedTemporaryFile(dir=folder, delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        SimpleDocTemplate(
            str(staging),
            pagesize=A4,
            title=audit.order,
            leftMargin=40,
            rightMargin=40,
            topMargin=40,
            bottomMargin=40,
        ).build(story)
        staging.replace(target)
        previous.unlink(missing_ok=True)
    finally:
        staging.unlink(missing_ok=True)
    return target
