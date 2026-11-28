"""Benchmark ao vivo da previsão de chegada: congela a previsão agora e confere com a chegada real depois.

- `congelar(linha, stop_id)`: guarda a previsão de cada ônibus (P10, P50, P90) com o instante do congelamento.
  Nada é recalculado depois: o que vale é o que a plataforma disse naquele momento.
- `registrar_passagens(novas)`: as passagens que a Sentinela calcula do GPS ao vivo (o mesmo método das
  "chegadas observadas" da organização). A primeira passagem do mesmo ônibus no mesmo ponto, depois do
  congelamento, é a chegada real. Erro = real − P50.
- Sem passagem até P90 + 20 min: `sem_chegada` (o ônibus mudou de rota, recolheu ou o GPS sumiu). Fica de fora da
  taxa de acerto, mas aparece na conta.

Métrica principal: % com |erro| ≤ 2 min, a mesma régua do desafio (linha de base 41,4%, regra de bolso 46%,
meta 90%). Também: % dentro da faixa P10–P90, erro mediano, viés e acerto por horizonte.
"""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Any

LIMITE_ACERTO_S = 120
ESPERA_APOS_P90 = timedelta(minutes=20)
HORIZONTES = [(0, 5, "até 5 min"), (5, 10, "5 a 10 min"), (10, 20, "10 a 20 min"), (20, 10_000, "mais de 20 min")]
REFERENCIAS = {"linha_de_base": 0.414, "regra_de_bolso": 0.46, "meta_prefeitura": 0.90}


@dataclass
class PrevisaoCongelada:
    id: str
    lote: str  # um clique em "congelar" = um lote (vários ônibus)
    congelado_em: datetime
    linha: str
    stop_id: str
    stop_name: str
    id_veiculo: str
    destino: str
    p10: datetime
    p50: datetime
    p90: datetime
    chegada_real: datetime | None = None
    status: str = "aguardando"  # aguardando | chegou | sem_chegada
    resolvido_em: datetime | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def horizonte_min(self) -> float:
        return (self.p50 - self.congelado_em).total_seconds() / 60

    @property
    def erro_s(self) -> float | None:
        return None if self.chegada_real is None else (self.chegada_real - self.p50).total_seconds()

    def como_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("extras", None)
        d["horizonte_min"] = round(self.horizonte_min, 1)
        d["erro_s"] = None if self.erro_s is None else round(self.erro_s)
        d["acertou"] = None if self.erro_s is None else abs(self.erro_s) <= LIMITE_ACERTO_S
        d["dentro_da_faixa"] = None if self.chegada_real is None else self.p10 <= self.chegada_real <= self.p90
        return d


class Benchmark:
    def __init__(self) -> None:
        self._itens: list[PrevisaoCongelada] = []
        self._pendentes: dict[tuple[str, str], list[PrevisaoCongelada]] = {}  # (veículo, ponto) → previsões
        self._lock = threading.Lock()
        self._lotes = 0
        self.ao_mudar = None  # o banco (se houver) é avisado para gravar

    # ------------------------------------------------------------------ congelar

    def congelar(self, previsao: Any, agora: datetime) -> list[PrevisaoCongelada]:
        """Guarda a previsão de agora (objeto `Previsao` da API). Devolve o lote congelado."""
        with self._lock:
            self._lotes += 1
            lote = f"B{agora:%H%M%S}-{self._lotes:03d}"
            novos = []
            for i, v in enumerate(previsao.veiculos, start=1):
                if v.chegada_p50 <= agora:
                    continue  # já devia ter chegado: não é previsão
                item = PrevisaoCongelada(
                    id=f"{lote}.{i}",
                    lote=lote,
                    congelado_em=agora,
                    linha=previsao.linha,
                    stop_id=previsao.stop_id,
                    stop_name=previsao.stop_name,
                    id_veiculo=v.id_veiculo,
                    destino=v.destino,
                    p10=v.chegada_p10,
                    p50=v.chegada_p50,
                    p90=v.chegada_p90,
                )
                novos.append(item)
                self._itens.append(item)
                self._pendentes.setdefault((item.id_veiculo, item.stop_id), []).append(item)
        if novos and self.ao_mudar:
            self.ao_mudar()
        return novos

    def carregar(self, itens: list[PrevisaoCongelada]) -> None:
        with self._lock:
            for item in itens:
                self._itens.append(item)
                if item.status == "aguardando":
                    self._pendentes.setdefault((item.id_veiculo, item.stop_id), []).append(item)
            self._lotes = max(self._lotes, len({i.lote for i in self._itens}))

    # ------------------------------------------------------------------ conferir

    def registrar_passagens(self, passagens: list[Any]) -> int:
        """Confere as previsões pendentes com as passagens observadas. Devolve quantas foram resolvidas."""
        resolvidas = 0
        with self._lock:
            if not self._pendentes:
                return 0
            for p in passagens:
                lista = self._pendentes.get((p.id_veiculo, p.stop_id))
                if not lista:
                    continue
                for item in list(lista):
                    if p.instante > item.congelado_em:  # só passagem depois do congelamento
                        item.chegada_real, item.status, item.resolvido_em = p.instante, "chegou", p.conhecida_em
                        lista.remove(item)
                        resolvidas += 1
                if not lista:
                    del self._pendentes[(p.id_veiculo, p.stop_id)]
        if resolvidas and self.ao_mudar:
            self.ao_mudar()
        return resolvidas

    def expirar(self, agora: datetime) -> int:
        n = 0
        with self._lock:
            for chave, lista in list(self._pendentes.items()):
                for item in list(lista):
                    if agora > item.p90 + ESPERA_APOS_P90:
                        item.status, item.resolvido_em = "sem_chegada", agora
                        lista.remove(item)
                        n += 1
                if not lista:
                    del self._pendentes[chave]
        if n and self.ao_mudar:
            self.ao_mudar()
        return n

    def todos(self) -> list[PrevisaoCongelada]:
        with self._lock:
            return list(self._itens)

    # ------------------------------------------------------------------ métricas

    def resumo(self, agora: datetime) -> dict[str, Any]:
        self.expirar(agora)
        itens = self.todos()
        chegaram = [i for i in itens if i.status == "chegou"]
        erros = [i.erro_s for i in chegaram if i.erro_s is not None]

        def taxa(lista: list[PrevisaoCongelada]) -> float | None:
            e = [abs(i.erro_s) for i in lista if i.erro_s is not None]
            return sum(1 for x in e if x <= LIMITE_ACERTO_S) / len(e) if e else None

        por_horizonte = []
        for ini, fim, rotulo in HORIZONTES:
            grupo = [i for i in chegaram if ini <= i.horizonte_min < fim]
            por_horizonte.append({"horizonte": rotulo, "amostras": len(grupo), "dentro_2min": taxa(grupo)})
        por_linha: dict[str, list[PrevisaoCongelada]] = {}
        for i in chegaram:
            por_linha.setdefault(i.linha, []).append(i)

        lotes: dict[str, dict[str, Any]] = {}
        for i in sorted(itens, key=lambda x: x.congelado_em, reverse=True):
            lote = lotes.setdefault(
                i.lote,
                {
                    "lote": i.lote,
                    "congelado_em": i.congelado_em,
                    "linha": i.linha,
                    "stop_id": i.stop_id,
                    "stop_name": i.stop_name,
                    "previsoes": [],
                },
            )
            lote["previsoes"].append(i.como_dict())

        return {
            "agora": agora,
            "congeladas": len(itens),
            "aguardando": sum(1 for i in itens if i.status == "aguardando"),
            "chegaram": len(chegaram),
            "sem_chegada": sum(1 for i in itens if i.status == "sem_chegada"),
            "dentro_2min": taxa(chegaram),
            "dentro_da_faixa": (
                sum(1 for i in chegaram if i.p10 <= i.chegada_real <= i.p90) / len(chegaram) if chegaram else None
            ),
            "erro_mediano_s": round(median(abs(e) for e in erros)) if erros else None,
            "vies_s": round(sum(erros) / len(erros)) if erros else None,  # + = ônibus chegou depois do previsto
            "por_horizonte": por_horizonte,
            "por_linha": sorted(
                ({"linha": k, "amostras": len(v), "dentro_2min": taxa(v)} for k, v in por_linha.items()),
                key=lambda x: -x["amostras"],
            ),
            "referencias": REFERENCIAS,
            "lotes": list(lotes.values())[:30],
        }
