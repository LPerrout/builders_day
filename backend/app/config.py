"""Configuração por variável de ambiente. Nada de segredo no código."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


def _carregar_env(caminho: Path) -> None:
    """Lê `backend/.env` (só no computador de quem desenvolve; no Railway as variáveis vêm do painel).
    Variável que já existe no ambiente não é sobrescrita."""
    if not caminho.is_file():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        nome, valor = linha.split("=", 1)
        valor = valor.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(nome.strip(), valor)


_carregar_env(Path(__file__).resolve().parents[1] / ".env")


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
    modo: str = field(default_factory=lambda: os.getenv("MODO", "ao_vivo"))
    replay_inicio: datetime = field(
        default_factory=lambda: datetime.fromisoformat(
            os.getenv("REPLAY_INICIO", "2026-11-28T16:00:00+00:00")
        ).astimezone(UTC)
    )
    replay_velocidade: float = field(default_factory=lambda: float(os.getenv("REPLAY_VELOCIDADE", "1")))
    replay_rotulo: str = field(default_factory=lambda: os.getenv("REPLAY_ROTULO", "28/11, 13h–14h"))

    # Lê fontes externas (GTFS, GTFS-RT, Alerta Rio). Desligado nos testes.
    fontes_ao_vivo: bool = field(default_factory=lambda: _bool("FONTES_AO_VIVO", True))
    linhas_destaque: list[str] = field(default_factory=lambda: _lista("LINHAS_DESTAQUE", "483,629"))

    # Enquanto o núcleo (gêmeo, Sentinela, agentes) não estiver ligado, a API serve exemplos.
    mock: bool = field(default_factory=lambda: _bool("MOCK", False))

    # PostgreSQL (Railway: plugin Postgres, variável DATABASE_URL). Sem ela, tudo fica só em memória.
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip())

    # Planejador (diagnóstico do dia por linha, sugestões de oferta). Desligado até funcionar de ponta a ponta.
    planejador_ativo: bool = field(default_factory=lambda: _bool("PLANEJADOR_ATIVO", False))

    cors_origins: list[str] = field(default_factory=lambda: _lista("CORS_ORIGINS", "http://localhost:3000"))

    # Modelo de cada agente, via OpenRouter: "openrouter:<fornecedor>/<modelo>". Trocar é só mudar a variável.
    # Investigador e Crítico (e o reserva do Crítico) precisam ser de fornecedores diferentes.
    investigador_model: str = field(
        default_factory=lambda: os.getenv("INVESTIGADOR_MODEL", "openrouter:anthropic/claude-haiku-5.5")
    )
    critico_model: str = field(default_factory=lambda: os.getenv("CRITICO_MODEL", "openrouter:openai/gpt-oss-120b"))
    critico_fallback: str = field(
        default_factory=lambda: os.getenv("CRITICO_FALLBACK", "openrouter:google/gemini-3.8-flash")
    )
    aprendiz_model: str = field(
        default_factory=lambda: os.getenv("APRENDIZ_MODEL", "openrouter:anthropic/claude-sonnet-5.5")
    )
    openrouter_configurado: bool = field(default_factory=lambda: bool(os.getenv("OPENROUTER_API_KEY")))

    def __post_init__(self) -> None:
        from .agentes.llm import mesmo_fornecedor

        for nome, modelo in (("CRITICO_MODEL", self.critico_model), ("CRITICO_FALLBACK", self.critico_fallback)):
            if mesmo_fornecedor(self.investigador_model, modelo):
                raise ValueError(
                    f"{nome}={modelo} é do mesmo fornecedor do Investigador ({self.investigador_model}). "
                    "A organização exige outro modelo na triagem."
                )


config = Config()
