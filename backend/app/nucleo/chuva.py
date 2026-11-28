"""Chuva agora, pelos pluviômetros do Alerta Rio (Prefeitura do Rio).

Fonte validada em 28/11/2026: 33 estações com latitude/longitude e chuva acumulada em
5, 10 e 15 min, 1 h, 4 h, 24 h e 96 h, atualizada a cada 5 min. Uma leitura voltou vazia
no teste, então há nova tentativa e cache de 2 min.
"""

from __future__ import annotations

import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

from .fontes import registro_fontes
from .frota_ao_vivo import distancia_m

URL = "http://alertario.rio.rj.gov.br/upload/xml/Chuvas.xml"
CACHE_S = 120


def _num(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "None", "") else None
    except ValueError:
        return None


def classificar(mm_1h: float | None) -> str:
    """Escala usada pelo Alerta Rio para chuva horária."""
    if mm_1h is None:
        return "sem dado"
    if mm_1h == 0:
        return "sem chuva"
    if mm_1h <= 5:
        return "fraca"
    if mm_1h <= 25:
        return "moderada"
    if mm_1h <= 50:
        return "forte"
    return "muito forte"


class Chuva:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: tuple[float, list[dict], str | None] | None = None

    def estacoes(self, forcar: bool = False) -> tuple[list[dict], str | None]:
        with self._lock:
            if not forcar and self._cache and time.time() - self._cache[0] < CACHE_S:
                return self._cache[1], self._cache[2]
        fonte = registro_fontes.fonte("chuva")
        ultimo_erro = ""
        for tentativa in range(3):
            try:
                req = urllib.request.Request(URL, headers={"User-Agent": "onda-torre-de-controle/0.1"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    corpo = r.read()
                if not corpo.strip():
                    raise ValueError("resposta vazia")
                raiz = ET.fromstring(corpo)
                lista = []
                for e in raiz:
                    loc, ch = e.find("localizacao"), e.find("chuvas")
                    if loc is None or ch is None:
                        continue
                    h01 = _num(ch.get("h01"))
                    lista.append(
                        {
                            "nome": e.get("nome"),
                            "lat": float(loc.get("latitude")),
                            "lon": float(loc.get("longitude")),
                            "mm_15min": _num(ch.get("m15")),
                            "mm_1h": h01,
                            "mm_24h": _num(ch.get("h24")),
                            "intensidade": classificar(h01),
                            "medido_em": ch.get("hora"),
                        }
                    )
                with self._lock:
                    self._cache = (time.time(), lista, raiz.get("hora"))
                fonte.ok(f"{len(lista)} estações, leitura de {raiz.get('hora')}")
                return lista, raiz.get("hora")
            except Exception as e:  # noqa: BLE001
                ultimo_erro = str(e)
                time.sleep(1.5 * (tentativa + 1))
        fonte.falha(ultimo_erro)
        with self._lock:
            if self._cache:  # devolve a última leitura boa
                return self._cache[1], self._cache[2]
        return [], None

    def iniciar(self) -> None:
        """Lê em segundo plano a cada 2 min; as rotas só usam o cache e nunca esperam a rede."""

        def laco() -> None:
            while True:
                self.estacoes(forcar=True)
                time.sleep(CACHE_S)

        threading.Thread(target=laco, name="alerta-rio", daemon=True).start()

    def em_cache(self) -> tuple[list[dict], str | None]:
        with self._lock:
            return (self._cache[1], self._cache[2]) if self._cache else ([], None)

    def proximas(self, lat: float, lon: float, n: int = 2) -> list[dict]:
        estacoes, _ = self.em_cache()
        com_dist = [{**e, "distancia_km": round(distancia_m(lat, lon, e["lat"], e["lon"]) / 1000, 1)} for e in estacoes]
        return sorted(com_dist, key=lambda e: e["distancia_km"])[:n]


chuva = Chuva()
