"""Dados de EXEMPLO para destravar o front e a integração antes do núcleo ficar pronto.

Tudo aqui é marcado como exemplo: `detector="exemplo"`, ids "EX-*" e a flag
`dados_de_exemplo` no /relogio (a tela mostra um aviso). Com `MOCK=false` nada disto é usado.
Nunca apresentar estes dados como se fossem ao vivo (regra do hackathon).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from statistics import NormalDist

from ..dominio.modelos import (
    LinhaDemo,
    Ponto,
    Previsao,
    PrevisaoVeiculo,
)

LINHAS_DEMO: list[LinhaDemo] = [
    LinhaDemo(
        linha="483",
        nome="Penha – General Osório",
        pontos=[
            Ponto(stop_id="EX-483-01", stop_name="Largo da Penha", sentido="General Osório"),
            Ponto(stop_id="EX-483-02", stop_name="Av. Brasil, km 14", sentido="General Osório"),
            Ponto(stop_id="EX-483-03", stop_name="Central do Brasil", sentido="General Osório"),
        ],
    ),
    LinhaDemo(
        linha="629",
        nome="Irajá – Saens Peña",
        pontos=[
            Ponto(stop_id="EX-629-01", stop_name="José Sombra", sentido="Saens Peña"),
            Ponto(stop_id="EX-629-02", stop_name="Largo de Vicente de Carvalho", sentido="Saens Peña"),
        ],
    ),
]

_Z = [NormalDist().inv_cdf((i + 0.5) / 20) for i in range(20)]


def _quantis(p50_min: float, sigma: float = 0.18) -> list[float]:
    return [round(max(0.2, p50_min * math.exp(sigma * z)), 2) for z in _Z]


def previsao_exemplo(linha: str, stop_id: str, agora: datetime) -> Previsao | None:
    demo = next((d for d in LINHAS_DEMO if d.linha == linha), None)
    ponto = next((p for p in demo.pontos if p.stop_id == stop_id), None) if demo else None
    if demo is None or ponto is None:
        return None
    # ciclo de 12 min: o primeiro ônibus se aproxima, o segundo vem atrás
    fase = (agora.timestamp() / 60.0) % 12
    veiculos = []
    for i, base in enumerate((12 - fase + 1.5, 24 - fase + 1.5)):
        q = _quantis(base)
        veiculos.append(
            PrevisaoVeiculo(
                id_veiculo=f"EX-{linha}-V{i + 1}",
                linha=linha,
                destino=ponto.sentido,
                stop_id=stop_id,
                chegada_p50=agora + timedelta(minutes=q[9] / 2 + q[10] / 2),
                chegada_p10=agora + timedelta(minutes=q[2]),
                chegada_p90=agora + timedelta(minutes=q[17]),
                quantis_min=q,
            )
        )
    return Previsao(agora=agora, linha=linha, stop_id=stop_id, stop_name=ponto.stop_name, veiculos=veiculos)
