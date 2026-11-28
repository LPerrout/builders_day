"""Painel de métricas do operador: foto atual, série no tempo, funil dos agentes, operadores e custo.

A série fica em memória (uma foto por minuto, 24 h) e, com banco, vem do Postgres no início — o
histórico sobrevive a reinícios.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import Any

from ..dominio.modelos import DecisaoHumana, StatusCaso
from .banco import foto_metricas
from .repositorio import Repositorio

UM_DIA = 24 * 60


class HistoricoMetricas:
    def __init__(self, maximo: int = UM_DIA) -> None:
        self._fotos: deque[dict[str, Any]] = deque(maxlen=maximo)

    def adicionar(self, foto: dict[str, Any]) -> None:
        self._fotos.append(foto)

    def carregar(self, fotos: list[dict[str, Any]]) -> None:
        for f in fotos:
            em = f.get("em")
            self._fotos.append({**f, "em": em.isoformat() if isinstance(em, datetime) else em})

    def desde(self, inicio: datetime) -> list[dict[str, Any]]:
        corte = inicio.isoformat()
        return [f for f in self._fotos if str(f.get("em", "")) >= corte]


def extras_operacao(estado: Any) -> dict[str, Any]:
    """Números do orquestrador e da frota que não estão no repositório."""
    extras: dict[str, Any] = {}
    o = getattr(estado, "orquestrador", None)
    if o is not None:
        s = o.stats
        extras.update(
            passagens=o.passagens_total,
            ciclos=s.ciclos,
            selecionados=s.selecionados,
            contestacoes=s.contestacoes,
            para_operador=s.para_operador,
            arquivados_pela_politica=s.arquivados_pela_politica,
            pulados_por_teto=s.pulados_por_teto,
            erros_agentes=s.erros,
        )
    try:
        from ..nucleo.frota_ao_vivo import frota

        extras["onibus_ao_vivo"] = frota.veiculos_no_ultimo_ciclo or None
    except Exception:  # noqa: BLE001
        pass
    return extras


def montar_painel(
    repo: Repositorio, agora: datetime, historico: HistoricoMetricas, extras: dict[str, Any], banco: Any, horas: int
) -> dict[str, Any]:
    casos = repo.todos_os_casos()
    atual = foto_metricas(repo, agora, extras)

    # funil: o que a Sentinela viu → o que a IA analisou → o que foi ao operador → como terminou
    status: dict[str, int] = {}
    for c in casos:
        status[c.status.value] = status.get(c.status.value, 0) + 1
    funil = {
        "detectados": len(casos),
        "investigados_pela_ia": sum(1 for c in casos if c.dossie is not None),
        "revisados_pelo_critico": sum(1 for c in casos if c.parecer is not None),
        "enviados_ao_operador": sum(1 for c in casos if c.motivo_humano),
        "decididos_pelo_operador": sum(1 for c in casos if c.decisao is not None),
        "publicados": status.get(StatusCaso.publicado.value, 0),
    }

    # por operador
    operadores: dict[str, dict[str, Any]] = {}
    for c in casos:
        d = c.decisao
        if d is None:
            continue
        o = operadores.setdefault(
            d.operador, {"operador": d.operador, "decisoes": 0, "aceitou": 0, "ajustou": 0, "rejeitou": 0, "_t": []}
        )
        o["decisoes"] += 1
        o[d.decisao.value] += 1
        o["_t"].append((d.decidido_em - c.detectado_em).total_seconds())
    por_operador = []
    for o in operadores.values():
        tempos = sorted(o.pop("_t"))
        o["mediana_ate_decisao_min"] = round(tempos[len(tempos) // 2] / 60, 1) if tempos else None
        o["concordancia"] = (o["aceitou"] + o["ajustou"]) / o["decisoes"] if o["decisoes"] else None
        por_operador.append(o)
    por_operador.sort(key=lambda o: -o["decisoes"])

    # por agente: passos, tempo e custo
    agentes: dict[str, dict[str, Any]] = {}
    for c in casos:
        for p in c.passos:
            a = agentes.setdefault(
                p.agente, {"agente": p.agente, "passos": 0, "tokens": 0, "custo_usd": 0.0, "_ms": []}
            )
            a["passos"] += 1
            a["tokens"] += p.tokens or 0
            a["custo_usd"] += p.custo_usd or 0.0
            if p.ms is not None:
                a["_ms"].append(p.ms)
    por_agente = []
    for a in agentes.values():
        ms = a.pop("_ms")
        a["ms_medio"] = round(sum(ms) / len(ms)) if ms else None
        a["custo_usd"] = round(a["custo_usd"], 4)
        por_agente.append(a)
    por_agente.sort(key=lambda a: -a["passos"])

    # linhas com mais casos
    linhas: dict[str, dict[str, Any]] = {}
    for c in casos:
        li = linhas.setdefault(c.linha, {"linha": c.linha, "casos": 0, "publicados": 0, "tipos": {}})
        li["casos"] += 1
        li["publicados"] += c.status is StatusCaso.publicado
        li["tipos"][c.tipo.value] = li["tipos"].get(c.tipo.value, 0) + 1
    top_linhas = sorted(linhas.values(), key=lambda li: -li["casos"])[:10]

    rejeicoes = [
        {"caso": c.id, "linha": c.linha, "motivo": c.decisao.motivo, "operador": c.decisao.operador}
        for c in sorted(casos, key=lambda c: c.decisao.decidido_em if c.decisao else agora, reverse=True)
        if c.decisao is not None and c.decisao.decisao is DecisaoHumana.rejeitou
    ][:10]

    return {
        "agora": agora.isoformat(),
        "atual": atual,
        "metricas": repo.metricas(agora).model_dump(mode="json"),
        "historico": historico.desde(agora - timedelta(hours=horas)),
        "status": status,
        "funil": funil,
        "por_operador": por_operador,
        "por_agente": por_agente,
        "linhas": top_linhas,
        "rejeicoes_recentes": rejeicoes,
        "banco": {
            "ligado": banco is not None,
            "ok": bool(banco and banco.ok),
            "erro": banco.ultimo_erro if banco else None,
            "gravacoes": banco.gravacoes if banco else 0,
            "gps_gravados": banco.gps_gravados if banco else 0,
        },
    }
