"""Signal detection for the PMOC engine."""

from app.signals.catalog import SIGNAL_CATALOG, SignalDefinition
from app.signals.detectors import (
    detect_ausencia_pmoc,
    detect_cnae_educacao,
    detect_cnae_hospedagem,
    detect_cnae_saude,
    detect_estabelecimento_grande,
    detect_notificacao_visa_30d,
    detect_notificacao_visa_historica,
    detect_regiao_turistica,
    detect_review_climatizacao,
)
from app.signals.pipeline import run_signal_detection

__all__ = [
    "SIGNAL_CATALOG",
    "SignalDefinition",
    "detect_ausencia_pmoc",
    "detect_cnae_educacao",
    "detect_cnae_hospedagem",
    "detect_cnae_saude",
    "detect_estabelecimento_grande",
    "detect_notificacao_visa_30d",
    "detect_notificacao_visa_historica",
    "detect_regiao_turistica",
    "detect_review_climatizacao",
    "run_signal_detection",
]
