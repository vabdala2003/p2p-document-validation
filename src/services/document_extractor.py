import csv
from contextlib import closing
from functools import cache
from pathlib import Path
from threading import Lock

import numpy as np
import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader

from src.exceptions import ProcessorError
from src.integrations.llm_client import extract_document
from src.models.documents import DocumentKind
from src.services.image_preprocessing import load_bgr, prepare_for_ocr

# Serialize PDFium and the shared OCR engine across order processing threads.
_ocr_lock = Lock()


@cache
def _get_ocr_engine():
    """Load the CPU OCR engine on first use and reuse it for subsequent pages."""
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr

    return ONNXPaddleOcr(use_gpu=False, use_angle_cls=True)


def _row_slope(centers: np.ndarray, height: float) -> float:
    """Estimate text tilt from the densest group of slopes between nearby boxes."""
    span = np.ptp(centers[:, 0])
    if span < 4 * height:
        return 0.0
    slopes = []
    for i, (x, y) in enumerate(centers):
        dx, dy = (centers[i + 1 :] - (x, y)).T
        mask = (abs(dx) > span / 3) & (abs(dy) <= 0.22 * abs(dx))
        slopes.extend(dy[mask] / dx[mask])
    if len(slopes) < 3:
        return 0.0

    # The densest interval tolerates small differences in box heights.
    values = np.sort(slopes)
    ends = np.searchsorted(values, values + height / span, side="right")
    start = int(np.argmax(ends - np.arange(len(values))))
    cluster = values[start : ends[start]]
    return float(np.median(cluster)) if len(cluster) >= 3 else 0.0


def _format_ocr_rows(detections: list) -> str:
    """Correct for text tilt and group detections into rows with tab-separated cells."""
    if not detections:
        return ""
    boxes = np.asarray([box for box, _ in detections], dtype=float)
    centers = boxes.mean(axis=1)
    height = max(1.0, float(np.median(np.ptp(boxes[:, :, 1], axis=1))))
    slope = _row_slope(centers, height)
    baseline = centers[:, 1] - slope * centers[:, 0]
    rows: list[list[int]] = []
    for index in np.argsort(baseline).tolist():
        if not rows or baseline[index] - baseline[rows[-1][0]] > 0.65 * height:
            rows.append([])
        rows[-1].append(index)

    lines = []
    for row in rows:
        row.sort(key=lambda i: centers[i, 0])
        lines.append("\t".join(detections[i][1][0] for i in row))
    return "\n".join(lines)


def _recognize(image: np.ndarray) -> str:
    """Prepare a BGR image for OCR and reconstruct text rows from detected boxes."""
    results = _get_ocr_engine().ocr(prepare_for_ocr(image))
    return "\n".join(_format_ocr_rows(page) for page in results)


def _ocr_pdf(document_path: Path) -> str:
    """Render each PDF page for OCR and combine the recognized text in page order."""
    pages = []
    with closing(pdfium.PdfDocument(document_path)) as pdf:
        for index in range(len(pdf)):
            with closing(pdf[index]) as page, closing(page.render(scale=3)) as bitmap:
                pages.append(_recognize(bitmap.to_numpy().copy()))
    return "\n\n".join(pages)


class DocumentExtractor:
    def extract_document(
        self, document_kind: DocumentKind, document_path: Path
    ) -> dict:
        """Read the source file and return structured fields for the requested document
        type.
        """
        document_content = self._read_document_content(document_path)
        document_json = self._parse_document_with_ai(document_kind, document_content)
        return document_json

    def _read_document_content(self, document_path: Path) -> str:
        """Select a reader by file extension and reject unsupported formats."""
        document_extension = document_path.suffix.lower()

        if document_extension == ".txt":
            return document_path.read_text(encoding="utf-8")

        if document_extension == ".csv":
            return self._read_csv(document_path)

        if document_extension == ".xlsx":
            return self._read_xlsx(document_path)

        if document_extension == ".pdf":
            return self._read_pdf(document_path)

        if document_extension == ".docx":
            return self._read_docx(document_path)

        if document_extension in [".jpg", ".jpeg", ".png"]:
            return self._read_with_ocr(document_path)

        raise ProcessorError(f"Unsupported document format: {document_extension}")

    @staticmethod
    def _read_xlsx(document_path: Path) -> str:
        """Export nonempty sheets with titles and tabs that preserve empty cell
        positions.
        """
        sheets = []
        workbook = load_workbook(document_path, read_only=True, data_only=True)
        with closing(workbook):
            for sheet in workbook.worksheets:
                rows = []
                for row in sheet.iter_rows(values_only=True):
                    if any(value is not None for value in row):
                        rows.append("\t".join("" if v is None else str(v) for v in row))
                if rows:
                    sheets.append("\n".join([f"[{sheet.title}]", *rows]))
        return "\n\n".join(sheets)

    @staticmethod
    def _read_csv(document_path: Path) -> str:
        """Detect comma, semicolon or tab delimiters and fall back to the Excel CSV
        dialect.
        """
        with document_path.open(encoding="utf-8-sig", newline="") as file:
            try:
                dialect = csv.Sniffer().sniff(file.read(8192), delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            file.seek(0)
            return "\n".join("\t".join(row) for row in csv.reader(file, dialect))

    @staticmethod
    def _read_pdf(document_path: Path) -> str:
        """Read embedded text and use OCR only if the entire PDF has no readable text."""
        with PdfReader(document_path) as reader:
            pages = [page.extract_text() for page in reader.pages]
        content = "\n\n".join(pages)
        if content.strip():
            return content
        return DocumentExtractor._read_with_ocr(document_path)

    @staticmethod
    def _read_docx(document_path: Path) -> str:
        """Preserve paragraph and table order, separating cells with tabs."""
        lines = []
        for block in Document(document_path).iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    lines.append("\t".join(cell.text for cell in row.cells))
            else:
                lines.append(block.text)
        return "\n".join(lines)

    @staticmethod
    def _read_with_ocr(document_path: Path) -> str:
        """Serialize access to OCR and raise ProcessorError on failure or blank output."""
        try:
            with _ocr_lock:
                if document_path.suffix.lower() == ".pdf":
                    content = _ocr_pdf(document_path)
                else:
                    with Image.open(document_path) as image:
                        content = _recognize(load_bgr(image))
        except Exception as exc:
            raise ProcessorError(f"ONNXOCR failed for {document_path}: {exc}") from exc
        if not content.strip():
            raise ProcessorError(f"No text found in {document_path} after OCR.")
        return content

    def _parse_document_with_ai(
        self, document_kind: DocumentKind, document_content: str
    ) -> dict:
        """Send the extracted text to the model using the requested document schema."""
        return extract_document(document_content, document_kind)
