from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment, OfficialMention, Review, Score, Signal
from app.normalizers.pipeline import normalize_establishment
from app.scheduler.jobs import run_pipeline_job


@pytest.mark.asyncio
async def test_full_pipeline_generates_txt_and_persists_records(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    raw_record = {
        "nome": "Hotel Iguassu Grand",
        "cnpj": "12.345.678/0001-90",
        "categoria": "hotel",
        "telefone": "(45) 3521-0000",
        "cidade": "Foz do Iguaçu",
        "estado": "PR",
        "bairro": "Vila Yolanda",
        "logradouro": "Av. das Cataratas, 1000",
        "google_place_id": "PLACEID123",
        "fonte_origem": "google_maps",
        "cnae_principal": "5510801",
        "reviews": [{"texto": "Ar condicionado com mofo e muito calor", "nota": 1.0, "autor": "Ana"}],
    }

    async def fake_run_collection(session: AsyncSession) -> dict[str, int | list[str]]:
        establishment = await normalize_establishment(session, raw_record)
        session.add(
            Review(
                establishment_id=establishment.id,
                fonte="google_maps",
                nota=1.0,
                texto="Ar condicionado com mofo e muito calor",
                autor="Ana",
                raw_data={"texto": "Ar condicionado com mofo e muito calor"},
            )
        )
        session.add(
            OfficialMention(
                establishment_id=establishment.id,
                fonte="visa_foz",
                tipo="notificacao",
                texto="Notificação sanitária recente",
                url_referencia="https://example.org/visa",
                data_publicacao=date.today(),
                raw_data={"texto": "Notificação sanitária recente"},
            )
        )
        await session.commit()
        return {
            "total_collected": 1,
            "total_new": 1,
            "total_updated": 0,
            "errors": 0,
            "establishment_ids": [str(establishment.id)],
        }

    @asynccontextmanager
    async def fake_get_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("app.scheduler.jobs.run_collection", fake_run_collection)
    monkeypatch.setattr("app.scheduler.jobs.get_session", fake_get_session)

    stats = await run_pipeline_job()

    assert stats["total_collected"] == 1
    assert stats["total_signals"] >= 4
    assert stats["total_scores"] == 1
    assert stats["total_exports"] == 1

    result = await db_session.execute(select(Establishment))
    establishments = result.scalars().all()
    assert len(establishments) == 1

    result = await db_session.execute(select(Review))
    assert len(result.scalars().all()) == 1

    result = await db_session.execute(select(OfficialMention))
    assert len(result.scalars().all()) == 1

    result = await db_session.execute(select(Signal))
    signals = result.scalars().all()
    assert any(signal.tipo == "notificacao_visa_30d" for signal in signals)

    result = await db_session.execute(select(Score))
    scores = result.scalars().all()
    assert len(scores) == 1
    assert scores[0].score == 100
    assert scores[0].nivel_risco == "critico"

    output_files = list((tmp_path / "outputs").glob("*.txt"))
    assert len(output_files) == 1
    content = output_files[0].read_text(encoding="utf-8")
    assert "Hotel Iguassu Grand" in content
    assert "[CRÍTICO] Score: 100" in content
    assert "Notificação VISA nos últimos 30 dias" in content