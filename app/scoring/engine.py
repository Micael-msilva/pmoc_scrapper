"""Scoring logic for PMOC leads."""

from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings
from app.db.models import Establishment, Signal


@dataclass(slots=True)
class ScoringEngine:
    """Calculate lead scores and build human-readable explanations."""

    rules_version: str

    def __init__(self) -> None:
        self.rules_version = get_settings().RULES_VERSION

    def calculate(self, signals: list[Signal]) -> tuple[int, str, dict[str, int]]:
        """Return the final score, risk level, and score breakdown."""

        breakdown = {signal.tipo: signal.peso for signal in signals}
        raw_score = sum(signal.peso for signal in signals)
        score = max(0, min(100, raw_score))
        return score, self._risk_level(score), breakdown

    def build_explicacao(
        self,
        establishment: Establishment,
        signals: list[Signal],
        score: int,
        nivel: str,
    ) -> str:
        """Build the textual explanation stored alongside the score."""

        lines = [
            f"Estabelecimento: {establishment.nome}",
            f"Cidade: {establishment.cidade}",
            f"Score: {score} ({nivel})",
            f"Versão regras: {self.rules_version}",
            "",
            "Sinais detectados:",
        ]
        lines.extend(self._format_signal_lines(signals))
        return "\n".join(lines)

    def _risk_level(self, score: int) -> str:
        if score <= 30:
            return "baixo"
        if score <= 60:
            return "moderado"
        if score <= 80:
            return "alto"
        return "critico"

    def _format_signal_lines(self, signals: list[Signal]) -> list[str]:
        return [f"  (+{signal.peso}) {signal.descricao or signal.tipo}" for signal in signals] or ["  Nenhum sinal detectado"]
