"""O "normal" de cada ponto e de cada trecho, aprendido em dias anteriores.

Versão mínima para a Sentinela funcionar já. O Marcos pode trocar pela dele (T13), desde que
mantenha os dois métodos `intervalo` e `tempo_trecho`.

- Intervalo normal no ponto: média do tempo entre passagens seguidas de veículos diferentes
  da mesma linha e traçado. Média e não mediana: ônibus colados (comboio) puxam a mediana
  para baixo e fariam qualquer espera normal parecer buraco. Como o GPS não cobre todos os veículos, a mediana sai maior que o
  intervalo real. Isso é de propósito: a Sentinela compara com o observado, que tem o mesmo viés.
- Tempo normal do trecho: mediana do tempo que um veículo leva entre dois pontos seguidos do traçado.

Nunca alimente com o mesmo dia que vai ser analisado: isso é vazamento de resposta.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import fmean, median

from .passagens import Passagem

MIN_AMOSTRAS_INTERVALO = 6
MIN_AMOSTRAS_TRECHO = 3
MAX_TRECHO_S = 20 * 60  # entre dois pontos seguidos; acima disso é garagem ou buraco no GPS


@dataclass(frozen=True, slots=True)
class Normal:
    minutos: float
    amostras: int
    origem: str  # "ponto", "tracado" (fallback) — aparece na evidência


class NormalHistorico:
    def __init__(self) -> None:
        self._intervalo_ponto: dict[tuple[str, str, str], Normal] = {}
        self._intervalo_tracado: dict[tuple[str, str], Normal] = {}
        self._trecho: dict[tuple[str, str, str], Normal] = {}
        self._proximo: dict[tuple[str, str], str] = {}

    @classmethod
    def aprender(cls, dias: Iterable[Iterable[Passagem]]) -> NormalHistorico:
        """Cada item de `dias` é a lista de passagens de um dia. Intervalos não cruzam dias."""
        ponto: dict[tuple[str, str, str], list[float]] = defaultdict(list)
        tracado: dict[tuple[str, str], list[float]] = defaultdict(list)
        trecho: dict[tuple[str, str, str], list[float]] = defaultdict(list)

        for passagens in dias:
            por_ponto: dict[tuple[str, str, str], list[Passagem]] = defaultdict(list)
            por_veiculo: dict[tuple[str, str], list[Passagem]] = defaultdict(list)
            for p in passagens:
                por_ponto[(p.servico, p.shape_id, p.stop_id)].append(p)
                por_veiculo[(p.id_veiculo, p.shape_id)].append(p)

            for chave, lista in por_ponto.items():
                lista.sort(key=lambda p: p.instante)
                for a, b in zip(lista, lista[1:], strict=False):
                    if a.id_veiculo == b.id_veiculo:
                        continue
                    minutos = (b.instante - a.instante).total_seconds() / 60
                    if minutos > 0:
                        ponto[chave].append(minutos)
                        tracado[chave[:2]].append(minutos)

            for (_, shape_id), lista in por_veiculo.items():
                lista.sort(key=lambda p: p.instante)
                for a, b in zip(lista, lista[1:], strict=False):
                    if b.stop_sequence != a.stop_sequence + 1:
                        continue
                    s = (b.instante - a.instante).total_seconds()
                    if 0 < s <= MAX_TRECHO_S:
                        trecho[(shape_id, a.stop_id, b.stop_id)].append(s / 60)

        n = cls()
        n._intervalo_ponto = {
            k: Normal(fmean(v), len(v), "ponto") for k, v in ponto.items() if len(v) >= MIN_AMOSTRAS_INTERVALO
        }
        n._intervalo_tracado = {
            k: Normal(fmean(v), len(v), "tracado") for k, v in tracado.items() if len(v) >= MIN_AMOSTRAS_INTERVALO
        }
        n._trecho = {k: Normal(median(v), len(v), "trecho") for k, v in trecho.items() if len(v) >= MIN_AMOSTRAS_TRECHO}
        n._proximo = {(shape_id, de): para for (shape_id, de, para) in n._trecho}
        return n

    def intervalo(self, servico: str, shape_id: str, stop_id: str) -> Normal | None:
        return self._intervalo_ponto.get((servico, shape_id, stop_id)) or self._intervalo_tracado.get(
            (servico, shape_id)
        )

    def tempo_trecho(self, shape_id: str, de_stop: str, para_stop: str) -> Normal | None:
        return self._trecho.get((shape_id, de_stop, para_stop))

    def proximo_ponto(self, shape_id: str, stop_id: str) -> str | None:
        """O ponto seguinte do traçado, se o histórico viu alguém fazer esse trecho."""
        return self._proximo.get((shape_id, stop_id))

    def resumo(self) -> dict[str, int]:
        return {
            "pontos": len(self._intervalo_ponto),
            "tracados": len(self._intervalo_tracado),
            "trechos": len(self._trecho),
        }
