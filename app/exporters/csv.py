"""CSV exporter for ranked PMOC leads."""

from __future__ import annotations

import csv
from pathlib import Path


class CsvExporter:
    """Write ranked leads to CSV for CRM ingestion."""

    columns = [
        "id",
        "nome",
        "cnpj",
        "telefone",
        "categoria",
        "logradouro",
        "bairro",
        "cidade",
        "score",
        "nivel_risco",
        "motivos",
        "versao_regras",
        "exportado_em",
    ]

    def export(self, leads: list[dict[str, object]], output_path: Path) -> Path:
        """Write a CSV file with a fixed schema."""

        ordered_leads = sorted(leads, key=lambda lead: int(lead.get("score", 0)), reverse=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=self.columns)
            writer.writeheader()
            for lead in ordered_leads:
                writer.writerow(self._row(lead))
        return output_path

    def _row(self, lead: dict[str, object]) -> dict[str, object]:
        return {column: self._value(lead, column) for column in self.columns}

    def _value(self, lead: dict[str, object], column: str) -> object:
        if column == "motivos":
            return self._format_motivos(lead.get("motivos"))
        return lead.get(column, "")

    def _format_motivos(self, motivos: object) -> str:
        if isinstance(motivos, dict):
            return " | ".join(f"{tipo}:{peso}" for tipo, peso in motivos.items())
        if isinstance(motivos, list):
            return " | ".join(str(item) for item in motivos)
        return ""
