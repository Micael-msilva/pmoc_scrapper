"""Signal detection functions for establishments, reviews, and official mentions."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.db.models import Establishment, OfficialMention, Review, Signal
from app.signals.catalog import SIGNAL_CATALOG

_CLIMATIZATION_KEYWORDS = (
    "mofo",
    "abafado",
    "cheiro ruim",
    "cheiro",
    "calor",
    "ar condicionado",
    "ar ruim",
    "fedorento",
)
_REGION_KEYWORDS = {"centro", "vila a", "porto meira", "cataratas", "vila yolanda"}


def detect_cnae_saude(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect healthcare-related CNAEs."""

    cnae = establishment.cnae_principal or ""
    if cnae.startswith(("86", "87")):
        return _build_signal(establishment.id, "cnae_saude", cnae, "CNAE da área da saúde", "cnae", 0.95)
    return None


def detect_cnae_hospedagem(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect hospitality-related CNAEs."""

    cnae = establishment.cnae_principal or ""
    if cnae.startswith(("5510", "5590")):
        return _build_signal(establishment.id, "cnae_hospedagem", cnae, "CNAE de hospedagem", "cnae", 0.95)
    return None


def detect_cnae_educacao(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect education-related CNAEs."""

    cnae = establishment.cnae_principal or ""
    if cnae.startswith("85"):
        return _build_signal(establishment.id, "cnae_educacao", cnae, "CNAE da área da educação", "cnae", 0.95)
    return None


def detect_review_climatizacao(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect negative climatization mentions in reviews."""

    for review in reviews:
        text_value = (review.texto or "").lower()
        for keyword in _CLIMATIZATION_KEYWORDS:
            if keyword in text_value:
                return _build_signal(
                    establishment.id,
                    "review_climatizacao_negativa",
                    keyword,
                    f"Review com menção negativa à climatização: {keyword}",
                    "reviews",
                    0.9,
                )
    return None


def detect_notificacao_visa_30d(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect official mentions in the last 30 days."""

    cutoff = date.today() - timedelta(days=30)
    for mention in mentions:
        if mention.data_publicacao and mention.data_publicacao >= cutoff:
            return _build_signal(
                establishment.id,
                "notificacao_visa_30d",
                mention.texto or mention.tipo,
                "Notificação VISA nos últimos 30 dias",
                mention.fonte,
                0.99,
            )
    return None


def detect_notificacao_visa_historica(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect official mentions older than 30 days."""

    cutoff = date.today() - timedelta(days=30)
    for mention in mentions:
        if mention.data_publicacao and mention.data_publicacao < cutoff:
            return _build_signal(
                establishment.id,
                "notificacao_visa_historica",
                mention.texto or mention.tipo,
                "Notificação VISA histórica",
                mention.fonte,
                0.9,
            )
    return None


def detect_ausencia_pmoc(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect absence of public evidence mentioning PMOC."""

    if _contains_pmoc(establishment.site):
        return None
    for review in reviews:
        if _contains_pmoc(review.texto):
            return None
    for mention in mentions:
        if _contains_pmoc(mention.texto):
            return None
    return _build_signal(
        establishment.id,
        "ausencia_evidencia_pmoc",
        "ausência de menção a PMOC",
        "Nenhuma menção pública a PMOC encontrada",
        "mixed",
        0.8,
    )


def detect_regiao_turistica(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect establishments located in strategic tourist areas."""

    bairro = (establishment.bairro or "").lower().strip()
    if bairro in _REGION_KEYWORDS:
        return _build_signal(establishment.id, "regiao_turistica", bairro, "Localizado em região turística", "config", 0.8)
    return None


def detect_estabelecimento_grande(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect establishments with more than 50 reviews or large-structure wording."""

    if len(reviews) > 50:
        return _build_signal(
            establishment.id,
            "estabelecimento_grande",
            str(len(reviews)),
            "Estabelecimento com mais de 50 reviews",
            "reviews",
            0.85,
        )
    if _contains_large_structure_keywords(reviews, mentions):
        return _build_signal(
            establishment.id,
            "estabelecimento_grande",
            "andares/unidades",
            "Menção a estrutura grande",
            "mixed",
            0.7,
        )
    return None


def detect_evidencia_pmoc_encontrada(establishment: Establishment, reviews: list[Review], mentions: list[OfficialMention]) -> Signal | None:
    """Detect explicit PMOC evidence in the public data."""

    if _contains_pmoc(establishment.site):
        return _build_signal(establishment.id, "evidencia_pmoc_encontrada", establishment.site or "", "PMOC encontrado no site", "site", 1.0)
    for review in reviews:
        if _contains_pmoc(review.texto):
            return _build_signal(establishment.id, "evidencia_pmoc_encontrada", review.texto or "", "PMOC encontrado em review", "reviews", 1.0)
    for mention in mentions:
        if _contains_pmoc(mention.texto):
            return _build_signal(establishment.id, "evidencia_pmoc_encontrada", mention.texto or "", "PMOC encontrado em menção oficial", mention.fonte, 1.0)
    return None


def _contains_pmoc(value: str | None) -> bool:
    return bool(value and "pmoc" in value.lower())


def _contains_large_structure_keywords(reviews: list[Review], mentions: list[OfficialMention]) -> bool:
    for record in reviews + mentions:
        text_value = (record.texto or "").lower()
        if "andares" in text_value or "unidades" in text_value:
            return True
    return False


def _build_signal(establishment_id, tipo: str, valor: str, descricao: str, fonte: str, confianca: float) -> Signal:
    definition = SIGNAL_CATALOG[tipo]
    return Signal(
        establishment_id=establishment_id,
        tipo=definition.tipo,
        descricao=descricao,
        valor=valor,
        peso=definition.peso,
        fonte=fonte,
        confianca=confianca,
    )
