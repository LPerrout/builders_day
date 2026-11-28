"""Saúde das fontes de dados externas: quando funcionou pela última vez, quando falhou e por quê.

A Central mostra isto para o operador saber se pode confiar no que vê.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass
class EstadoFonte:
    id: str
    nome: str
    url: str
    ultimo_ok: datetime | None = None
    ultima_falha: datetime | None = None
    detalhe: str = "ainda não consultada"

    @property
    def disponivel(self) -> bool:
        if self.ultimo_ok is None:
            return False
        return self.ultima_falha is None or self.ultimo_ok >= self.ultima_falha

    def ok(self, detalhe: str) -> None:
        self.ultimo_ok = datetime.now(UTC)
        self.detalhe = detalhe

    def falha(self, detalhe: str) -> None:
        self.ultima_falha = datetime.now(UTC)
        self.detalhe = detalhe[:200]


class RegistroFontes:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fontes: dict[str, EstadoFonte] = {}

    def registrar(self, id: str, nome: str, url: str) -> None:
        with self._lock:
            self._fontes.setdefault(id, EstadoFonte(id, nome, url))

    def fonte(self, id: str) -> EstadoFonte:
        return self._fontes[id]

    def todas(self) -> list[EstadoFonte]:
        with self._lock:
            return list(self._fontes.values())


registro_fontes = RegistroFontes()
registro_fontes.registrar("gtfs", "GTFS planejado (SMTR)", "https://dados.mobilidade.rio/gtfs/schedule")
registro_fontes.registrar(
    "frota_its", "GPS completo da frota (API SMTR)", "https://its.mobilidade.rio/v1/geolocalizacao/veiculos"
)
registro_fontes.registrar(
    "gtfs_rt", "Posições ao vivo, GTFS-RT (SMTR)", "https://dados.mobilidade.rio/gtfs/realtime/onibus/vehicle-positions"
)
registro_fontes.registrar(
    "chuva", "Chuva, pluviômetros (Alerta Rio)", "http://alertario.rio.rj.gov.br/upload/xml/Chuvas.xml"
)
