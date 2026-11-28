"""Crítico com um modelo falso (nenhuma chamada sai da máquina)."""

import asyncio
import json

from app.agentes.critico import Critico
from app.agentes.ferramentas import Ferramentas
from app.dominio.modelos import Dossie, NivelAviso, PassoAgente, Prova, StatusCaso, Veredito
from tests.test_investigador import AGORA, cenario_buraco, modelo_falso, pede


def parecer(**kw):
    base = {"veredito": "confirma", "confianca": 0.85, "motivos": "As provas sustentam.", "furo_encontrado": None}
    return {"role": "assistant", "content": json.dumps(base | kw)}


def caso_com_dossie():
    s, normal, caso = cenario_buraco()
    caso.dossie = Dossie(
        hipotese="Buraco real depois de dois ônibus próximos.",
        provas=[Prova(descricao="5 pontos sem passagem", ref="R1", verificada=True)],
        alternativas=["falha de GPS"],
        texto_sugerido="Linha 371 com intervalo acima do normal.",
        nivel_sugerido=NivelAviso.generico,
        modelo="anthropic/falso",
    )
    caso.status = StatusCaso.em_revisao
    return s, normal, caso


def critico(cliente, s, normal):
    return Critico(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA, votos=1)


def test_confirma_com_uma_consulta():
    s, normal, caso = caso_com_dossie()
    cliente, _ = modelo_falso([pede("situacao_do_tracado", {"linha": "371"}), parecer()])

    resultado = asyncio.run(critico(cliente, s, normal).revisar(caso))

    assert resultado is not None
    assert caso.parecer.veredito is Veredito.confirma
    # uma revisão só: nada a medir, confiança fica 0.5 (vai ao operador); a declarada fica para auditoria
    assert caso.parecer.confianca == 0.5 and caso.parecer.confianca_declarada == 0.85
    assert caso.confianca == 0.5
    assert caso.parecer.modelo == "anthropic/falso" and caso.parecer.avaliado_em == AGORA
    assert caso.status is StatusCaso.em_revisao and caso.etapa_atual is None
    passos = [x for x in caso.passos if x.agente == "critico"]
    assert passos and "C1" in resultado.recibos and any("[C1]" in x.resumo for x in passos)


def test_derruba_sem_ferramentas():
    s, normal, caso = caso_com_dossie()
    cliente, pedidos = modelo_falso([parecer(veredito="derruba", confianca=0.1, furo_encontrado="comboio")])
    asyncio.run(critico(cliente, s, normal).revisar(caso))
    assert caso.parecer.veredito is Veredito.derruba
    assert caso.parecer.furo_encontrado == "comboio"
    assert len(pedidos) == 1


def test_veredito_desconhecido_pede_mais_prova():
    s, normal, caso = caso_com_dossie()
    cliente, _ = modelo_falso([parecer(veredito="talvez", confianca=1.7)])
    asyncio.run(critico(cliente, s, normal).revisar(caso))
    assert caso.parecer.veredito is Veredito.pede_mais_prova
    assert caso.parecer.confianca_declarada == 1.0  # 1.7 limitado a 1


def test_resposta_sem_json_falha_sem_parecer():
    s, normal, caso = caso_com_dossie()
    cliente, pedidos = modelo_falso(
        [{"role": "assistant", "content": "não sei"}, {"role": "assistant", "content": "ainda não sei"}]
    )
    asyncio.run(critico(cliente, s, normal).revisar(caso))
    assert caso.parecer is None
    assert caso.passos[-1].agente == "critico" and caso.passos[-1].acao == "falhou"
    assert caso.etapa_atual is None and len(pedidos) == 2


def test_confianca_ausente_falha():
    s, normal, caso = caso_com_dossie()
    cliente, _ = modelo_falso([{"role": "assistant", "content": json.dumps({"veredito": "confirma", "motivos": "x"})}])
    asyncio.run(critico(cliente, s, normal).revisar(caso))
    assert caso.parecer is None and caso.passos[-1].acao == "falhou"


def test_caso_sem_dossie_nao_chama_o_modelo():
    s, normal, caso = cenario_buraco()
    cliente, pedidos = modelo_falso([])
    resultado = asyncio.run(critico(cliente, s, normal).revisar(caso))
    assert resultado is None and caso.parecer is None
    assert caso.passos[-1].agente == "critico" and caso.passos[-1].acao == "falhou"
    assert pedidos == []


def test_mensagem_leva_o_dossie_mas_nao_os_passos_do_investigador():
    s, normal, caso = caso_com_dossie()
    caso.passos.append(
        PassoAgente(em=AGORA, agente="investigador", acao="raciocinio", resumo="o investigador pensou X")
    )
    cliente, pedidos = modelo_falso([parecer()])
    asyncio.run(critico(cliente, s, normal).revisar(caso))
    usuario = pedidos[0]["messages"][1]["content"]
    assert "Buraco real depois de dois ônibus próximos." in usuario
    assert "pensou" not in usuario
