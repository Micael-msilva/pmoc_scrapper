from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import Establishment, Signal


os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://pmoc:pmoc@localhost:5432/pmoc_engine")


@pytest.fixture(scope="session")
def event_loop() -> asyncio.AbstractEventLoop:
    """Create a session-scoped asyncio event loop for async tests."""

    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """Provide a shared async SQLite engine for unit and integration tests."""

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Provide an isolated async SQLite session for each test."""

    reviews_table = Base.metadata.tables["reviews"]
    fts_index = next(
        index for index in reviews_table.indexes if index.name == "idx_reviews_texto_fts"
    )
    reviews_table.indexes.remove(fts_index)
    try:
        async with db_engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
        async with session_factory() as session:
            yield session

        async with db_engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
    finally:
        reviews_table.indexes.add(fts_index)


@pytest.fixture()
def test_establishment() -> Establishment:
    """Return a valid establishment fixture for scoring and integration tests."""

    return Establishment(
        id=uuid4(),
        nome="Hotel Iguassu Grand",
        nome_normalizado="hotel iguassu grand",
        cnpj="12345678000190",
        cnae_principal="5510801",
        categoria="hotel",
        telefone="(45) 3521-0000",
        bairro="Vila Yolanda",
        cidade="Foz do Iguaçu",
        estado="PR",
        logradouro="Av. das Cataratas, 1000",
        google_place_id="PLACEID123",
        site=None,
        fonte_origem="google_maps",
    )


@pytest.fixture()
def test_signals(test_establishment: Establishment) -> list[Signal]:
    """Return a critical signal scenario that caps the score at 100."""

    establishment_id = test_establishment.id
    return [
        Signal(
            establishment_id=establishment_id,
            tipo="cnae_hospedagem",
            descricao="CNAE de hospedagem",
            valor="5510801",
            peso=20,
            fonte="cnae",
            confianca=0.95,
        ),
        Signal(
            establishment_id=establishment_id,
            tipo="review_climatizacao_negativa",
            descricao="Review com menção negativa à climatização",
            valor="mofo",
            peso=15,
            fonte="reviews",
            confianca=0.90,
        ),
        Signal(
            establishment_id=establishment_id,
            tipo="notificacao_visa_30d",
            descricao="Notificação VISA nos últimos 30 dias",
            valor="Notificação sanitária recente",
            peso=40,
            fonte="visa_foz",
            confianca=0.99,
        ),
        Signal(
            establishment_id=establishment_id,
            tipo="ausencia_evidencia_pmoc",
            descricao="Nenhuma menção pública a PMOC encontrada",
            valor="ausência de menção a PMOC",
            peso=30,
            fonte="mixed",
            confianca=0.80,
        ),
        Signal(
            establishment_id=establishment_id,
            tipo="regiao_turistica",
            descricao="Localizado em região turística",
            valor="vila yolanda",
            peso=10,
            fonte="config",
            confianca=0.80,
        ),
    ]