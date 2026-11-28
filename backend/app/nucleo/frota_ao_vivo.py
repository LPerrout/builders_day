"""Posições ao vivo dos ônibus, com duas fontes oficiais da SMTR e troca automática.

1. Principal: API de frota (its.mobilidade.rio), o GPS completo. No histórico do desafio
   (sábado 21/11, 10h–11h30) ela traz ~2.790 veículos por minuto em 408 linhas.
   Antes de cada ciclo o sistema consulta /readyz; se a API não estiver pronta, nem tenta.
2. Reserva: GTFS-RT (dados.mobilidade.rio). Validado em 28/11: ~1.570 veículos em 288 linhas,
   cerca de 56% da frota. Entra sozinho quando a principal falha.

A cada 30 s o laço lê a fonte ativa e guarda os últimos 20 min de cada veículo. Com esse rastro
dá para dizer se o ônibus está parado, em movimento ou parado no ponto final (regras adaptadas
de `mapa_onibus/index.html`, Marcos). O cliente da API segue o de `mapa_onibus/servidor.py`:
paginação por cursor e no máximo 4 requisições por segundo (o limite da API é 5).
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from google.transit import gtfs_realtime_pb2

from .fontes import registro_fontes
from .gtfs import gtfs

log = logging.getLogger(__name__)

URL_ITS = "https://its.mobilidade.rio/v1/geolocalizacao/veiculos"
URL_ITS_PRONTA = "https://its.mobilidade.rio/readyz"
URL_GTFS_RT = "https://dados.mobilidade.rio/gtfs/realtime/onibus/vehicle-positions"
AGENTE = {"User-Agent": "onda-torre-de-controle/0.1"}

INTERVALO_S = 30
RASTRO_S = 20 * 60
REFERENCIA_FROTA_POR_MINUTO = 2790  # GPS completo, sábado 21/11/2026 10h–11h30 (acervo do desafio)

# regras de situação (mesmos limites do mapa do Marcos)
JANELA_PARADO_S = 15 * 60
COBERTURA_MIN_S = 10 * 60
RAIO_PARADO_M = 100
RAIO_PONTO_FINAL_M = 200
PARADO_NO_FINAL_S = 2 * 60

NOMES_FONTE = {"its": "GPS completo da frota (API SMTR)", "gtfs_rt": "GTFS-RT da SMTR (reserva)"}


def distancia_m(la1: float, lo1: float, la2: float, lo2: float) -> float:
    r = math.pi / 180
    x = (lo2 - lo1) * r * math.cos((la1 + la2) * r / 2)
    y = (la2 - la1) * r
    return 6_371_000 * math.hypot(x, y)


def _no_municipio(la: float, lo: float) -> bool:
    return -23.15 < la < -22.70 and -43.85 < lo < -43.05


def _epoch(iso_ou_ms) -> float | None:
    try:
        x = float(iso_ou_ms)
        return x / 1000 if x > 1e11 else x
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(str(iso_ou_ms).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


@dataclass
class Posicao:
    t: int  # epoch s
    lat: float
    lon: float
    vel_kmh: float | None
    rumo: float | None


class FrotaAoVivo:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rastros: dict[str, deque[Posicao]] = {}
        self._meta: dict[str, dict] = {}  # id -> linha, shape_id, route_id, direction_id, fonte
        self.fonte_ativa: str | None = None
        self.veiculos_no_ultimo_ciclo = 0
        self._its_pronta_ate = 0.0
        self._ultima_req_its = 0.0
        # gravação do GPS lido (banco): (fonte, id_veiculo, linha, shape_id, lat, lon, velocidade, datetime, recebido_em)
        self.gravador: Callable[[list[tuple]], None] | None = None
        self._lote: list[tuple] = []

    # ------------------------------------------------------------------ ciclo

    def iniciar(self) -> None:
        threading.Thread(target=self._laco, name="frota-ao-vivo", daemon=True).start()

    def _laco(self) -> None:
        # sem o GTFS não dá para saber a linha nem o traçado de cada ônibus: espera ele carregar
        gtfs.pronto.wait(timeout=300)
        while True:
            self.atualizar()
            time.sleep(INTERVALO_S)

    def atualizar(self) -> None:
        if not (self._its_pronta() and self._atualizar_its()):
            self._atualizar_gtfs_rt()
        self._gravar_lote()

    def _gravar_lote(self) -> None:
        with self._lock:
            lote, self._lote = self._lote, []
        if lote and self.gravador is not None:
            try:
                self.gravador(lote)
            except Exception as e:  # noqa: BLE001 - gravar é bônus: a leitura ao vivo segue
                log.warning("não consegui gravar %d posições de GPS: %s", len(lote), e)

    # ------------------------------------------------------------------ fonte principal: API de frota

    def _get_its(self, url: str, timeout: float) -> bytes:
        espera = self._ultima_req_its + 0.25 - time.monotonic()  # no máximo 4 req/s
        if espera > 0:
            time.sleep(espera)
        self._ultima_req_its = time.monotonic()
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=timeout) as r:
            return r.read()

    def _its_pronta(self) -> bool:
        fonte = registro_fontes.fonte("frota_its")
        if time.time() < self._its_pronta_ate:
            return True
        try:
            self._get_its(URL_ITS_PRONTA, timeout=5)
            self._its_pronta_ate = time.time() + 120
            return True
        except Exception as e:  # noqa: BLE001 - 503 "redis unavailable" cai aqui
            fonte.falha(f"API não está pronta: {e}")
            return False

    def _atualizar_its(self) -> bool:
        fonte = registro_fontes.fonte("frota_its")
        minuto = (datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=1)).strftime(
            "%Y-%m-%dT%H:%M:00Z"
        )
        registros: list[dict] = []
        cursor = None
        try:
            for _ in range(20):
                q = {"minuto_utc": minuto, "limit": 5000, **({"cursor": cursor} if cursor else {})}
                j = json.loads(self._get_its(f"{URL_ITS}?{urllib.parse.urlencode(q)}", timeout=30))
                registros += j.get("data", [])
                cursor = j.get("next_cursor")
                if not cursor:
                    break
        except Exception as e:  # noqa: BLE001
            self._its_pronta_ate = 0
            fonte.falha(f"falha ao ler o minuto {minuto}: {e}")
            return False
        n = self.ingerir_registros_its(registros, minuto)
        if n == 0:
            fonte.falha(f"minuto {minuto} veio sem posições válidas")
            return False
        fonte.ok(f"{n} ônibus no minuto {minuto[11:16]} UTC")
        self._marcar_fonte("its", n)
        return True

    def ingerir_registros_its(self, registros: list[dict], minuto_utc: str) -> int:
        """Registros no formato da API de frota (o mesmo dos arquivos do acervo do desafio)."""
        m = _epoch(minuto_utc) or time.time()
        vistos = set()
        with self._lock:
            for r in registros:
                vid, la, lo = r.get("id_veiculo"), _num(r.get("latitude")), _num(r.get("longitude"))
                t = _epoch(r.get("datetime"))
                if not vid or la is None or lo is None or t is None or not _no_municipio(la, lo):
                    continue
                if t < m - 600 or t > m + 120:
                    continue  # relógio errado ou registro antigo reenviado
                if (r.get("modo") or "onibus") != "onibus":
                    continue
                vel = _num(r.get("velocidade"))
                shape = r.get("shape_id") if r.get("shape_id") in gtfs.tracados else None
                self._guardar(
                    vid,
                    Posicao(int(t), la, lo, vel if vel is not None and vel <= 120 else None, _num(r.get("direcao"))),
                    {"linha": r.get("servico") or "", "shape_id": shape, "fonte": "its"},
                )
                vistos.add(vid)
        return len(vistos)

    # ------------------------------------------------------------------ fonte reserva: GTFS-RT

    def _atualizar_gtfs_rt(self) -> None:
        fonte = registro_fontes.fonte("gtfs_rt")
        try:
            with urllib.request.urlopen(urllib.request.Request(URL_GTFS_RT, headers=AGENTE), timeout=30) as r:
                feed = gtfs_realtime_pb2.FeedMessage()
                feed.ParseFromString(r.read())
        except Exception as e:  # noqa: BLE001
            fonte.falha(f"falha ao ler o feed: {e}")
            return
        agora = time.time()
        n = 0
        with self._lock:
            for ent in feed.entity:
                if not ent.HasField("vehicle"):
                    continue
                v = ent.vehicle
                vid = v.vehicle.id or ent.id
                if not vid or not v.HasField("position"):
                    continue
                la, lo = v.position.latitude, v.position.longitude
                t = int(v.timestamp or feed.header.timestamp)
                if not _no_municipio(la, lo) or t < agora - 2 * 3600 or t > agora + 300:
                    continue
                route_id, direcao = v.trip.route_id, str(v.trip.direction_id)
                self._guardar(
                    vid,
                    Posicao(
                        t,
                        la,
                        lo,
                        round(v.position.speed * 3.6, 1) if v.position.HasField("speed") else None,
                        v.position.bearing if v.position.HasField("bearing") else None,
                    ),
                    {
                        "linha": gtfs.linha_da_rota.get(route_id, ""),
                        "shape_id": gtfs.por_rota_sentido.get((route_id, direcao)),
                        "fonte": "gtfs_rt",
                    },
                )
                n += 1
        fonte.ok(f"{n} ônibus; feed de {int(agora - feed.header.timestamp)} s atrás")
        self._marcar_fonte("gtfs_rt", n)

    # ------------------------------------------------------------------ armazenamento

    def _guardar(self, vid: str, pos: Posicao, meta: dict) -> None:
        """Chamar com o lock já adquirido."""
        rastro = self._rastros.setdefault(vid, deque())
        if not rastro or rastro[-1].t < pos.t:
            rastro.append(pos)
            if self.gravador is not None:  # só posição nova (o GTFS-RT repete a última a cada 30 s)
                self._lote.append(
                    (
                        meta.get("fonte"),
                        vid,
                        meta.get("linha") or None,
                        meta.get("shape_id"),
                        pos.lat,
                        pos.lon,
                        pos.vel_kmh,
                        datetime.fromtimestamp(pos.t, UTC),
                        datetime.now(UTC),
                    )
                )
        limite = rastro[-1].t - RASTRO_S
        while rastro and rastro[0].t < limite:
            rastro.popleft()
        anterior = self._meta.get(vid, {})
        if not meta.get("shape_id") and anterior.get("linha") == meta.get("linha"):
            meta["shape_id"] = anterior.get("shape_id")  # mantém o último traçado conhecido
        self._meta[vid] = meta

    def _marcar_fonte(self, fonte: str, n: int) -> None:
        with self._lock:
            for vid in [k for k, r in self._rastros.items() if not r]:
                del self._rastros[vid]
                self._meta.pop(vid, None)
        self.fonte_ativa = fonte
        self.veiculos_no_ultimo_ciclo = n

    # ------------------------------------------------------------------ consultas

    def resumo_fonte(self) -> dict:
        ativa = self.fonte_ativa
        cobertura = min(1.0, self.veiculos_no_ultimo_ciclo / REFERENCIA_FROTA_POR_MINUTO) if ativa else None
        return {
            "fonte_posicoes": ativa,
            "fonte_posicoes_nome": NOMES_FONTE.get(ativa or "", "nenhuma fonte disponível"),
            "veiculos_no_ultimo_ciclo": self.veiculos_no_ultimo_ciclo,
            "referencia_frota_por_minuto": REFERENCIA_FROTA_POR_MINUTO,
            "cobertura_estimada": round(cobertura, 2) if cobertura is not None else None,
        }

    def instantaneo(self) -> list[tuple[str, dict, list[Posicao]]]:
        """Cópia de todos os veículos: (id, meta, rastro). Para quem processa a frota inteira."""
        with self._lock:
            return [(vid, dict(self._meta.get(vid, {})), list(r)) for vid, r in self._rastros.items() if r]

    def rastro(self, id_veiculo: str, segundos: int) -> list[tuple[int, float, float]]:
        """(t, lat, lon) do veículo nos últimos `segundos`."""
        limite = time.time() - segundos
        with self._lock:
            return [(p.t, p.lat, p.lon) for p in self._rastros.get(id_veiculo, ()) if p.t >= limite]

    def total_ativos(self, max_idade_s: int = 300) -> int:
        agora = time.time()
        with self._lock:
            return sum(1 for r in self._rastros.values() if r and agora - r[-1].t <= max_idade_s)

    def veiculos_da_linha(self, linha: str, max_idade_s: int = 600, agora: float | None = None) -> list[dict]:
        agora = agora if agora is not None else time.time()
        with self._lock:
            itens = [(vid, list(r), dict(self._meta.get(vid, {}))) for vid, r in self._rastros.items() if r]
        saida = []
        for vid, rastro, meta in itens:
            if meta.get("linha") != linha:
                continue
            u = rastro[-1]
            if agora - u.t > max_idade_s:
                continue
            shape = meta.get("shape_id")
            tracado = gtfs.tracados.get(shape) if shape else None
            saida.append(
                {
                    "id_veiculo": vid,
                    "lat": u.lat,
                    "lon": u.lon,
                    "rumo": u.rumo,
                    "velocidade_kmh": u.vel_kmh,
                    "idade_s": int(agora - u.t),
                    "posicao_em": u.t,
                    "destino": tracado.destino if tracado else None,
                    "shape_id": shape,
                    "fonte": meta.get("fonte"),
                    **self._situacao(rastro, tracado),
                }
            )
        saida.sort(key=lambda x: x["idade_s"])
        return saida

    @staticmethod
    def _situacao(rastro: list[Posicao], tracado) -> dict:
        u = rastro[-1]

        def dist(p: Posicao) -> float:
            return distancia_m(p.lat, p.lon, u.lat, u.lon)

        i = len(rastro) - 1
        while i > 0 and dist(rastro[i - 1]) < RAIO_PARADO_M:
            i -= 1
        parado_s = u.t - rastro[i].t

        if tracado and tracado.paradas and parado_s >= PARADO_NO_FINAL_S:
            for p in (tracado.paradas[0], tracado.paradas[-1]):
                if distancia_m(p.lat, p.lon, u.lat, u.lon) <= RAIO_PONTO_FINAL_M:
                    return {"situacao": "ponto_final", "situacao_texto": f"No ponto final há {parado_s // 60} min"}

        janela = [p for p in rastro if u.t - p.t <= JANELA_PARADO_S]
        cobertura = u.t - janela[0].t if janela else 0
        if len(janela) < 2 or cobertura < COBERTURA_MIN_S:
            return {"situacao": "indefinido", "situacao_texto": "Pouco histórico para avaliar"}
        if max(dist(p) for p in janela) >= RAIO_PARADO_M:
            return {"situacao": "movimento", "situacao_texto": "Em movimento"}
        return {"situacao": "parado", "situacao_texto": f"Parado há {parado_s // 60} min"}


frota = FrotaAoVivo()
