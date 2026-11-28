"""Estrategista simplificado: sugere SEGURAR um ônibus por alguns minutos para equalizar intervalos.

É cálculo, não IA. Sem mudar itinerário: o operador segura o ônibus de trás de um comboio num ponto.

A conta, em 3 linhas:

1. Ordena os veículos do traçado do mais à frente ao mais atrás (stop_sequence da última passagem;
   empate: quem passou antes no mesmo ponto está à frente) e calcula o intervalo de cada par seguido:
   a diferença dos instantes de passagem no ponto comum mais recente, ou, sem ponto comum, a estimativa
   pelo tempo normal dos trechos entre os dois.
2. Para cada veículo v com um veículo à frente e outro atrás: frente(v) = intervalo para o da frente,
   atras(v) = intervalo para o seguinte. Escolhe o v com maior (atras - frente): é o que mais equaliza.
   Cobre o comboio (frente muito pequeno) e o buraco (atras muito grande, ex.: o ônibus à frente de um vazio).
3. Segura x = (atras - frente) / 2 minutos (limitado a max_segurar_min); os intervalos passam a
   (frente + x, atras - x). Se x < 1 min, não há o que sugerir. Retorna None se faltar dado.
4. Motivo: "comboio" se frente(v) < 30% do intervalo normal da linha no ponto (sem normal: < 2 min);
   senão "buraco".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .llm import Ferramenta
from .normal import NormalHistorico
from .passagens import Passagem
from .sentinela import Sentinela

MIN_SEGURAR_MIN = 1.0
FRACAO_COMBOIO = 0.3  # frente menor que isso do intervalo normal = comboio
COMBOIO_SEM_NORMAL_MIN = 2.0  # sem intervalo normal conhecido, frente menor que isso = comboio
JANELA_VEICULO_MIN = 30.0  # veículo sem passagem há mais que isso não conta (garagem, outro traçado)

PREMISSAS = [
    "Só entram veículos com traçado identificado e passagem nos últimos 30 min.",
    "Velocidade constante: o ônibus retido mantém o tempo normal dos trechos depois de liberado.",
    "O veículo da frente e o seguinte mantêm o ritmo atual.",
]


@dataclass
class Sugestao:
    id_veiculo: str
    stop_id: str
    stop_name: str
    segurar_min: float
    intervalo_antes_min: tuple[float, float]  # (à frente, atrás) do veículo, hoje
    intervalo_depois_min: tuple[float, float]  # depois de segurar
    texto: str  # frase pronta para o operador, em português simples
    premissas: list[str] = field(default_factory=list)
    motivo: str = "comboio"  # "comboio" (colado no da frente) ou "buraco" (vazio grande atrás)


def _fmt(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").removesuffix(",0")


def _intervalo(sentinela: Sentinela, normal: NormalHistorico, frente: Passagem, tras: Passagem) -> float | None:
    """Minutos entre o veículo da frente e o de trás passarem pelo mesmo ponto."""
    por_ponto = {q.stop_id: q for q in sentinela.ultimas_do_veiculo(frente.id_veiculo) if q.shape_id == frente.shape_id}
    comum = por_ponto.get(tras.stop_id)
    if comum is not None:
        return (tras.instante - comum.instante).total_seconds() / 60
    # Sem ponto comum: estima quando o da frente passou no ponto do de trás, andando o tempo normal dos trechos.
    stop = tras.stop_id
    total = 0.0
    for _ in range(max(0, frente.stop_sequence - tras.stop_sequence)):
        prox = normal.proximo_ponto(tras.shape_id, stop)
        trecho = normal.tempo_trecho(tras.shape_id, stop, prox) if prox else None
        if prox is None or trecho is None:
            return None
        total += trecho.minutos
        stop = prox
    if stop != frente.stop_id:
        return None
    return (tras.instante - (frente.instante - timedelta(minutes=total))).total_seconds() / 60


def sugerir_retencao(
    sentinela: Sentinela,
    normal: NormalHistorico,
    linha: str,
    shape_id: str,
    agora: datetime,
    max_segurar_min: float = 6.0,
) -> Sugestao | None:
    """Sugestão de retenção para desfazer o comboio mais colado do traçado, ou None. Nunca levanta exceção."""
    try:
        return _sugerir(sentinela, normal, linha, shape_id, agora, max_segurar_min)
    except Exception:
        return None


def _sugerir(
    sentinela: Sentinela, normal: NormalHistorico, linha: str, shape_id: str, agora: datetime, max_segurar_min: float
) -> Sugestao | None:
    limite = agora - timedelta(minutes=JANELA_VEICULO_MIN)
    veiculos = [
        v
        for v in sentinela.veiculos_da_linha(linha)
        if v.shape_id == shape_id and limite <= v.instante <= agora and v.conhecida_em <= agora
    ]
    # da frente para trás
    veiculos.sort(key=lambda v: (-v.stop_sequence, v.instante.timestamp()))
    if len(veiculos) < 3:
        return None

    gaps = [_intervalo(sentinela, normal, a, b) for a, b in zip(veiculos, veiculos[1:], strict=False)]
    # candidato: o veículo i+1 (de trás do par i), que tem um veículo atrás dele (gaps[i + 1]);
    # vence o de maior (atras - frente), o que mais equaliza os intervalos
    melhor: int | None = None
    melhor_dif = 0.0
    for i in range(len(gaps) - 1):
        frente, atras = gaps[i], gaps[i + 1]
        if frente is None or atras is None or frente < 0 or atras <= 0:
            continue
        if melhor is None or atras - frente > melhor_dif:
            melhor, melhor_dif = i, atras - frente
    if melhor is None:
        return None
    frente, atras = gaps[melhor], gaps[melhor + 1]
    if frente is None or atras is None:
        return None

    x = min(max((atras - frente) / 2, 0.0), max_segurar_min)
    if x < MIN_SEGURAR_MIN:
        return None

    veiculo = veiculos[melhor + 1]
    stop_id, stop_name = veiculo.stop_id, veiculo.stop_name
    prox = normal.proximo_ponto(shape_id, veiculo.stop_id)
    if prox:
        for ponto in sentinela.pontos_do_tracado(linha, shape_id):
            if ponto.stop_id == prox:
                stop_id, stop_name = prox, ponto.stop_name
                break

    antes = (round(frente, 1), round(atras, 1))
    depois = (round(frente + x, 1), round(atras - x, 1))
    normal_ponto = normal.intervalo(linha, shape_id, veiculo.stop_id)
    limite_comboio = normal_ponto.minutos * FRACAO_COMBOIO if normal_ponto else COMBOIO_SEM_NORMAL_MIN
    motivo = "comboio" if frente < limite_comboio else "buraco"
    objetivo = "desfazer o comboio com o veículo da frente" if motivo == "comboio" else "encurtar o buraco atrás dele"
    texto = (
        f"Segurar o {veiculo.id_veiculo} por {_fmt(round(x, 1))} min em {stop_name} para {objetivo}: "
        f"intervalos passam de {_fmt(antes[0])}/{_fmt(antes[1])} para {_fmt(depois[0])}/{_fmt(depois[1])} min."
    )
    return Sugestao(veiculo.id_veiculo, stop_id, stop_name, round(x, 1), antes, depois, texto, list(PREMISSAS), motivo)


def estrategista_para_ferramenta(
    sentinela: Sentinela, normal: NormalHistorico, agora_fn: Callable[[], datetime]
) -> Ferramenta:
    def sugerir(linha: str, shape_id: str) -> dict[str, Any]:
        s = sugerir_retencao(sentinela, normal, str(linha), shape_id, agora_fn())
        if s is None:
            return {
                "sugestao": None,
                "motivo": "Sem comboio ou buraco com folga para equalizar (ou faltam dados de passagem) neste traçado.",
            }
        d = asdict(s)
        d["intervalo_antes_min"] = list(s.intervalo_antes_min)
        d["intervalo_depois_min"] = list(s.intervalo_depois_min)
        return d

    return Ferramenta(
        "sugerir_retencao",
        "Calcula quantos minutos segurar um ônibus (comboio ou buraco à frente de um vazio), e onde, para equalizar os intervalos.",
        {
            "type": "object",
            "properties": {
                "linha": {"type": "string", "description": "Código da linha, como texto (ex.: '483')"},
                "shape_id": {"type": "string", "description": "Traçado (sentido) da linha"},
            },
            "required": ["linha", "shape_id"],
            "additionalProperties": False,
        },
        sugerir,
    )
