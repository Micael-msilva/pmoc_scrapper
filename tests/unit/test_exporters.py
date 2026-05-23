from __future__ import annotations

from pathlib import Path
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.exporters.csv import CsvExporter
from app.exporters.pipeline import run_export
from app.exporters.txt import TxtExporter


def _lead(score: int, nivel_risco: str, nome: str) -> dict[str, object]:
    return {
        "id": str(uuid4()),
        "score_id": str(uuid4()),
        "nome": nome,
        "cnpj": "12.345.678/0001-90",
        "telefone": "(45) 99999-0000",
        "categoria": "hotel",
        "logradouro": "Av. das Cataratas, 1000",
        "bairro": "Vila Yolanda",
        "cidade": "Foz do Iguaçu",
        "estado": "PR",
        "score": score,
        "nivel_risco": nivel_risco,
        "motivos": {"notificacao_visa_30d": 40, "cnae_hospedagem": 20},
        "versao_regras": "v1.0.0",
        "exportado_em": "2025-06-15T08:00:00Z",
    }


def test_txt_export_orders_by_score_and_formats_content(tmp_path: Path) -> None:
    exporter = TxtExporter()
    output_path = tmp_path / "leads.txt"
    exporter.export([_lead(70, "alto", "Clínica Alpha"), _lead(97, "critico", "Hotel Iguassu Grand")], output_path)

    content = output_path.read_text(encoding="utf-8")
    assert content.index("Hotel Iguassu Grand") < content.index("Clínica Alpha")
    assert "PMOC INTELLIGENCE ENGINE — LEADS" in content
    assert "Total críticos: 1 | Total altos: 1" in content
    assert content.count("----------------------------------------") == 2
    assert "[CRÍTICO] Score: 97" in content


def test_csv_export_writes_expected_columns(tmp_path: Path) -> None:
    exporter = CsvExporter()
    output_path = tmp_path / "leads.csv"
    exporter.export([_lead(97, "critico", "Hotel Iguassu Grand")], output_path)

    content = output_path.read_text(encoding="utf-8")
    assert "id,nome,cnpj,telefone,categoria,logradouro,bairro,cidade,score,nivel_risco,motivos,versao_regras,exportado_em" in content
    assert "notificacao_visa_30d:40 | cnae_hospedagem:20" in content


@pytest.mark.asyncio
async def test_run_export_records_exports_and_returns_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    leads = [_lead(97, "critico", "Hotel Iguassu Grand")]

    async def fake_get_ranked_leads(session, cidade, nivel_minimo="alto", limit=100):
        return leads

    class FakeSession:
        def __init__(self) -> None:
            self.added = []
            self.committed = 0

        def add(self, item):
            self.added.append(item)

        async def commit(self) -> None:
            self.committed += 1

    monkeypatch.setattr("app.exporters.pipeline.get_ranked_leads", fake_get_ranked_leads)
    monkeypatch.setattr("app.exporters.pipeline.get_settings", lambda: SimpleNamespace(TARGET_CITY="Foz do Iguaçu"))
    monkeypatch.chdir(tmp_path)

    result = await run_export(FakeSession(), formato="txt")

    assert result.name.startswith("leads_foz_do_iguacu_")
    assert re.match(r"^leads_foz_do_iguacu_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.txt$", result.name)
    assert result.suffix == ".txt"
    assert result.exists()
