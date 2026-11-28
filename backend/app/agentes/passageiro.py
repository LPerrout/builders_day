"""Agente do passageiro: responde em português simples a quem pergunta pelo Telegram (bot do Marcos).

Uso pelo bot:

    from app.agentes.passageiro import responder_passageiro
    texto = await responder_passageiro("o 483 tá vindo?", lat=-22.84, lon=-43.27, historico=[...])

- Chama as funções internas da API (linhas, pontos, previsão, avisos), sem HTTP.
- Resposta em 2–3 frases, sempre com faixa de chegada (P10–P90) e o aviso aprovado primeiro.
- Sem ponto: pede a localização ou o nome do ponto. Sem dado: diz que não tem. Nunca inventa horário.
- Se o modelo falhar ou não houver chave, devolve uma mensagem honesta (nunca levanta exceção para o bot).
"""

from __future__ import annotations

import logging
import math
import os
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from .llm import ClienteLLM, Ferramenta, rodar_agente

log = logging.getLogger(__name__)

RIO = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
MAX_CHAMADAS = 5
PRAZO_S = 30.0
MAX_LINHAS = 8
MAX_PONTOS = 5
MAX_HISTORICO = 6  # últimas mensagens da conversa que entram no prompt

MSG_SEM_MODELO = "Desculpe, não consegui consultar a previsão agora. Tente de novo em alguns instantes."

SISTEMA = """Você atende passageiros de ônibus do Rio de Janeiro pelo Telegram, em nome da Torre de Controle da SMTR.

Regras:
- Responda em português do Brasil, em 2 ou 3 frases curtas, tom simples e cordial. Sem jargão (nada de "GPS", "shape", "stop_id", "P10").
- Use só o que as ferramentas devolverem. Nunca invente linha, ponto, horário ou aviso.
- Se houver aviso aprovado para a linha ou o ponto, diga o aviso primeiro.
- Horário de chegada sempre como faixa, com o horário do Rio que a ferramenta devolve: "entre 14h52 e 14h56". Se houver um segundo ônibus, pode citar.
- Para dar previsão você precisa da linha e do ponto. Se o passageiro mandou localização, use `pontos_da_linha` com ela e escolha o ponto mais próximo (diga o nome do ponto). Sem localização e sem ponto claro, peça a localização (o clipe → Localização) ou o nome do ponto.
- Se a linha não existir, diga que não encontrou e peça para conferir o número.
- Se a previsão vier sem ônibus, diga que não há ônibus da linha a caminho daquele ponto agora; não chute horário.
- Se houver aviso de problema e alternativas, você pode sugerir outra linha que segue pelo mesmo caminho.
"""


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def _hora(t: datetime) -> str:
    return t.astimezone(RIO).strftime("%Hh%M")


def distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    k = math.pi / 180
    x = (lon2 - lon1) * k * math.cos((lat1 + lat2) / 2 * k)
    y = (lat2 - lat1) * k
    return 6_371_000 * math.hypot(x, y)


def _obj(propriedades: dict[str, Any], obrigatorias: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": propriedades, "required": obrigatorias, "additionalProperties": False}


LINHA = {"type": "string", "description": "Código da linha, como texto (ex.: '483')"}


class FerramentasPassageiro:
    """Ferramentas do agente. `previsao` segue o `ProvedorPrevisao` (exemplo ou ao vivo)."""

    def __init__(
        self,
        previsao: Any,
        repositorio: Any,
        agora: Callable[[], datetime],
        lat: float | None = None,
        lon: float | None = None,
        ferramentas_agentes: Any = None,
    ) -> None:
        self.previsao = previsao
        self.repositorio = repositorio
        self.agora = agora
        self.lat, self.lon = lat, lon
        self.ferramentas_agentes = ferramentas_agentes  # Ferramentas da Sentinela, para `alternativas`

    def buscar_linha(self, texto: str) -> dict[str, Any]:
        alvo = _sem_acento(texto.strip())
        linhas = self.previsao.linhas()
        exatas = [lin for lin in linhas if _sem_acento(lin.linha) == alvo]
        parecidas = exatas or [lin for lin in linhas if alvo and (alvo in _sem_acento(lin.linha + " " + lin.nome))]
        if not parecidas:
            return {"encontrada": False, "mensagem": f"nenhuma linha parecida com '{texto}'"}
        return {
            "encontrada": True,
            "linhas": [{"linha": lin.linha, "nome": lin.nome} for lin in parecidas[:MAX_LINHAS]],
        }

    def pontos_da_linha(self, linha: str, nome_do_ponto: str = "") -> dict[str, Any]:
        dados = self.previsao.pontos(linha)
        if dados is None:
            return {"linha_existe": False, "mensagem": f"a linha {linha} não foi encontrada"}
        pontos = dados.pontos
        if nome_do_ponto.strip():
            alvo = _sem_acento(nome_do_ponto)
            pontos = [p for p in pontos if alvo in _sem_acento(p.stop_name)] or pontos
        itens = [
            {"stop_id": p.stop_id, "nome": p.stop_name, "sentido": p.sentido, "lat": p.lat, "lon": p.lon}
            for p in pontos
        ]
        if self.lat is not None and self.lon is not None:
            com_posicao = [i for i in itens if i["lat"] is not None and i["lon"] is not None]
            for i in com_posicao:
                i["distancia_m"] = round(distancia_m(self.lat, self.lon, i["lat"], i["lon"]))
            itens = sorted(com_posicao, key=lambda i: i["distancia_m"]) or itens
            ordem = "mais próximos da localização do passageiro primeiro"
        else:
            ordem = "ordem do trajeto (o passageiro não mandou localização)"
        for i in itens:
            i.pop("lat", None)
            i.pop("lon", None)
        return {
            "linha_existe": True,
            "linha": dados.linha,
            "nome": dados.nome,
            "ordem": ordem,
            "pontos": itens[: MAX_PONTOS * 2],
        }

    def previsao_no_ponto(self, linha: str, stop_id: str) -> dict[str, Any]:
        p = self.previsao.prever(linha, stop_id, self.agora())
        if p is None:
            return {"disponivel": False, "mensagem": "linha ou ponto sem previsão disponível"}
        return {
            "disponivel": True,
            "ponto": p.stop_name,
            "agora_rio": _hora(p.agora),
            "onibus": [
                {
                    "sentido": v.destino,
                    "chega_entre": f"{_hora(v.chegada_p10)} e {_hora(v.chegada_p90)}",
                    "mais_provavel": _hora(v.chegada_p50),
                    "em_minutos": round((v.chegada_p50 - p.agora).total_seconds() / 60),
                }
                for v in p.veiculos
            ],
        }

    def avisos(self, linha: str, stop_id: str = "") -> dict[str, Any]:
        lista = self.repositorio.avisos_ativos(linha=linha, stop_id=stop_id or None, agora=self.agora())
        return {"avisos": [{"texto": a.texto, "publicado_rio": _hora(a.publicado_em)} for a in lista[:3]]}

    def alternativas(self, linha: str, stop_id: str) -> dict[str, Any]:
        if self.ferramentas_agentes is None:
            return {"alternativas": [], "mensagem": "sem dados de alternativas agora"}
        r = self.ferramentas_agentes.alternativas(stop_id, linha)
        return {"alternativas": [{"linha": a["linha"], "sentido": a["sentido"]} for a in r.get("alternativas", [])]}

    def lista(self) -> list[Ferramenta]:
        texto = {"type": "string"}
        ferramentas = [
            Ferramenta(
                "buscar_linha",
                "Procura linhas pelo número ou por parte do nome (bairro). Use quando não tiver certeza da linha.",
                _obj({"texto": texto}, ["texto"]),
                self.buscar_linha,
            ),
            Ferramenta(
                "pontos_da_linha",
                "Pontos da linha. Com a localização do passageiro, vêm ordenados do mais próximo, com distância.",
                _obj(
                    {"linha": LINHA, "nome_do_ponto": {"type": "string", "description": "filtro opcional"}}, ["linha"]
                ),
                self.pontos_da_linha,
            ),
            Ferramenta(
                "previsao",
                "Próximos ônibus da linha no ponto, com a faixa de chegada no horário do Rio.",
                _obj({"linha": LINHA, "stop_id": texto}, ["linha", "stop_id"]),
                self.previsao_no_ponto,
            ),
            Ferramenta(
                "avisos",
                "Avisos aprovados pelo operador para a linha (e o ponto, se informado).",
                _obj({"linha": LINHA, "stop_id": texto}, ["linha"]),
                self.avisos,
            ),
        ]
        if self.ferramentas_agentes is not None:
            ferramentas.append(
                Ferramenta(
                    "alternativas",
                    "Outras linhas que passam no ponto e seguem pelo mesmo caminho. Use quando houver aviso de problema.",
                    _obj({"linha": LINHA, "stop_id": texto}, ["linha", "stop_id"]),
                    self.alternativas,
                )
            )
        return ferramentas


def _mensagem_usuario(texto: str, lat: float | None, lon: float | None, historico: list[dict] | None) -> str:
    partes = []
    if historico:
        conversa = "\n".join(
            f"{'Passageiro' if m.get('role') == 'user' else 'Você'}: {str(m.get('content', ''))[:300]}"
            for m in historico[-MAX_HISTORICO:]
        )
        partes.append(f"Conversa até agora:\n{conversa}")
    if lat is not None and lon is not None:
        partes.append("O passageiro compartilhou a localização (já está nas ferramentas).")
    else:
        partes.append("O passageiro não compartilhou a localização.")
    partes.append(f"Mensagem nova do passageiro: {texto.strip()[:500]}")
    return "\n\n".join(partes)


class AgentePassageiro:
    def __init__(
        self,
        cliente: ClienteLLM,
        modelo: str,
        previsao: Any,
        repositorio: Any,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
        ferramentas_agentes: Any = None,
        reserva: str | None = None,
    ) -> None:
        self.cliente, self.modelo, self.reserva = cliente, modelo, reserva
        self.previsao, self.repositorio, self.agora = previsao, repositorio, agora
        self.ferramentas_agentes = ferramentas_agentes
        self.ultimo = None  # ResultadoAgente da última resposta (para log e testes)

    async def responder(
        self, texto: str, lat: float | None = None, lon: float | None = None, historico: list[dict] | None = None
    ) -> str:
        if not texto.strip() and lat is None:
            return "Oi! Me diga a linha e o ponto (ou mande sua localização) que eu vejo quando o ônibus chega."
        if not self.cliente.configurado:
            return MSG_SEM_MODELO
        ferramentas = FerramentasPassageiro(
            self.previsao, self.repositorio, self.agora, lat, lon, self.ferramentas_agentes
        )
        try:
            res = await rodar_agente(
                self.cliente,
                agente="passageiro",
                modelo=self.modelo,
                sistema=SISTEMA,
                usuario=_mensagem_usuario(texto or "(mandou só a localização)", lat, lon, historico),
                ferramentas=ferramentas.lista(),
                reserva=self.reserva,
                max_chamadas=MAX_CHAMADAS,
                prazo_s=PRAZO_S,
                json_final=False,
                max_tokens=800,
                agora=self.agora,
                prefixo_recibo="P",
            )
        except Exception as e:  # o bot nunca pode cair por causa do modelo
            log.warning("agente do passageiro falhou: %s", e)
            return MSG_SEM_MODELO
        self.ultimo = res
        resposta = res.texto.strip()
        log.info("passageiro: %d consultas, US$ %.4f, %d ms", res.chamadas_ferramenta, res.custo_usd, res.ms)
        return resposta or MSG_SEM_MODELO


_agente: AgentePassageiro | None = None


def _agente_padrao() -> AgentePassageiro:
    """Monta o agente com o estado da aplicação (previsão ao vivo ou de exemplo, avisos aprovados)."""
    global _agente
    if _agente is None:
        from ..api import estado
        from ..config import config

        orq = getattr(estado, "orquestrador", None)
        _agente = AgentePassageiro(
            ClienteLLM(),
            os.getenv("PASSAGEIRO_MODEL", config.investigador_model),
            estado.previsao,
            estado.repositorio,
            ferramentas_agentes=getattr(orq, "ferramentas", None),
            reserva=config.critico_fallback,
        )
    return _agente


async def responder_passageiro(
    texto: str, lat: float | None = None, lon: float | None = None, historico: list[dict] | None = None
) -> str:
    """Resposta pronta para o Telegram. `historico`: [{"role": "user"|"assistant", "content": "..."}]."""
    return await _agente_padrao().responder(texto, lat, lon, historico)
