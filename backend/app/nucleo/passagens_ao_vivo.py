"""Passagens por ponto calculadas ao vivo, a partir das posições reais dos ônibus.

Mesmo princípio das chegadas observadas da organização (CHEGADAS.md):
  1. cada posição é projetada no traçado da linha (metros desde o início);
  2. posição a mais de 60 m do traçado é ignorada e quebra a sequência;
  3. entre duas posições seguidas (até 180 s e até 3 km adiante), todo ponto cujo marco fica entre
     as duas distâncias ganha uma passagem, com o instante interpolado;
  4. cada ponto conta uma vez por volta; recuar mais de 400 m no traçado começa outra volta.

Diferença para o histórico: as posições do GTFS-RT chegam a cada ~30–60 s (no histórico, ~10 s),
então o intervalo máximo entre posições é maior. A passagem fica conhecida no instante do cálculo
(`conhecida_em = agora`), o que respeita a regra de corte no tempo da Sentinela.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ..agentes.passagens import Passagem
from .eta_ao_vivo import projetar
from .frota_ao_vivo import FrotaAoVivo
from .gtfs import GTFS, Tracado

MAX_FORA_M = 60
MAX_INTERVALO_S = 180
MAX_AVANCO_M = 3000
RECUO_NOVA_VOLTA_M = 400


class FonteAoVivo:
    def __init__(self, frota: FrotaAoVivo, gtfs: GTFS) -> None:
        self._frota = frota
        self._gtfs = gtfs
        self._marcos: dict[str, list[tuple[int, str, str, float]]] = {}  # shape -> (seq, stop_id, nome, metros)
        self._anterior: dict[str, tuple[int, float, str]] = {}  # veículo -> (t, metros, shape)
        self._ultimo_t: dict[str, int] = {}
        self._ultimo_seq: dict[str, tuple[str, int]] = {}  # veículo -> (shape, último ponto passado)

    def _marcos_do(self, t: Tracado) -> list[tuple[int, str, str, float]]:
        if t.shape_id not in self._marcos:
            self._marcos[t.shape_id] = [
                (i + 1, p.stop_id, p.nome, projetar(t, p.lat, p.lon)[0]) for i, p in enumerate(t.paradas)
            ]
        return self._marcos[t.shape_id]

    def novas_ate(self, agora: datetime) -> list[Passagem]:
        novas: list[Passagem] = []
        for vid, meta, rastro in self._frota.instantaneo():
            shape, linha = meta.get("shape_id"), meta.get("linha")
            tracado = self._gtfs.tracados.get(shape) if shape else None
            if not tracado or not linha or not tracado.paradas:
                continue
            desde = self._ultimo_t.get(vid, 0)
            posicoes = [p for p in rastro if p.t > desde]
            if not posicoes:
                continue
            anterior = self._anterior.get(vid)
            for pos in posicoes:
                metros, fora = projetar(tracado, pos.lat, pos.lon)
                if fora > MAX_FORA_M:
                    anterior = None  # fora do traçado: quebra a sequência
                    continue
                if anterior and anterior[2] == shape:
                    t0, m0, _ = anterior
                    if metros < m0 - RECUO_NOVA_VOLTA_M:
                        self._ultimo_seq.pop(vid, None)  # começou outra volta
                    elif 0 < pos.t - t0 <= MAX_INTERVALO_S and 0 < metros - m0 <= MAX_AVANCO_M:
                        ja = self._ultimo_seq.get(vid)
                        ultimo = ja[1] if ja and ja[0] == shape else 0
                        for seq, stop_id, nome, marco in self._marcos_do(tracado):
                            if m0 < marco <= metros and seq > ultimo:
                                instante = t0 + (marco - m0) / (metros - m0) * (pos.t - t0)
                                novas.append(
                                    Passagem(
                                        id_veiculo=vid,
                                        servico=linha,
                                        shape_id=shape,
                                        destino=tracado.destino,
                                        stop_sequence=seq,
                                        stop_id=stop_id,
                                        stop_name=nome,
                                        instante=datetime.fromtimestamp(instante, UTC),
                                        conhecida_em=agora,
                                    )
                                )
                                self._ultimo_seq[vid] = (shape, seq)
                anterior = (pos.t, metros, shape)
            self._anterior[vid] = anterior  # type: ignore[assignment]
            self._ultimo_t[vid] = posicoes[-1].t
        novas.sort(key=lambda p: p.instante)
        return novas
