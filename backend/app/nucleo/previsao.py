"""Interface da previsão de chegada. Quem implementa: núcleo de dados."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..dominio.modelos import LinhaDemo, Previsao


class ProvedorPrevisao(Protocol):
    def linhas(self) -> list[LinhaDemo]:
        """Linhas e pontos disponíveis para o passageiro escolher."""
        ...

    def pontos(self, linha: str) -> LinhaDemo | None:
        """Pontos da linha, nos dois sentidos."""
        ...

    def prever(self, linha: str, stop_id: str, agora: datetime) -> Previsao | None:
        """Próximos veículos da linha no ponto, com faixa e 20 quantis. None se não houver."""
        ...


class PrevisaoExemplo:
    """Implementação de exemplo (dados fictícios marcados com EX-*)."""

    def linhas(self) -> list[LinhaDemo]:
        from .exemplo import LINHAS_DEMO

        return LINHAS_DEMO

    def pontos(self, linha: str) -> LinhaDemo | None:
        from .exemplo import LINHAS_DEMO

        return next((d for d in LINHAS_DEMO if d.linha == linha), None)

    def prever(self, linha: str, stop_id: str, agora: datetime) -> Previsao | None:
        from .exemplo import previsao_exemplo

        return previsao_exemplo(linha, stop_id, agora)
