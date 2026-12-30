from datetime import datetime

from src.services.documents_validator import Comparison, ValidationAudit


def _checks(checks: dict[str, Comparison]) -> str:
    return ", ".join(
        f"{name} ({'falha' if check.reason else 'OK'})"
        for name, check in checks.items()
    )


def execution_summary(
    audits: list[ValidationAudit], started: datetime, error: str = ""
) -> tuple[str, str]:
    """Summarize one execution without reading reports from previous runs."""
    finished = datetime.now().astimezone()
    total = len(audits)
    failed = sum(bool(audit.failures) for audit in audits)
    if not total:
        status = "Erro na execução" if error else "Nenhum pedido para validar"
    elif failed == total:
        status = "Todos os pedidos falharam"
    elif failed:
        status = "Falha parcial"
    elif error:
        status = "Erro na execução"
    else:
        status = "Todos os pedidos aprovados"

    subject = f"[P2P] {status} | {total - failed} de {total} aprovados"
    lines = [
        f"Resumo executivo — {status}",
        f"Início: {started:%d/%m/%Y %H:%M:%S %z}",
        f"Fim: {finished:%d/%m/%Y %H:%M:%S %z}",
        f"Duração: {(finished - started).total_seconds():.1f} s",
        f"Pedidos: {total} | Aprovados: {total - failed} | Falhas: {failed}",
    ]
    if error:
        lines.append(f"Erro na execução: {error}")
    if not audits:
        lines.append("Nenhum pedido foi validado.")
    for audit in sorted(audits, key=lambda item: item.order):
        result = "FALHA" if audit.failures else "APROVADO"
        lines.extend(["", f"{result} — {audit.order}"])
        lines.append("Documentos: " + (", ".join(audit.files.values()) or "nenhum"))
        if audit.references:
            lines.append("Referências: " + _checks(audit.references))
        for sku, checks in audit.items.items():
            lines.append(f"SKU {sku}: {_checks(checks)}")
        if not audit.references and not audit.items:
            lines.append("Sem comparações registradas.")
        lines.extend(f"  • Erro: {failure}" for failure in audit.failures)
    return subject, "\n".join(lines)
