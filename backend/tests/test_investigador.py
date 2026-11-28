"""Investigador e ferramentas, com um modelo falso (nenhuma chamada sai da máquina)."""

import asyncio
import json
from datetime import timedelta

import httpx

from app.agentes.ferramentas import Ferramentas
from app.agentes.investigador import Investigador
from app.agentes.llm import ClienteLLM
from app.agentes.normal import NormalHistorico
from app.agentes.sentinela import GerenciadorCasos, Sentinela
from app.dominio.modelos import NivelAviso, StatusCaso, TipoEvento
from tests.test_sentinela import T0, historico, p

AGORA = T0 + timedelta(minutes=45)


def cenario_buraco():
    normal = NormalHistorico.aprender([historico(8)])
    s = Sentinela(normal)
    hoje = [p(f"V{v}", seq, T0 + timedelta(minutes=v * 8 + seq)) for v in range(2) for seq in range(1, 6)]
    hoje.append(p("V9", 10, T0 + timedelta(minutes=40)))
    s.alimentar(hoje)
    g = GerenciadorCasos()
    caso = next(m.caso for m in g.aplicar(s.avaliar(AGORA), AGORA) if m.caso.tipo is TipoEvento.buraco)
    return s, normal, caso


def modelo_falso(respostas):
    fila = list(respostas)
    pedidos = []

    def handler(request):
        pedidos.append(json.loads(request.content))
        corpo = fila.pop(0)
        return httpx.Response(
            200,
            json={
                "model": "anthropic/falso",
                "choices": [{"message": corpo}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.0002},
            },
        )

    return ClienteLLM(chave="x", transporte=httpx.MockTransport(handler)), pedidos


def pede(nome, args):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "c1", "type": "function", "function": {"name": nome, "arguments": json.dumps(args)}}],
    }


def final(**kw):
    base = {
        "hipotese": "Buraco real depois de dois ônibus próximos.",
        "provas": [{"descricao": "5 pontos sem passagem há mais de 30 min", "ref": "R1"}],
        "alternativas": ["falha de GPS"],
        "pontos_afetados": 5,
        "lacunas": [],
        "texto_sugerido": "Linha 371 com intervalo acima do normal.",
        "nivel_sugerido": "generico",
        "confianca": 0.8,
    }
    return {"role": "assistant", "content": json.dumps(base | kw)}


def test_ferramentas_respeitam_o_que_a_sentinela_sabe():
    s, normal, _ = cenario_buraco()
    f = Ferramentas(s, normal, agora=lambda: AGORA)
    situacao = f.situacao_do_tracado("371")
    assert situacao["tracados"][0]["pontos_acima_do_normal"] >= 3
    ponto = f.intervalos_no_ponto("371", "P03")
    assert ponto["espera_atual_min"] > 30 and ponto["intervalo_normal_min"] == 8.0
    assert f.historico_do_veiculo("V1")["linha_atual"] == "371"
    assert f.veiculos_da_linha("371")["veiculos_vistos"] == 3
    assert {x.nome for x in f.lista()} >= {"situacao_do_tracado", "intervalos_no_ponto", "historico_do_veiculo"}


def test_investigador_monta_dossie_com_recibo_e_manda_ao_critico():
    s, normal, caso = cenario_buraco()
    cliente, pedidos = modelo_falso([pede("situacao_do_tracado", {"linha": "371"}), final()])
    inv = Investigador(
        cliente, "openrouter:anthropic/falso", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA
    )

    resultado = asyncio.run(inv.investigar(caso))

    assert resultado is not None and resultado.custo_usd > 0
    assert caso.status is StatusCaso.em_revisao and caso.etapa_atual == "critico"
    assert caso.dossie.provas[0].verificada
    assert caso.dossie.nivel_sugerido is NivelAviso.generico
    assert caso.dossie.modelo == "anthropic/falso"
    assert caso.confianca == 0.8
    acoes = [x.acao for x in caso.passos]
    assert "situacao_do_tracado" in acoes and "conferir_provas" in acoes
    assert "371" in pedidos[0]["messages"][1]["content"]  # o caso foi descrito para o modelo


def test_prova_inventada_deixa_o_caso_nao_verificado():
    s, normal, caso = cenario_buraco()
    cliente, _ = modelo_falso(
        [pede("situacao_do_tracado", {"linha": "371"}), final(provas=[{"descricao": "x", "ref": "gps:inventado"}])]
    )
    inv = Investigador(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA)
    asyncio.run(inv.investigar(caso))
    assert caso.status is StatusCaso.nao_verificado
    assert not caso.dossie.provas[0].verificada


def test_resposta_sem_json_nao_derruba():
    s, normal, caso = cenario_buraco()
    cliente, pedidos = modelo_falso(
        [{"role": "assistant", "content": "não sei"}, {"role": "assistant", "content": "ainda não sei"}]
    )
    inv = Investigador(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA)
    asyncio.run(inv.investigar(caso))
    assert caso.status is StatusCaso.nao_verificado
    assert caso.passos[-1].acao == "falhou"
    assert len(pedidos) == 2  # cobrou a resposta uma vez antes de desistir


def test_json_cortado_e_cobrado_uma_vez():
    s, normal, caso = cenario_buraco()
    cliente, pedidos = modelo_falso(
        [
            pede("situacao_do_tracado", {"linha": "371"}),
            {"role": "assistant", "content": '```json\n{"hipotese": "cor'},
            final(),
        ]
    )
    inv = Investigador(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA)
    asyncio.run(inv.investigar(caso))
    assert caso.status is StatusCaso.em_revisao
    assert pedidos[-1]["tool_choice"] == "none"
    assert pedidos[-1]["reasoning"] == {"effort": "low"}
