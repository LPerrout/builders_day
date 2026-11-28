"""Voto de 3 revisões no Crítico (modelo falso; nenhuma chamada sai da máquina)."""

import asyncio
import json
from datetime import UTC, datetime

import httpx

from app.agentes.critico import Critico, apurar
from app.agentes.ferramentas import Ferramentas
from app.agentes.llm import ClienteLLM
from app.dominio.modelos import Parecer, StatusCaso, Veredito
from tests.test_critico import caso_com_dossie, parecer
from tests.test_investigador import AGORA, modelo_falso


def p(veredito: str, confianca: float, furo: str | None = None) -> Parecer:
    return Parecer(
        veredito=Veredito(veredito),
        confianca=confianca,
        motivos=f"motivo {veredito}",
        furo_encontrado=furo,
        modelo="openai/falso",
        avaliado_em=datetime(2026, 11, 21, 14, tzinfo=UTC),
    )


def critico3(cliente, s, normal):
    return Critico(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA, votos=3)


def test_apurar_maioria_confianca_e_a_fracao_de_votos():
    final = apurar([p("confirma", 0.7), p("derruba", 0.95), p("confirma", 0.8)])
    assert final.veredito is Veredito.confirma
    assert final.confianca == 0.67 and (final.votos_a_favor, final.votos_total) == (2, 3)
    assert final.confianca_declarada == 0.75  # mediana do que os modelos escreveram, só auditoria
    assert "2 de 3 revisões" in final.motivos


def test_apurar_unanime_e_100():
    final = apurar([p("derruba", 0.6), p("derruba", 0.7), p("derruba", 0.9)])
    assert final.confianca == 1.0


def test_apurar_revisao_que_falhou_conta_contra():
    final = apurar([p("confirma", 0.9), p("confirma", 0.9)], total=3)
    assert final.confianca == 0.67 and final.votos_total == 3


def test_apurar_sem_maioria_vira_enfraquece():
    final = apurar([p("confirma", 0.9), p("derruba", 0.9), p("pede_mais_prova", 0.4, furo="falta GPS bruto")])
    assert final.veredito is Veredito.enfraquece
    assert "discordaram" in final.motivos
    assert final.furo_encontrado == "falta GPS bruto"


def test_apurar_um_voto_nao_tem_medida():
    final = apurar([p("derruba", 0.95)])
    assert final.veredito is Veredito.derruba
    assert final.confianca == 0.5 and final.confianca_declarada == 0.95


def test_tres_revisoes_em_paralelo_e_maioria():
    s, normal, caso = caso_com_dossie()
    cliente, pedidos = modelo_falso(
        [
            parecer(veredito="confirma", confianca=0.7),
            parecer(veredito="derruba", confianca=0.95),
            parecer(veredito="confirma", confianca=0.8),
        ]
    )
    resultado = asyncio.run(critico3(cliente, s, normal).revisar(caso))

    assert len(pedidos) == 3
    assert all(x["temperature"] == 0.0 for x in pedidos)
    assert caso.parecer.veredito is Veredito.confirma
    assert caso.parecer.confianca == 0.67 and caso.confianca == 0.67
    assert caso.status is StatusCaso.em_revisao  # quem muda o status é a política
    votacao = [x for x in caso.passos if x.acao == "votacao"]
    assert len(votacao) == 1 and "→ confirma 0.67" in votacao[0].resumo
    assert resultado.custo_usd > 0 and resultado.tokens > 0


def test_uma_revisao_falha_e_as_outras_decidem():
    s, normal, caso = caso_com_dossie()
    ruim = {"role": "assistant", "content": "sem json"}
    primeiras = [parecer(veredito="derruba", confianca=0.9), ruim, parecer(veredito="derruba", confianca=0.8)]
    pedidos = []

    # as revisões rodam em paralelo: a cobrança da revisão quebrada pode chegar antes da 3ª revisão,
    # então a resposta depende do pedido, não da ordem de chegada
    def handler(request):
        corpo = json.loads(request.content)
        pedidos.append(corpo)
        cobranca = corpo["messages"][-1]["content"].startswith("Responda agora")
        msg = ruim if cobranca else primeiras.pop(0)
        return httpx.Response(
            200,
            json={
                "model": "openai/falso",
                "choices": [{"message": msg}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.0002},
            },
        )

    cliente = ClienteLLM(chave="x", transporte=httpx.MockTransport(handler))
    asyncio.run(critico3(cliente, s, normal).revisar(caso))
    assert len(pedidos) == 4  # a revisão quebrada é cobrada uma vez antes de desistir
    assert caso.parecer.veredito is Veredito.derruba
    assert "1 falharam" in next(x.resumo for x in caso.passos if x.acao == "votacao")


def test_todas_falham_deixa_parecer_vazio():
    s, normal, caso = caso_com_dossie()
    ruim = {"role": "assistant", "content": "sem json"}
    cliente, _ = modelo_falso([ruim] * 6)
    asyncio.run(critico3(cliente, s, normal).revisar(caso))
    assert caso.parecer is None
    assert caso.passos[-1].acao == "falhou"
