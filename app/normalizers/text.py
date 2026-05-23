"""Text normalization helpers for establishment data."""

from __future__ import annotations

import re

from unidecode import unidecode

_LEGAL_SUFFIXES = (
    " ltda me",
    " ltda",
    " me",
    " eireli",
    " epp",
    " sa",
    " s a",
    " s/a",
)

_PUNCTUATION_PATTERN = re.compile(r"[^a-z0-9\s]")
_MULTISPACE_PATTERN = re.compile(r"\s+")
_DIGITS_PATTERN = re.compile(r"\D")


def normalize_name(nome: str) -> str:
    """Normalize a business name for matching and deduplication."""

    normalized = unidecode(nome).lower().strip()
    normalized = _PUNCTUATION_PATTERN.sub(" ", normalized)
    normalized = _MULTISPACE_PATTERN.sub(" ", normalized).strip()
    for suffix in _LEGAL_SUFFIXES:
        if normalized.endswith(suffix):
            normalized = normalized[: -len(suffix)].strip()
            break
    return _MULTISPACE_PATTERN.sub(" ", normalized).strip()


def normalize_cnpj(cnpj: str) -> str:
    """Return a digits-only CNPJ and validate its length."""

    normalized = _DIGITS_PATTERN.sub("", cnpj)
    if len(normalized) != 14:
        raise ValueError("CNPJ must contain exactly 14 digits.")
    return normalized


def normalize_phone(phone: str) -> str | None:
    """Normalize a Brazilian phone number into a standard display format."""

    digits = _DIGITS_PATTERN.sub("", phone)
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    return None
