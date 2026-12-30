from pathlib import Path
from unittest.mock import patch

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter

from src.exceptions import ProcessorError
from src.services.document_extractor import DocumentExtractor
from src.services.image_preprocessing import _skew_angle, load_bgr, prepare_for_ocr


@pytest.mark.parametrize("angle", [-7, 0, 5])
def test_deskew_low_contrast(angle, tmp_path):
    """Check that deskewing restores contrast and keeps tilted digits readable."""
    image = Image.new("RGB", (800, 350), "#eeeeee")
    draw = ImageDraw.Draw(image)
    for y in range(40, 300, 60):
        draw.text(
            (40, y),
            "INVOICE 12345 TOTAL 150.00",
            font=ImageFont.load_default(size=36),
            fill="#9999aa",
        )
    tilted = image.rotate(angle, expand=True, fillcolor="#eeeeee")
    result = prepare_for_ocr(load_bgr(tilted))
    assert result.min() == 0
    assert result.max() == 255
    assert abs(_skew_angle(result[:, :, 0])) < 0.5
    assert result.shape[1] >= tilted.width
    path = tmp_path / "invoice.png"
    tilted.save(path)
    assert "12345" in DocumentExtractor()._read_document_content(path)


def test_transparent_image_with_exif():
    """Verify that EXIF rotation is applied and transparent pixels become white."""
    image = Image.new("RGBA", (20, 30), (0, 0, 0, 0))
    image.getexif()[274] = 6
    result = load_bgr(image)
    assert result.shape == (20, 30, 3)
    assert (result == 255).all()


def test_read_xlsx(tmp_path):
    """Check that sheet titles, row boundaries and empty cells survive extraction."""
    path = tmp_path / "order.XLSX"
    workbook = Workbook()
    items = workbook.active
    items.title = "Itens"
    items.append(["SKU", "Descrição", "Quantidade"])
    items.append(["0012", None, 0])
    workbook.create_sheet("Vazia")
    workbook.create_sheet("Resumo").append(["Total", 12.5])
    workbook.save(path)
    workbook.close()

    assert DocumentExtractor()._read_document_content(path) == (
        "[Itens]\nSKU\tDescrição\tQuantidade\n0012\t\t0\n\n[Resumo]\nTotal\t12.5"
    )


def test_read_sample_pdfs():
    """Require nonblank text from every sample PDF."""
    samples = list((Path(__file__).parents[1] / "example_data").rglob("*.pdf"))
    assert samples
    for path in samples:
        assert DocumentExtractor()._read_document_content(path).strip()


@pytest.mark.parametrize(
    "filename,items",
    [
        (
            "purchase_order_20261102.jpg",
            [
                ("POL-5100", "150", "42.00", "6,300.00"),
                ("CHN-2200", "90", "88.00", "7,920.00"),
                ("JKT-7100", "30", "140.00", "4,200.00"),
            ],
        ),
        (
            "purchase_order_20261105.jpg",
            [
                ("SHR-1200", "100", "58.00", "5,800.00"),
                ("TRS-5150", "60", "112.00", "6,720.00"),
                ("VST-8800", "40", "126.00", "5,040.00"),
            ],
        ),
        (
            "supplier_invoice_1_45520.jpg",
            [
                ("POL-5100", "150", "42.00", "6,300.00"),
                ("CHN-2200", "90", "88.00", "7,920.00"),
                ("JKT-7100", "30", "140.00", "4,200.00"),
            ],
        ),
        (
            "supplier_invoice_2_45525.jpg",
            [
                ("SHR-1200", "100", "58.00", "5,800.00"),
                ("TRS-5150", "60", "112.00", "6,720.00"),
                ("VST-8800", "40", "130.00", "5,200.00"),
            ],
        ),
        (
            "supplier_invoice_1_88101.jpg",
            [
                ("TSH-1001", "200", "28.00", "5,600.00"),
                ("JNS-2040", "80", "74.00", "5,920.00"),
                ("HDY-3300", "40", "92.00", "3,680.00"),
            ],
        ),
        (
            "supplier_invoice_2_88104.jpg",
            [
                ("TSH-1050", "180", "31.00", "5,580.00"),
                ("JNS-2080", "70", "78.00", "5,460.00"),
                ("SWT-3600", "55", "86.00", "4,730.00"),
            ],
        ),
        (
            "supplier_invoice_30210.jpg",
            [
                ("BLS-3010", "120", "64.00", "7,680.00"),
                ("SKT-4400", "70", "99.00", "6,930.00"),
                ("CRS-8200", "50", "110.00", "5,500.00"),
            ],
        ),
    ],
)
def test_ocr_table_rows(filename, items):
    """Verify that OCR preserves table headers and associates each SKU with its values."""
    path = next((Path(__file__).parents[1] / "example_data").rglob(filename))
    lines = DocumentExtractor()._read_document_content(path).splitlines()
    header = "SKU\tDescription\tQty\tUnit price\tLine total"
    assert header in lines, lines
    start = lines.index(header) + 1
    for line, expected in zip(lines[start : start + 3], items, strict=True):
        sku, description, qty, price, total = line.split("\t")
        assert description.strip()
        assert (sku, qty, price, total) == expected


def test_sample_orders():
    """Check sample order identifiers and the expected number of columns per row."""
    samples = Path(__file__).parents[1] / "example_data"
    extractor = DocumentExtractor()
    csv_path = next(samples.rglob("purchase_order_20261103.csv"))
    rows = extractor._read_document_content(csv_path).splitlines()
    assert len(rows) == 4
    assert all(len(row.split("\t")) == 15 for row in rows)
    assert "PO-2026-1103" in rows[1]


def test_scanned_pdf(tmp_path):
    """Verify that OCR recovers digits from an image-only PDF."""
    path = tmp_path / "scan.pdf"
    image = Image.new("RGB", (700, 160), "white")
    ImageDraw.Draw(image).text(
        (30, 30), "INVOICE 12345", font=ImageFont.load_default(size=65), fill="black"
    )
    image.save(path, resolution=200)
    assert "12345" in DocumentExtractor()._read_pdf(path)


def test_pdf_without_text(tmp_path):
    """Require a processing error when OCR also finds no text in a PDF."""
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(path)
    with pytest.raises(ProcessorError, match="after OCR"):
        DocumentExtractor()._read_document_content(path)


def test_ocr_unavailable(tmp_path):
    """Check that OCR engine failures surface as processing errors."""
    path = tmp_path / "invoice.jpg"
    Image.new("RGB", (100, 100)).save(path)
    with patch("src.services.document_extractor._get_ocr_engine", side_effect=OSError):
        with pytest.raises(ProcessorError, match="ONNXOCR failed"):
            DocumentExtractor()._read_document_content(path)


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_csv(tmp_path, delimiter):
    """Verify that quoted delimiters stay inside cells when CSV rows become tabular
    text.
    """
    path = tmp_path / "order.CSV"
    path.write_text(
        f'Item{delimiter}Preço\n"Blusa{delimiter} azul"{delimiter}19.90',
        encoding="utf-8-sig",
    )
    content = DocumentExtractor()._read_document_content(path)
    assert content == f"Item\tPreço\nBlusa{delimiter} azul\t19.90"


def test_docx_preserves_block_order(tmp_path):
    """Keep paragraphs and table rows in their original Word document order."""
    path = tmp_path / "order.DOCX"
    document = Document()
    document.add_paragraph("Pedido")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Camisa"
    table.cell(0, 1).text = "3"
    document.add_paragraph("Total")
    document.save(path)
    assert (
        DocumentExtractor()._read_document_content(path) == "Pedido\nCamisa\t3\nTotal"
    )


def test_read_txt(tmp_path):
    """Verify that UTF-8 text retains accented characters."""
    path = tmp_path / "order.txt"
    path.write_text("Descrição", encoding="utf-8")
    assert DocumentExtractor()._read_document_content(path) == "Descrição"
