"""Ferramentas que os agentes podem chamar. O código calcula; o modelo só lê resumos.

Todas leem o estado da Sentinela (as passagens já conhecidas no instante atual do relógio),
então nenhuma ferramenta enxerga o futuro. Quando o gêmeo digital do Marcos existir, as mesmas
ferramentas ganham dados de GPS bruto (veículo sem traçado, posição, velocidade) sem mudar a
assinatura.

Cada resultado vira um recibo no laço do agente (`llm.rodar_agente`). Os horários vão em UTC
("HH:MM:SSZ") e também como "há N min", para o modelo não precisar fazer conta de fuso.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from ..servicos.repositorio import CasoNaoEncontrado, Repositorio
from .llm import Ferramenta
from .normal import NormalHistorico
from .passagens import Passagem
from .sentinela import Sentinela

MAX_ITENS = 25
MAX_PROXIMOS = 10  # pontos à frente da linha afetada considerados em `alternativas`
MIN_PONTOS_EM_COMUM = 2


def _t(t: datetime) -> str:
    return t.strftime("%H:%M:%SZ")


def _ha(agora: datetime, t: datetime) -> float:
    return round((agora - t).total_seconds() / 60, 1)


def _obj(propriedades: dict[str, dict[str, Any]], obrigatorias: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": propriedades, "required": obrigatorias, "additionalProperties": False}


TEXTO = {"type": "string"}


class Ferramentas:
    def __init__(
        self,
        sentinela: Sentinela,
        normal: NormalHistorico,
        agora: Callable[[], datetime],
        repositorio: Repositorio | None = None,
    ) -> None:
        self.sentinela = sentinela
        self.normal = normal
        self.agora = agora
        self.repositorio = repositorio

    # ------------------------------------------------------------------ consultas

    def ver_evento(self, id_caso: str) -> dict[str, Any]:
        if self.repositorio is None:
            return {"erro": "repositório indisponível"}
        try:
            c = self.repositorio.obter_caso(id_caso)
        except CasoNaoEncontrado:
            return {"erro": f"caso {id_caso} não existe"}
        return {
            "id": c.id,
            "tipo": c.tipo.value,
            "linha": c.linha,
            "sentido": c.sentido,
            "ponto": c.stop_name,
            "stop_id": c.stop_id,
            "veiculo": c.id_veiculo,
            "descricao": c.descricao,
            "evidencia_da_regra": c.evidencia_regra,
            "observado_min": c.observado_min,
            "normal_min": c.normal_min,
            "status": c.status.value,
        }

    def veiculos_da_linha(self, linha: str) -> dict[str, Any]:
        agora = self.agora()
        ultimas = sorted(self.sentinela.veiculos_da_linha(linha), key=lambda p: p.instante, reverse=True)
        return {
            "linha": linha,
            "agora": _t(agora),
            "veiculos_vistos": len(ultimas),
            "aviso": "Só aparecem veículos com traçado (shape_id). Cerca de 22% do GPS vem sem traçado e fica invisível aqui.",
            "veiculos": [
                {
                    "id_veiculo": p.id_veiculo,
                    "sentido": p.destino,
                    "ultimo_ponto": p.stop_name,
                    "stop_sequence": p.stop_sequence,
                    "passou_as": _t(p.instante),
                    "ha_min": _ha(agora, p.instante),
                }
                for p in ultimas[:MAX_ITENS]
            ],
        }

    def intervalos_no_ponto(self, linha: str, stop_id: str) -> dict[str, Any]:
        agora = self.agora()
        passagens = self.sentinela.passagens_no_ponto(linha, stop_id)
        if not passagens:
            return {"linha": linha, "stop_id": stop_id, "passagens": [], "nota": "nenhuma passagem conhecida"}
        normal = self.normal.intervalo(linha, passagens[-1].shape_id, stop_id)
        intervalos = [
            round((b.instante - a.instante).total_seconds() / 60, 1)
            for a, b in zip(passagens, passagens[1:], strict=False)
            if a.id_veiculo != b.id_veiculo
        ]
        return {
            "linha": linha,
            "ponto": passagens[-1].stop_name,
            "stop_id": stop_id,
            "agora": _t(agora),
            "passagens": [
                {
                    "id_veiculo": p.id_veiculo,
                    "sentido": p.destino,
                    "passou_as": _t(p.instante),
                    "ha_min": _ha(agora, p.instante),
                }
                for p in passagens[-8:]
            ],
            "intervalos_min": intervalos[-7:],
            "espera_atual_min": _ha(agora, passagens[-1].instante),
            "intervalo_normal_min": round(normal.minutos, 1) if normal else None,
            "amostras_do_normal": normal.amostras if normal else 0,
        }

    def situacao_do_tracado(self, linha: str, sentido: str = "") -> dict[str, Any]:
        """Para cada ponto do traçado: há quanto tempo passou o último ônibus e quanto é o normal."""
        agora = self.agora()
        saida = []
        for shape_id in self.sentinela.tracados_da_linha(linha):
            pontos = self.sentinela.pontos_do_tracado(linha, shape_id)
            if not pontos or (sentido and sentido.lower() not in pontos[0].destino.lower()):
                continue
            linhas = []
            for p in pontos:
                n = self.normal.intervalo(linha, shape_id, p.stop_id)
                espera = _ha(agora, p.instante)
                linhas.append(
                    {
                        "seq": p.stop_sequence,
                        "ponto": p.stop_name,
                        "ultimo_veiculo": p.id_veiculo,
                        "espera_min": espera,
                        "normal_min": round(n.minutos, 1) if n else None,
                        "acima_do_normal": bool(n and espera > 2.5 * n.minutos),
                    }
                )
            acima = [x for x in linhas if x["acima_do_normal"]]
            saida.append(
                {
                    "sentido": pontos[0].destino,
                    "pontos_conhecidos": len(linhas),
                    "pontos_acima_do_normal": len(acima),
                    # o traçado inteiro não cabe: manda os pontos críticos e uma amostra do resto
                    "pontos": (acima[:15] + [x for x in linhas if not x["acima_do_normal"]][:10]),
                }
            )
        return {"linha": linha, "agora": _t(agora), "tracados": saida[:4]}

    def historico_do_veiculo(self, id_veiculo: str) -> dict[str, Any]:
        """Últimas passagens do veículo e o ritmo dele contra o normal de cada trecho."""
        agora = self.agora()
        ps: list[Passagem] = sorted(self.sentinela.ultimas_do_veiculo(id_veiculo), key=lambda p: p.instante)
        if not ps:
            return {"id_veiculo": id_veiculo, "passagens": [], "nota": "veículo sem passagem conhecida"}
        trechos = []
        for a, b in zip(ps, ps[1:], strict=False):
            if b.shape_id != a.shape_id or b.stop_sequence != a.stop_sequence + 1:
                continue
            n = self.normal.tempo_trecho(a.shape_id, a.stop_id, b.stop_id)
            trechos.append(
                {
                    "de": a.stop_name,
                    "para": b.stop_name,
                    "levou_min": round((b.instante - a.instante).total_seconds() / 60, 1),
                    "normal_min": round(n.minutos, 1) if n else None,
                }
            )
        linhas_vistas = sorted({p.servico for p in ps})
        return {
            "id_veiculo": id_veiculo,
            "agora": _t(agora),
            "linha_atual": ps[-1].servico,
            "trocou_de_linha": len(linhas_vistas) > 1,
            "linhas_vistas": linhas_vistas,
            "ultima_passagem": {
                "ponto": ps[-1].stop_name,
                "passou_as": _t(ps[-1].instante),
                "ha_min": _ha(agora, ps[-1].instante),
            },
            "passagens_conhecidas": len(ps),
            "trechos_recentes": trechos[-10:],
        }

    def normal_do_trecho(self, linha: str, stop_id: str) -> dict[str, Any]:
        """Intervalo normal no ponto e tempo normal até o ponto seguinte (sábados anteriores)."""
        resultado = []
        for shape_id in self.sentinela.tracados_da_linha(linha):
            n = self.normal.intervalo(linha, shape_id, stop_id)
            if n is None:
                continue
            prox = self.normal.proximo_ponto(shape_id, stop_id)
            t = self.normal.tempo_trecho(shape_id, stop_id, prox) if prox else None
            resultado.append(
                {
                    "tracado": shape_id,
                    "intervalo_normal_min": round(n.minutos, 1),
                    "amostras": n.amostras,
                    "base": n.origem,
                    "tempo_ate_proximo_ponto_min": round(t.minutos, 1) if t else None,
                }
            )
        return {"linha": linha, "stop_id": stop_id, "normal": resultado or "sem histórico para este ponto"}

    def alternativas(self, stop_id: str, linha_afetada: str, max_resultados: int = 3) -> dict[str, Any]:
        """Outras linhas que param em `stop_id` e seguem por pelo menos 2 dos próximos pontos da linha afetada."""
        agora = self.agora()
        # próximos pontos da linha afetada depois de P, por traçado: [(stop_id, nome)]
        a_frente: list[list[tuple[str, str]]] = []
        for shape_id in self.sentinela.tracados_da_linha(linha_afetada):
            pontos = self.sentinela.pontos_do_tracado(linha_afetada, shape_id)
            seq_p = next((p.stop_sequence for p in pontos if p.stop_id == stop_id), None)
            if seq_p is None:
                continue
            a_frente.append([(p.stop_id, p.stop_name) for p in pontos if p.stop_sequence > seq_p][:MAX_PROXIMOS])

        melhores: dict[str, dict[str, Any]] = {}
        # leitura apenas: as passagens que a Sentinela já conhece, por (linha, traçado) que parou em P
        candidatos = [
            (servico, shape_id)
            for (servico, shape_id, st), lista in list(self.sentinela._ponto.items())
            if st == stop_id and servico != linha_afetada and lista
        ]
        for servico, shape_id in candidatos:
            pontos_b = {p.stop_id: p.stop_sequence for p in self.sentinela.pontos_do_tracado(servico, shape_id)}
            seq_b = pontos_b.get(stop_id)
            if seq_b is None:
                continue
            comuns: list[str] = []
            for seguintes in a_frente:
                achados = [nome for st, nome in seguintes if pontos_b.get(st, 0) > seq_b]
                if len(achados) > len(comuns):
                    comuns = achados
            if len(comuns) < MIN_PONTOS_EM_COMUM:
                continue
            ultima = self.sentinela._ponto[(servico, shape_id, stop_id)][-1]
            normal = self.normal.intervalo(servico, shape_id, stop_id)
            item: dict[str, Any] = {
                "linha": servico,
                "sentido": ultima.destino,
                "pontos_em_comum_a_frente": len(comuns),
                "proximos_pontos_em_comum": comuns[:5],
                "ultima_passagem_ha_min": _ha(agora, ultima.instante),
                "intervalo_normal_min": round(normal.minutos, 1) if normal else None,
            }
            if normal is None:
                item |= {"chega_em_min": None, "estimativa": "sem_base", "base": "sem intervalo normal conhecido"}
            else:
                previsto = ultima.instante + timedelta(minutes=normal.minutos)
                if previsto > agora:
                    item["chega_em_min"] = round((previsto - agora).total_seconds() / 60, 1)
                    item["estimativa"] = "normal"
                    item["base"] = (
                        f"última passagem às {_t(ultima.instante)} + intervalo normal de {item['intervalo_normal_min']} min"
                    )
                else:
                    item["chega_em_min"] = round(normal.minutos / 2, 1)
                    item["estimativa"] = "fraca"
                    item["base"] = (
                        f"já passou do horário esperado ({_t(previsto)}); usado metade do intervalo normal "
                        f"de {item['intervalo_normal_min']} min"
                    )
            atual = melhores.get(servico)
            if atual is None or item["pontos_em_comum_a_frente"] > atual["pontos_em_comum_a_frente"]:
                melhores[servico] = item

        ordenadas = sorted(
            melhores.values(),
            key=lambda x: (
                -x["pontos_em_comum_a_frente"],
                x["chega_em_min"] is None,
                x["chega_em_min"] or 0.0,
            ),
        )
        return {
            "stop_id": stop_id,
            "linha_afetada": linha_afetada,
            "agora": _t(agora),
            "alternativas": ordenadas[: max(0, max_resultados)],
            "nota": "Só linhas vistas com traçado neste ponto; não considera tarifa nem integração.",
        }

    def sugerir_retencao(self, linha: str, sentido: str = "") -> dict[str, Any]:
        """Estrategista: quanto segurar o ônibus de trás de um comboio, e onde. Resolve o traçado pelo sentido."""
        from dataclasses import asdict

        from .estrategista import sugerir_retencao

        agora = self.agora()
        for shape_id in self.sentinela.tracados_da_linha(linha):
            pontos = self.sentinela.pontos_do_tracado(linha, shape_id)
            if sentido and pontos and sentido.lower() not in pontos[0].destino.lower():
                continue
            s = sugerir_retencao(self.sentinela, self.normal, linha, shape_id, agora)
            if s is not None:
                d = asdict(s)
                d["intervalo_antes_min"] = list(s.intervalo_antes_min)
                d["intervalo_depois_min"] = list(s.intervalo_depois_min)
                return {"linha": linha, "sentido": pontos[0].destino if pontos else sentido, "sugestao": d}
        return {
            "linha": linha,
            "sugestao": None,
            "motivo": "Sem comboio com folga para equalizar, ou faltam passagens.",
        }

    # ------------------------------------------------------------------ para o laço do agente

    def lista(self) -> list[Ferramenta]:
        linha = {"type": "string", "description": "Código da linha, como texto (ex.: '483', 'SV774')"}
        return [
            Ferramenta(
                "ver_evento",
                "O caso detectado pela Sentinela, com a evidência da regra.",
                _obj({"id_caso": TEXTO}, ["id_caso"]),
                self.ver_evento,
            ),
            Ferramenta(
                "veiculos_da_linha",
                "Veículos da linha vistos agora: último ponto e há quanto tempo passaram nele.",
                _obj({"linha": linha}, ["linha"]),
                self.veiculos_da_linha,
            ),
            Ferramenta(
                "intervalos_no_ponto",
                "Últimas passagens da linha num ponto, intervalos entre elas e o intervalo normal.",
                _obj({"linha": linha, "stop_id": TEXTO}, ["linha", "stop_id"]),
                self.intervalos_no_ponto,
            ),
            Ferramenta(
                "situacao_do_tracado",
                "Espera atual e normal em cada ponto do traçado. Mostra se o problema se espalha pela linha.",
                _obj(
                    {"linha": linha, "sentido": {"type": "string", "description": "destino; vazio = todos"}}, ["linha"]
                ),
                self.situacao_do_tracado,
            ),
            Ferramenta(
                "historico_do_veiculo",
                "Passagens recentes de um veículo e o tempo de cada trecho contra o normal. Revela veículo lento, parado ou que trocou de linha.",
                _obj({"id_veiculo": TEXTO}, ["id_veiculo"]),
                self.historico_do_veiculo,
            ),
            Ferramenta(
                "normal_do_trecho",
                "Intervalo normal no ponto e tempo normal até o ponto seguinte, aprendidos em sábados anteriores.",
                _obj({"linha": linha, "stop_id": TEXTO}, ["linha", "stop_id"]),
                self.normal_do_trecho,
            ),
            Ferramenta(
                "alternativas",
                "Outras linhas que param neste ponto e seguem pelo mesmo trajeto, com estimativa de chegada. "
                "Use para sugerir alternativa ao passageiro num buraco.",
                _obj({"stop_id": TEXTO, "linha_afetada": linha}, ["stop_id", "linha_afetada"]),
                self.alternativas,
            ),
            Ferramenta(
                "sugerir_retencao",
                "Calcula quantos minutos segurar o ônibus de trás de um comboio, e em que ponto, para equalizar os "
                "intervalos. Use em comboio ou buraco causado por comboio, para sugerir ação ao operador.",
                _obj(
                    {"linha": linha, "sentido": {"type": "string", "description": "destino; vazio = qualquer"}},
                    ["linha"],
                ),
                self.sugerir_retencao,
            ),
        ]
