"""Recibos completos gravados no caso: cada prova pode ser aberta e conferida depois."""

import asyncio
import json

from app.agentes.critico import Critico
from app.agentes.ferramentas import Ferramentas
from app.agentes.investigador import Investigador
from app.dominio.modelos import CasoDetalhe
from tests.test_critico import caso_com_dossie, parecer
from tests.test_investigador import AGORA, cenario_buraco, final, modelo_falso, pede


def investigador(cliente, s, normal):
    return Investigador(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA)


def test_investigador_grava_o_dado_completo_de_cada_recibo():
    s, normal, caso = cenario_buraco()
    cliente, _ = modelo_falso([pede("situacao_do_tracado", {"linha": "371"}), final()])
    asyncio.run(investigador(cliente, s, normal).investigar(caso))

    assert [r.id for r in caso.recibos] == ["R1"]
    r1 = caso.recibos[0]
    assert r1.agente == "investigador" and r1.rodada == 1 and r1.ferramenta == "situacao_do_tracado"
    assert r1.argumentos == {"linha": "371"}
    assert r1.resultado["tracados"][0]["pontos_acima_do_normal"] >= 3  # o dado inteiro, não um resumo
    assert caso.dossie.provas[0].ref == "R1"  # a prova aponta para um recibo que existe no caso


def test_contestacao_gera_recibos_de_outra_rodada_sem_colidir():
    s, normal, caso = cenario_buraco()
    cliente, pedidos = modelo_falso(
        [
            pede("situacao_do_tracado", {"linha": "371"}),
            final(),
            pede("intervalos_no_ponto", {"linha": "371", "stop_id": "P03"}),
            final(provas=[{"descricao": "espera de 40 min no P03", "ref": "R2-1"}]),
        ]
    )
    inv = investigador(cliente, s, normal)
    asyncio.run(inv.investigar(caso))
    asyncio.run(inv.investigar(caso, contestacao="confira o ponto P03"))

    assert [(r.id, r.rodada) for r in caso.recibos] == [("R1", 1), ("R2-1", 2)]
    assert caso.dossie.provas[0].verificada  # a prova da 2ª rodada cita o recibo da 2ª rodada
    assert "confira o ponto P03" in pedidos[2]["messages"][1]["content"]


def test_critico_com_voto_grava_recibos_de_cada_revisao():
    s, normal, caso = caso_com_dossie()
    cliente, _ = modelo_falso([pede("situacao_do_tracado", {"linha": "371"}), parecer(), parecer(), parecer()])
    crit = Critico(cliente, "a/m", Ferramentas(s, normal, lambda: AGORA).lista(), agora=lambda: AGORA, votos=3)
    asyncio.run(crit.revisar(caso))

    criticos = [r for r in caso.recibos if r.agente == "critico"]
    assert len(criticos) == 1
    assert criticos[0].id.startswith("C") and criticos[0].id.endswith(".1")
    assert criticos[0].ferramenta == "situacao_do_tracado"


def test_recibos_vao_no_json_do_caso():
    s, normal, caso = cenario_buraco()
    cliente, _ = modelo_falso([pede("situacao_do_tracado", {"linha": "371"}), final()])
    asyncio.run(investigador(cliente, s, normal).investigar(caso))

    corpo = json.loads(caso.model_dump_json())  # o mesmo que GET /casos/{id} devolve
    assert corpo["recibos"][0]["id"] == "R1"
    assert CasoDetalhe.model_validate(corpo).recibos[0].resultado["linha"] == "371"
