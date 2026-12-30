"""Schemas de extração da Novara. Requer Python 3.10+ e Pydantic 2.

Todas as chaves são obrigatórias. Use None para conteúdo ausente ou ambíguo.
Cada modelo descreve um único documento e preserva as divergências de origem.
"""

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Header(_StrictModel):
    purchase_order_id: str | None = Field(
        description="Código completo PO do cabeçalho ou da referência Purchase order."
    )
    supplier_id: str | None = Field(
        description="Código SUP do fornecedor. Preserve os zeros."
    )
    supplier_name: str | None = Field(
        description="Razão social indicada em Supplier ou From / Supplier."
    )
    supplier_location: str | None = Field(
        description="Localidade do fornecedor, se impressa."
    )
    buyer: str | None = Field(
        description="Nome da organização em Buyer, Bill to ou Receiving warehouse, sem o endereço."
    )


class _Item(_StrictModel):
    sku: str | None = Field(description="Código SKU da linha. Preserve hífens e zeros.")
    description: str | None = Field(
        description="Descrição do produto na mesma linha do SKU."
    )


class _PricedItem(_Item):
    unit_price: str | None = Field(
        description="Unit price impresso, com todos os separadores originais."
    )
    line_total: str | None = Field(
        description="Line total impresso, sem recalcular quantidade × preço."
    )


class PurchaseOrderItem(_PricedItem):
    line_item_id: str | None = Field(
        description="Identificador literal da linha do documento. Use null se não existir. Não numere as linhas."
    )
    ordered_quantity: int | None = Field(
        description="Quantidade pedida em Qty ou ordered_quantity."
    )


class PurchaseOrder(_Header):
    """Pedido de compra emitido pelo comprador. Uma instância por pedido."""

    order_date: str | None = Field(description="Order date, no formato de origem.")
    expected_delivery_date: str | None = Field(
        description="Expected delivery, no formato de origem."
    )
    payment_terms: str | None = Field(description="Condição de pagamento do pedido.")
    currency: str | None = Field(
        description="Código da moeda em Currency ou Order total."
    )
    items: list[PurchaseOrderItem] | None = Field(
        description="Uma entrada por linha de produto na ordem original. Exclua o total. Use null se ilegível."
    )
    order_total: str | None = Field(
        description="Order total impresso. Copie uma vez se repetido no CSV. Mantenha a pontuação."
    )
    warehouse_id: str | None = Field(
        description="Código WH do destino nas instruções, se estiver explícito."
    )
    delivery_instructions: str | None = Field(
        description="Texto integral das instruções de entrega."
    )
    approved_by: str | None = Field(
        description="Nome indicado em Approved by, sem o cargo."
    )


class SupplierInvoiceItem(_PricedItem):
    invoiced_quantity: int | None = Field(
        description="Qty cobrada nesta linha da fatura."
    )


class SupplierInvoice(_Header):
    """Fatura emitida pelo fornecedor. Extraia somente os valores desta fatura."""

    invoice_id: str | None = Field(
        description="Identificador completo INV do cabeçalho da fatura."
    )
    customer_id: str | None = Field(description="Código Customer na seção Bill to.")
    invoice_date: str | None = Field(description="Invoice date no formato de origem.")
    due_date: str | None = Field(
        description="Due date impresso. Não calcule a partir do prazo."
    )
    payment_terms: str | None = Field(description="Condição de pagamento da fatura.")
    currency: str | None = Field(
        description="Código da moeda em Currency ou Total due."
    )
    items: list[SupplierInvoiceItem] | None = Field(
        description="Uma entrada por produto faturado. Preserve repetições e ordem. Exclua subtotal e total."
    )
    subtotal: str | None = Field(
        description="Subtotal impresso com seus separadores originais."
    )
    total_due: str | None = Field(
        description="Total due impresso com seus separadores originais."
    )
    payment_reference: str | None = Field(
        description="Valor em Payment reference. Leia separadamente mesmo que se pareça com o invoice_id."
    )


class GoodsReceiptItem(_Item):
    ordered_quantity: int | None = Field(
        description="Coluna Ordered do recebimento, lida nesta linha."
    )
    received_quantity: int | None = Field(
        description="Coluna Received, antes da inspeção de qualidade."
    )
    accepted_quantity: int | None = Field(
        description="Coluna Accepted, unidades aceitas após inspeção."
    )
    rejected_quantity: int | None = Field(
        description="Coluna Rejected. Zero explícito é 0. Ausência é null."
    )


class GoodsReceiptNote(_Header):
    """Comprovante de recebimento físico e inspeção de mercadorias."""

    goods_receipt_note_id: str | None = Field(
        description="Identificador GRN completo do cabeçalho."
    )
    invoice_id: str | None = Field(
        description="Referência INV do campo Supplier invoice."
    )
    warehouse_id: str | None = Field(
        description="Código WH na seção Receiving warehouse."
    )
    receipt_date: str | None = Field(description="Receipt date no formato de origem.")
    items: list[GoodsReceiptItem] | None = Field(
        description="Uma entrada por linha de SKU na ordem original. Exclua Total units e as notas."
    )
    total_ordered_quantity: int | None = Field(
        description="Total units, coluna Ordered, sem recalcular."
    )
    total_received_quantity: int | None = Field(
        description="Total units, coluna Received, sem recalcular."
    )
    total_accepted_quantity: int | None = Field(
        description="Total units, coluna Accepted, sem recalcular."
    )
    total_rejected_quantity: int | None = Field(
        description="Total units, coluna Rejected, inclusive zero."
    )
    receiving_notes: str | None = Field(
        description="Todo o texto de Receiving notes, inclusive SKUs e ocorrências."
    )
    received_by: str | None = Field(
        description="Nome indicado em Received by, sem o cargo."
    )


DOCUMENT_SCHEMAS = {
    "purchase_order": PurchaseOrder,
    "supplier_invoice": SupplierInvoice,
    "goods_receipt_note": GoodsReceiptNote,
}

_ALIASES = {
    "po": "purchase_order",
    "pedido": "purchase_order",
    "invoice": "supplier_invoice",
    "fatura": "supplier_invoice",
    "grn": "goods_receipt_note",
    "recebimento": "goods_receipt_note",
}


def get_schema(document_type: str) -> type[BaseModel]:
    """Resolve a document name or alias to its schema and reject unknown types."""
    key = document_type.strip().lower()
    try:
        return DOCUMENT_SCHEMAS[_ALIASES.get(key, key)]
    except KeyError:
        raise ValueError(
            f"Tipo inválido. Use uma destas opções: {list(DOCUMENT_SCHEMAS)}"
        ) from None
