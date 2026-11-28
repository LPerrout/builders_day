"""Previsão de chegada ao vivo (versão 0), com dados reais.

Para cada ônibus da linha que ainda não passou pelo ponto:
    1. projeta a posição do GTFS-RT no traçado oficial (metros desde o início);
    2. mede a distância que falta até o ponto, ao longo do traçado;
    3. divide pelo ritmo recente do próprio ônibus (deslocamento nos últimos 10 min),
       limitado entre 8 e 35 km/h; sem rastro suficiente, usa 15 km/h;
    4. gera 20 quantis com incerteza que cresce com a distância (lognormal).

É uma linha de base honesta e explicável. O núcleo pode trocar o passo 3 pelo tempo típico
de cada trecho (histórico) sem mudar a interface `ProvedorPrevisao`.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from statistics import NormalDist

from ..dominio.modelos import LinhaDemo, Ponto, Previsao, PrevisaoVeiculo
from .frota_ao_vivo import distancia_m, frota
from .gtfs import Tracado, gtfs

MODELO = "eta-ao-vivo-v0: distância no traçado ÷ ritmo recente do ônibus"
_Z = [NormalDist().inv_cdf((i + 0.5) / 20) for i in range(20)]
_cache_trecho: dict[str, list[float]] = {}


def _acumulado(t: Tracado) -> list[float]:
    """Distância acumulada (m) em cada vértice do traçado."""
    if t.shape_id not in _cache_trecho:
        c, acc = t.coords, [0.0]
        for i in range(2, len(c), 2):
            acc.append(acc[-1] + distancia_m(c[i - 2], c[i - 1], c[i], c[i + 1]))
        _cache_trecho[t.shape_id] = acc
    return _cache_trecho[t.shape_id]


def projetar(t: Tracado, lat: float, lon: float) -> tuple[float, float]:
    """(metros ao longo do traçado, distância até o traçado em metros)."""
    c, acc = t.coords, _acumulado(t)
    kx = 111_320 * math.cos(math.radians(lat))
    ky = 110_540
    melhor = (0.0, float("inf"))
    for i in range(0, len(c) - 2, 2):
        ax, ay = c[i + 1] * kx, c[i] * ky
        bx, by = c[i + 3] * kx, c[i + 2] * ky
        px, py = lon * kx, lat * ky
        dx, dy = bx - ax, by - ay
        seg = dx * dx + dy * dy
        f = 0.0 if seg == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg))
        qx, qy = ax + f * dx, ay + f * dy
        d = math.hypot(px - qx, py - qy)
        if d < melhor[1]:
            melhor = (acc[i // 2] + f * (acc[i // 2 + 1] - acc[i // 2]), d)
    return melhor


def _ritmo_kmh(rastro_m: list[tuple[int, float]]) -> float:
    """Ritmo recente a partir de (t, metros no traçado) dos últimos 10 min."""
    if len(rastro_m) >= 2:
        (t0, m0), (t1, m1) = rastro_m[0], rastro_m[-1]
        if t1 - t0 >= 120 and m1 > m0:
            return max(8.0, min(35.0, (m1 - m0) / (t1 - t0) * 3.6))
    return 15.0


class PrevisaoAoVivo:
    def __init__(self, linhas_destaque: list[str]) -> None:
        self.linhas_destaque = linhas_destaque

    def linhas(self) -> list[LinhaDemo]:
        nomes = {}
        for t in gtfs.tracados.values():
            nomes.setdefault(t.linha, t.nome_linha)
        ordem = self.linhas_destaque + sorted(k for k in nomes if k not in self.linhas_destaque)
        return [LinhaDemo(linha=k, nome=nomes[k], pontos=[]) for k in ordem if k in nomes]

    def pontos(self, linha: str) -> LinhaDemo | None:
        tracados = gtfs.tracados_da_linha(linha)
        if not tracados:
            return None
        vistos, pontos = set(), []
        for t in tracados:
            for p in t.paradas:
                if (p.stop_id, t.destino) not in vistos:
                    vistos.add((p.stop_id, t.destino))
                    pontos.append(Ponto(stop_id=p.stop_id, stop_name=p.nome, sentido=t.destino, lat=p.lat, lon=p.lon))
        return LinhaDemo(linha=linha, nome=tracados[0].nome_linha, pontos=pontos)

    def prever(self, linha: str, stop_id: str, agora: datetime) -> Previsao | None:
        agora = datetime.now(UTC)  # previsão ao vivo usa o relógio real
        candidatos = []
        nome_ponto = stop_id
        for t in gtfs.tracados_da_linha(linha):
            idx = next((i for i, p in enumerate(t.paradas) if p.stop_id == stop_id), None)
            if idx is None:
                continue
            p = t.paradas[idx]
            nome_ponto = p.nome
            alvo_m, _ = projetar(t, p.lat, p.lon)
            for v in frota.veiculos_da_linha(linha, max_idade_s=300):
                if v["shape_id"] != t.shape_id:
                    continue
                veic_m, fora_m = projetar(t, v["lat"], v["lon"])
                falta = alvo_m - veic_m
                if fora_m > 300 or falta < -50:
                    continue  # fora do trajeto ou já passou do ponto
                rastro = [(pt, projetar(t, la, lo)[0]) for pt, la, lo in frota.rastro(v["id_veiculo"], 600)]
                kmh = _ritmo_kmh(rastro)
                # desconta o tempo desde a última posição: o ônibus já andou um pouco
                minutos = max(0.3, max(0.0, falta) / (kmh / 3.6) / 60 - v["idade_s"] / 60)
                sigma = 0.12 + 0.025 * math.sqrt(max(0.0, falta) / 1000)
                quantis = [round(max(0.2, minutos * math.exp(sigma * z)), 2) for z in _Z]
                candidatos.append(
                    PrevisaoVeiculo(
                        id_veiculo=v["id_veiculo"],
                        linha=linha,
                        destino=t.destino,
                        stop_id=stop_id,
                        chegada_p50=agora + timedelta(minutes=(quantis[9] + quantis[10]) / 2),
                        chegada_p10=agora + timedelta(minutes=quantis[2]),
                        chegada_p90=agora + timedelta(minutes=quantis[17]),
                        quantis_min=quantis,
                    )
                )
        if not gtfs.tracados_da_linha(linha):
            return None
        candidatos.sort(key=lambda c: c.chegada_p50)
        return Previsao(agora=agora, linha=linha, stop_id=stop_id, stop_name=nome_ponto, veiculos=candidatos[:3])
