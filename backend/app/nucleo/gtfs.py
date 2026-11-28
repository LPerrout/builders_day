"""GTFS planejado da SMTR: linhas, traçados e pontos.

Baseado em `mapa_onibus/gtfs.py` (Marcos). Fonte validada em 28/11/2026:
https://dados.mobilidade.rio/gtfs/schedule (zip de ~22 MB). Guarda uma cópia em `dados/gtfs.zip`
e renova a cada 24 h; se o download falhar, usa a cópia local (ou o arquivo de GTFS_ZIP).

Carrega em segundo plano para a API subir na hora. Os traçados ficam em arrays compactos
para caber em pouca memória.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import threading
import time
import urllib.request
import zipfile
from array import array
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from .fontes import registro_fontes

log = logging.getLogger(__name__)

RIO = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019

URL_GTFS = "https://dados.mobilidade.rio/gtfs/schedule"
PASTA = os.getenv("PASTA_DADOS", os.path.join(os.path.dirname(__file__), "..", "..", "dados"))
ARQUIVO = os.path.join(PASTA, "gtfs.zip")
VALIDADE_S = 24 * 3600


@dataclass
class Parada:
    stop_id: str
    nome: str
    lat: float
    lon: float


@dataclass
class Tracado:
    shape_id: str
    route_id: str
    linha: str
    nome_linha: str
    destino: str
    direction_id: str
    cor: str
    coords: array = field(repr=False)  # lat, lon, lat, lon, ...
    paradas: list[Parada] = field(default_factory=list)

    def pontos(self) -> list[list[float]]:
        c = self.coords
        return [[round(c[i], 6), round(c[i + 1], 6)] for i in range(0, len(c), 2)]


def _linhas(z: zipfile.ZipFile, nome: str):
    with z.open(nome) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"))


def _garante_arquivo() -> str:
    local = os.getenv("GTFS_ZIP")
    if local and os.path.exists(local):
        return local
    os.makedirs(PASTA, exist_ok=True)
    if os.path.exists(ARQUIVO) and time.time() - os.path.getmtime(ARQUIVO) < VALIDADE_S:
        return ARQUIVO
    tmp = ARQUIVO + ".parcial"
    try:
        req = urllib.request.Request(URL_GTFS, headers={"User-Agent": "onda-torre-de-controle/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            while bloco := r.read(1 << 20):
                f.write(bloco)
        zipfile.ZipFile(tmp).testzip()
        os.replace(tmp, ARQUIVO)
    except Exception as e:  # noqa: BLE001 - qualquer falha de rede cai na cópia local
        if os.path.exists(tmp):
            os.remove(tmp)
        if not os.path.exists(ARQUIVO):
            raise RuntimeError(f"não foi possível baixar o GTFS: {e}") from e
        log.warning("Falha ao renovar o GTFS (%s). Usando a cópia local.", e)
    return ARQUIVO


class GTFS:
    def __init__(self) -> None:
        self.pronto = threading.Event()
        self.erro: str | None = None
        self.tracados: dict[str, Tracado] = {}
        self.por_linha: dict[str, list[str]] = {}  # linha (route_short_name) -> shape_ids
        self.por_rota_sentido: dict[tuple[str, str], str] = {}  # (route_id, direction_id) -> shape_id
        self.linha_da_rota: dict[str, str] = {}  # route_id -> linha
        # frequencies.txt por traçado: (service_id, início s, fim s, headway s). Horas podem passar de 24h.
        self.frequencias: dict[str, list[tuple[str, int, int, int]]] = {}
        self._calendario: dict[str, tuple[set[int], str, str]] = {}  # service_id -> (dias da semana, início, fim)
        self._excecoes: dict[str, dict[str, int]] = {}  # AAAAMMDD -> service_id -> 1 (inclui) | 2 (tira)

    def carrega_em_segundo_plano(self) -> None:
        threading.Thread(target=self._carrega, name="gtfs", daemon=True).start()

    def _carrega(self) -> None:
        fonte = registro_fontes.fonte("gtfs")
        try:
            t0 = time.time()
            caminho = _garante_arquivo()
            with zipfile.ZipFile(caminho) as z:
                rotas = {r["route_id"]: r for r in _linhas(z, "routes.txt")}
                self.linha_da_rota = {k: r.get("route_short_name", "") for k, r in rotas.items()}
                viagem_modelo: dict[str, str] = {}
                info: dict[str, dict] = {}
                viagens: dict[str, tuple[str, str]] = {}  # trip_id -> (shape_id, service_id)
                for t in _linhas(z, "trips.txt"):
                    s = t.get("shape_id")
                    if s:
                        viagens[t["trip_id"]] = (s, t.get("service_id", ""))
                    if not s or s in info:
                        continue
                    rota = rotas.get(t["route_id"], {})
                    info[s] = {
                        "route_id": t["route_id"],
                        "linha": rota.get("route_short_name", ""),
                        "nome_linha": rota.get("route_long_name", ""),
                        "destino": t.get("trip_headsign", ""),
                        "direction_id": t.get("direction_id", ""),
                        "cor": "#" + (rota.get("route_color") or "0B4EA2"),
                    }
                    viagem_modelo[t["trip_id"]] = s

                pontos: dict[str, list[tuple[int, float, float]]] = {}
                for r in _linhas(z, "shapes.txt"):
                    if r["shape_id"] in info:
                        pontos.setdefault(r["shape_id"], []).append(
                            (int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"]))
                        )

                paradas = {r["stop_id"]: r for r in _linhas(z, "stops.txt")}
                seq: dict[str, list[tuple[int, str]]] = {}
                for st in _linhas(z, "stop_times.txt"):
                    s = viagem_modelo.get(st["trip_id"])
                    if s:
                        seq.setdefault(s, []).append((int(st["stop_sequence"]), st["stop_id"]))
                self._carregar_programacao(z, viagens)

            for s, meta in info.items():
                if s not in pontos:
                    continue
                coords = array("d")
                for _, la, lo in sorted(pontos[s]):
                    coords.extend((la, lo))
                lista = [
                    Parada(
                        sid, paradas[sid]["stop_name"], float(paradas[sid]["stop_lat"]), float(paradas[sid]["stop_lon"])
                    )
                    for _, sid in sorted(seq.get(s, []))
                    if sid in paradas
                ]
                self.tracados[s] = Tracado(shape_id=s, coords=coords, paradas=lista, **meta)
                self.por_linha.setdefault(meta["linha"], []).append(s)
                self.por_rota_sentido.setdefault((meta["route_id"], meta["direction_id"]), s)
            fonte.ok(f"{len(self.tracados)} traçados de {len(self.por_linha)} linhas em {time.time() - t0:.0f} s")
        except Exception as e:  # noqa: BLE001
            self.erro = str(e)
            fonte.falha(str(e))
            log.exception("Erro ao carregar o GTFS")
        finally:
            self.pronto.set()

    def tracados_da_linha(self, linha: str) -> list[Tracado]:
        return [self.tracados[s] for s in self.por_linha.get(linha, []) if s in self.tracados]

    # ------------------------------------------------------------------ programação (Planejador)

    def _carregar_programacao(self, z: zipfile.ZipFile, viagens: dict[str, tuple[str, str]]) -> None:
        nomes = set(z.namelist())
        if "frequencies.txt" in nomes:
            for f in _linhas(z, "frequencies.txt"):
                v = viagens.get(f["trip_id"])
                if v and f.get("headway_secs"):
                    hw = int(f["headway_secs"])
                    if hw > 0:
                        self.frequencias.setdefault(v[0], []).append(
                            (v[1], _segundos(f["start_time"]), _segundos(f["end_time"]), hw)
                        )
        if "calendar.txt" in nomes:
            dias = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
            for c in _linhas(z, "calendar.txt"):
                semana = {i for i, d in enumerate(dias) if c.get(d) == "1"}
                self._calendario[c["service_id"]] = (semana, c.get("start_date", ""), c.get("end_date", ""))
        if "calendar_dates.txt" in nomes:
            for c in _linhas(z, "calendar_dates.txt"):
                self._excecoes.setdefault(c["date"], {})[c["service_id"]] = int(c["exception_type"])

    def servicos_do_dia(self, dia: date) -> set[str]:
        """service_ids que rodam no dia (calendar.txt + exceções de calendar_dates.txt)."""
        txt = dia.strftime("%Y%m%d")
        ativos = {
            s for s, (semana, ini, fim) in self._calendario.items() if dia.weekday() in semana and ini <= txt <= fim
        }
        for s, tipo in self._excecoes.get(txt, {}).items():
            if tipo == 1:
                ativos.add(s)
            else:
                ativos.discard(s)
        return ativos

    def intervalo_programado(self, shape_id: str, inicio: datetime, fim: datetime) -> float | None:
        """Intervalo programado médio (min) no traçado entre `inicio` e `fim`: minutos da janela ÷ viagens
        programadas nela (frequencies.txt do dia). None se o traçado não tem programação na janela."""
        faixas = self.frequencias.get(shape_id)
        janela_s = (fim - inicio).total_seconds()
        if not faixas or janela_s <= 0:
            return None
        t0, t1 = inicio.timestamp(), fim.timestamp()
        viagens = 0.0
        dia = inicio.astimezone(RIO).date() - timedelta(days=1)  # a operação de ontem passa da meia-noite (25:00)
        while dia <= fim.astimezone(RIO).date():
            servicos = self.servicos_do_dia(dia)
            base = datetime(dia.year, dia.month, dia.day, tzinfo=RIO).timestamp()
            for servico, ini, fim_s, hw in faixas:
                if servico in servicos:
                    a, b = max(base + ini, t0), min(base + fim_s, t1)
                    if b > a:
                        viagens += (b - a) / hw
            dia += timedelta(days=1)
        return janela_s / 60 / viagens if viagens > 0 else None


def _segundos(hhmmss: str) -> int:
    h, m, s = (int(x) for x in hhmmss.split(":"))
    return h * 3600 + m * 60 + s


gtfs = GTFS()
