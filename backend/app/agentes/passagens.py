"""Passagens de ônibus por pontos: a entrada da Sentinela.

Uma passagem é "o veículo X da linha L passou no ponto P às T". Ela sai do GPS projetado no
traçado (o gêmeo digital do Marcos) ou, enquanto ele não existe, das chegadas observadas que a
organização já calculou para o histórico e os exemplos (`chegadas-observadas*.csv[.gz]`).

Regra de ouro (README da organização): no instante T só vale o que estava disponível em T.
Uma passagem calculada por interpolação só fica conhecida depois que chega o registro de GPS
seguinte (até 90 s depois) e o servidor o recebe (no minuto seguinte). Por isso cada passagem
carrega `conhecida_em`, e a fonte só entrega passagens com `conhecida_em <= T`.
"""

from __future__ import annotations

import csv
import gzip
import io
import lzma
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

# Para as chegadas da organização não sabemos o minuto de recebimento do registro seguinte.
# 90 s (registro seguinte) + 60 s (minuto de recebimento) é o pior caso do algoritmo deles.
ATRASO_CONHECIMENTO_PADRAO = timedelta(seconds=150)


@dataclass(frozen=True, slots=True)
class Passagem:
    id_veiculo: str
    servico: str
    shape_id: str
    destino: str
    stop_sequence: int
    stop_id: str
    stop_name: str
    instante: datetime  # passagem pelo ponto (UTC)
    conhecida_em: datetime  # a partir de quando o sistema pode saber dela (UTC)


class FontePassagens(Protocol):
    def novas_ate(self, agora: datetime) -> list[Passagem]:
        """Passagens que ficaram conhecidas desde a última chamada até `agora`, em ordem de `conhecida_em`."""
        ...


def _abrir_texto(caminho: Path) -> io.TextIOBase:
    if caminho.suffix == ".gz":
        return io.TextIOWrapper(gzip.open(caminho), encoding="utf-8")
    if caminho.suffix == ".xz":
        return io.TextIOWrapper(lzma.open(caminho), encoding="utf-8")
    return open(caminho, encoding="utf-8", newline="")


def _instante(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00")).astimezone(UTC)


def ler_chegadas(caminho: str | Path, atraso: timedelta = ATRASO_CONHECIMENTO_PADRAO) -> list[Passagem]:
    """Lê um `chegadas-observadas` da organização. Ordena por `conhecida_em`."""
    caminho = Path(caminho)
    saida: list[Passagem] = []
    with _abrir_texto(caminho) as f:
        for linha in csv.DictReader(f):
            t = _instante(linha["chegada_observada"])
            saida.append(
                Passagem(
                    id_veiculo=linha["id_veiculo"],
                    servico=linha["servico"],
                    shape_id=linha["shape_id"],
                    destino=linha.get("destino") or "",
                    stop_sequence=int(linha["stop_sequence"]),
                    stop_id=linha["stop_id"],
                    stop_name=linha.get("stop_name") or "",
                    instante=t,
                    conhecida_em=t + atraso,
                )
            )
    saida.sort(key=lambda p: p.conhecida_em)
    return saida


class FonteReplay:
    """Entrega passagens já carregadas conforme o relógio avança (replay)."""

    def __init__(self, passagens: Iterable[Passagem]) -> None:
        self._passagens = sorted(passagens, key=lambda p: p.conhecida_em)
        self._i = 0

    def novas_ate(self, agora: datetime) -> list[Passagem]:
        inicio = self._i
        while self._i < len(self._passagens) and self._passagens[self._i].conhecida_em <= agora:
            self._i += 1
        return self._passagens[inicio : self._i]

    @property
    def inicio(self) -> datetime | None:
        return self._passagens[0].instante if self._passagens else None

    @property
    def fim(self) -> datetime | None:
        """Última passagem do arquivo. Depois dela o GPS acabou, e todo ponto pareceria um buraco."""
        return max(p.instante for p in self._passagens) if self._passagens else None

    def __iter__(self) -> Iterator[Passagem]:
        return iter(self._passagens)
