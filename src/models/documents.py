from pathlib import Path
from typing import Literal, TypedDict

DocumentKind = Literal["goods_receipt_note", "purchase_order", "supplier_invoice"]


class OrderDocuments(TypedDict):
    goods_receipt_note: Path
    purchase_order: Path
    supplier_invoice: Path
