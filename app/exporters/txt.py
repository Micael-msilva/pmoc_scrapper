"""TXT exporter for ranked PMOC leads."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from unidecode import unidecode


class TxtExporter:
    """Write ranked leads to a human-readable TXT report."""

    def export(self, leads: list[dict[str, object]], output_path: Path) -> Path:
        """Render leads sorted by score descending to a TXT file."""

        ordered_leads = sorted(leads, key=lambda lead: int(lead.get("score", 0)), reverse=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self._render(ordered_leads), encoding="utf-8")
        return output_path

    def _render(self, leads: list[dict[str, object]]) -> str:
        header = self._render_header(leads)
        body = "\n\n".join(self._render_lead(lead) for lead in leads)
        return f"{header}\n\n{body}\n" if body else f"{header}\n"

    def _render_header(self, leads: list[dict[str, object]]) -> str:
        cidade = self._lead_city(leads)
        estado = self._lead_state(leads)
        versao = self._lead_version(leads)
        total_criticos = sum(1 for lead in leads if lead.get("nivel_risco") == "critico")
        total_altos = sum(1 for lead in leads if lead.get("nivel_risco") == "alto")
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S %Z")
        return "\n".join(
            [
                "========================================",
                "PMOC INTELLIGENCE ENGINE — LEADS",
                f"Gerado em: {generated_at}",
                f"Cidade: {cidade}/{estado}",
                f"Versão regras: {versao}",
                f"Total críticos: {total_criticos} | Total altos: {total_altos}",
                "========================================",
            ]
        )

    def _render_lead(self, lead: dict[str, object]) -> str:
        nivel = str(lead.get("nivel_risco", "")).lower()
        lines = [
            f"[{self._nivel_label(nivel)}] Score: {lead.get('score', 0)}",
            f"Nome: {lead.get('nome', '')}",
            f"CNPJ: {lead.get('cnpj') or '-'}",
            f"Telefone: {lead.get('telefone') or '-'}",
            f"Endereço: {self._format_address(lead)}",
            f"Categoria: {lead.get('categoria') or '-'}",
            "",
            "Motivos:",
        ]
        lines.extend(self._render_motivos(lead.get("motivos")))
        lines.append("")
        lines.append("----------------------------------------")
        return "\n".join(lines)

    def _nivel_label(self, nivel: str) -> str:
        labels = {"critico": "CRÍTICO", "alto": "ALTO", "moderado": "MODERADO", "baixo": "BAIXO"}
        return labels.get(nivel, nivel.upper())

    def _render_motivos(self, motivos: object) -> list[str]:
        if isinstance(motivos, dict):
            return [f"  (+{peso}) {self._motivo_label(tipo)}" for tipo, peso in motivos.items()]
        if isinstance(motivos, list):
            return [f"  {str(item)}" for item in motivos]
        return ["  Nenhum motivo informado"]

    def _motivo_label(self, tipo: object) -> str:
        labels = {
            "cnae_saude": "CNAE saúde",
            "cnae_hospedagem": "CNAE hospedagem",
            "cnae_educacao": "CNAE educação",
            "review_climatizacao_negativa": "Review climatização negativa",
            "notificacao_visa_30d": "Notificação VISA nos últimos 30 dias",
            "notificacao_visa_historica": "Notificação VISA histórica",
            "ausencia_evidencia_pmoc": "Ausência de evidência pública de PMOC",
            "regiao_turistica": "Região turística",
            "estabelecimento_grande": "Estabelecimento grande",
            "evidencia_pmoc_encontrada": "Evidência explícita de PMOC encontrada",
        }
        return labels.get(str(tipo), str(tipo))

    def _format_address(self, lead: dict[str, object]) -> str:
        logradouro = str(lead.get("logradouro") or "-")
        bairro = str(lead.get("bairro") or "-")
        return f"{logradouro} — {bairro}"

    def _lead_city(self, leads: list[dict[str, object]]) -> str:
        return str(leads[0].get("cidade") or "-") if leads else "-"

    def _lead_state(self, leads: list[dict[str, object]]) -> str:
        return str(leads[0].get("estado") or "-") if leads else "-"

    def _lead_version(self, leads: list[dict[str, object]]) -> str:
        return str(leads[0].get("versao_regras") or "-") if leads else "-"
