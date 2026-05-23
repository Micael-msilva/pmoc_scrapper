"""Signal definitions and weights."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SignalDefinition:
    """Describe a signal type, its weight, and a short human readable label."""

    tipo: str
    peso: int
    descricao: str


SIGNAL_CATALOG: dict[str, SignalDefinition] = {
    "cnae_saude": SignalDefinition("cnae_saude", 25, "CNAE da área da saúde"),
    "cnae_hospedagem": SignalDefinition("cnae_hospedagem", 20, "CNAE de hospedagem"),
    "cnae_educacao": SignalDefinition("cnae_educacao", 15, "CNAE da área da educação"),
    "review_climatizacao_negativa": SignalDefinition(
        "review_climatizacao_negativa",
        15,
        "Review com menção negativa à climatização",
    ),
    "notificacao_visa_30d": SignalDefinition("notificacao_visa_30d", 40, "Notificação VISA recente"),
    "notificacao_visa_historica": SignalDefinition(
        "notificacao_visa_historica",
        20,
        "Notificação VISA histórica",
    ),
    "ausencia_evidencia_pmoc": SignalDefinition(
        "ausencia_evidencia_pmoc",
        30,
        "Ausência de evidência pública de PMOC",
    ),
    "regiao_turistica": SignalDefinition("regiao_turistica", 10, "Localizado em região turística"),
    "estabelecimento_grande": SignalDefinition("estabelecimento_grande", 10, "Estabelecimento de grande porte"),
    "evidencia_pmoc_encontrada": SignalDefinition(
        "evidencia_pmoc_encontrada",
        -40,
        "Evidência explícita de PMOC encontrada",
    ),
}
