"""Configuração por variável de ambiente. Nada de segredo no código."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime


def _bool(nome: str, padrao: bool) -> bool:
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "yes"}


def _lista(nome: str, padrao: str) -> list[str]:
    return [x.strip() for x in os.getenv(nome, padrao).split(",") if x.strip()]


@dataclass(frozen=True)
class Config:
    # "replay" roda sobre o GPS gravado com relógio simulado; "ao_vivo" usa a API de frota.
    modo: str = field(default_factory=lambda: os.getenv("MODO", "replay"))
    replay_inicio: datetime = field(
        default_factory=lambda: datetime.fromisoformat(
            os.getenv("REPLAY_INICIO", "2026-11-28T16:00:00+00:00")
        ).astimezone(UTC)
    )
    replay_velocidade: float = field(default_factory=lambda: float(os.getenv("REPLAY_VELOCIDADE", "1")))
    replay_rotulo: str = field(default_factory=lambda: os.getenv("REPLAY_ROTULO", "28/11, 13h–14h"))

    # Enquanto o núcleo (gêmeo, Sentinela, agentes) não estiver ligado, a API serve exemplos.
    mock: bool = field(default_factory=lambda: _bool("MOCK", True))

    cors_origins: list[str] = field(default_factory=lambda: _lista("CORS_ORIGINS", "http://localhost:3000"))

    # Modelo de cada agente: "<fornecedor>:<modelo>". Trocar é só mudar a variável.
    investigador_model: str = field(
        default_factory=lambda: os.getenv("INVESTIGADOR_MODEL", "anthropic:claude-haiku-5-5")
    )
    critico_model: str = field(default_factory=lambda: os.getenv("CRITICO_MODEL", "groq:openai/gpt-oss-120b"))
    critico_fallback: str = field(default_factory=lambda: os.getenv("CRITICO_FALLBACK", "anthropic:claude-sonnet-5-5"))
    aprendiz_model: str = field(default_factory=lambda: os.getenv("APRENDIZ_MODEL", "anthropic:claude-sonnet-5-5"))


config = Config()
