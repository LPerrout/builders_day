"""Aprendiz com modelo falso (nenhuma chamada sai da máquina)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx

from app.agentes.aprendiz import MAX_REGRAS_ATIVAS, Aprendiz, regras_para_prompt
from app.agentes.llm import ClienteLLM
from app.dominio.modelos import (
    CasoDetalhe,
    Decisao,
    DecisaoHumana,
    Dossie,
    NivelAviso,
    Parecer,
    Prioridade,
    RegraManual,
    StatusCaso,
    TipoEvento,
    Veredito,
)

T0 = datetime(2025, 11, 28, 15, 0, tzinfo=UTC)


def caso(id_, decisao=DecisaoHumana.rejeitou, texto_final=None, nivel=NivelAviso.ativo):
    return CasoDetalhe(
        id=id_,
        chave=f"buraco:006:ida:{id_}",
        tipo=TipoEvento.buraco,
        prioridade=Prioridade.media,
        status=StatusCaso.rejeitado if decisao is DecisaoHumana.rejeitou else StatusCaso.publicado,
        linha="006",
        titulo="Buraco na linha 006",
        detectado_em=T0,
        atualizado_em=T0,
        confianca=0.7,
        descricao="Intervalo grande.",
        evidencia_regra="gap de 20 min",
        confianca_regra=0.8,
        detector="teste",
        dossie=Dossie(
            hipotese="Buraco real",
            provas=[],
            alternativas=[],
            nivel_sugerido=nivel,
            texto_sugerido="Linha 006 atrasada.",
            modelo="m",
        ),
        parecer=Parecer(veredito=Veredito.confirma, confianca=0.9, motivos="ok", modelo="m"),
        decisao=Decisao(decisao=decisao, operador="Ana", decidido_em=T0, texto_final=texto_final),
    )


def regra(id_, texto="Regra antiga.", origem=("SN-9",), ativa=True, minutos=0):
    return RegraManual(
        id=id_, regra=texto, origem_decisoes=list(origem), ativa=ativa, criada_em=T0 + timedelta(minutes=minutos)
    )


def modelo_falso(*textos):
    fila = list(textos)
    pedidos = []

    def handler(request):
        pedidos.append(json.loads(request.content))
        texto = fila.pop(0) if len(fila) > 1 else fila[0]
        return httpx.Response(
            200,
            json={
                "model": "falso",
                "choices": [{"message": {"role": "assistant", "content": texto}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    return ClienteLLM(chave="x", transporte=httpx.MockTransport(handler)), pedidos


def resposta(*regras):
    return json.dumps({"regras": [{"regra": r, "origem": o} for r, o in regras]})


def aprender(cliente, casos, atuais=()):
    a = Aprendiz(cliente, "falso", agora=lambda: T0)
    return asyncio.run(a.aprender(list(casos), list(atuais)))


CASOS = [caso("SN-0001"), caso("SN-0002")]


def test_aprende_regra_valida():
    cliente, pedidos = modelo_falso(
        resposta(("Em buraco com poucas amostras, não sugerir aviso ativo.", ["SN-0001", "SN-0002"]))
    )
    novas = aprender(cliente, CASOS)
    assert len(pedidos) == 1
    assert [r.id for r in novas] == ["MAN-001"]
    assert novas[0].origem_decisoes == ["SN-0001", "SN-0002"]
    assert novas[0].ativa and novas[0].criada_em == T0


def test_poucas_decisoes_novas_nao_chamam_o_modelo():
    cliente, pedidos = modelo_falso(resposta())
    assert aprender(cliente, [CASOS[0]]) == []
    sem_decisao = caso("SN-0003")
    sem_decisao.decisao = None
    assert aprender(cliente, [CASOS[0], sem_decisao]) == []
    assert pedidos == []


def test_casos_ja_usados_nao_contam():
    cliente, pedidos = modelo_falso(resposta())
    assert aprender(cliente, CASOS, [regra("MAN-001", origem=("SN-0001",))]) == []
    assert pedidos == []


def test_descarta_origem_inventada_duplicada_e_longa():
    cliente, _ = modelo_falso(
        resposta(
            ("Regra com origem inventada.", ["SN-9999"]),
            ("  REGRA   antiga. ", ["SN-0001"]),
            ("x" * 281, ["SN-0001"]),
            ("Regra sem origem.", []),
            ("Regra boa.", ["SN-0002", "SN-9999"]),
        )
    )
    novas = aprender(cliente, CASOS, [regra("MAN-001")])
    assert [r.regra for r in novas] == ["Regra boa."]
    assert novas[0].origem_decisoes == ["SN-0002"]


def test_numeracao_continua():
    cliente, _ = modelo_falso(resposta(("Regra nova.", ["SN-0001"])))
    novas = aprender(cliente, CASOS, [regra("MAN-002")])
    assert [r.id for r in novas] == ["MAN-003"]


def test_resposta_sem_json_devolve_vazio():
    cliente, pedidos = modelo_falso("não sei responder")
    assert aprender(cliente, CASOS) == []
    assert len(pedidos) == 2  # a resposta foi cobrada uma vez


def test_regras_para_prompt():
    regras = [regra(f"MAN-{i:03d}", f"Regra {i}.", minutos=i) for i in range(1, 12)]
    regras.append(regra("MAN-099", "Inativa.", ativa=False, minutos=99))
    textos = regras_para_prompt(regras)
    assert len(textos) == MAX_REGRAS_ATIVAS
    assert textos[0] == "Regra 11." and "Inativa." not in textos


def test_prompt_traz_decisao_humana_e_texto_final():
    cliente, pedidos = modelo_falso(resposta())
    casos = [
        caso("SN-0001", DecisaoHumana.ajustou, texto_final="Linha 006 com intervalo maior."),
        caso("SN-0002", DecisaoHumana.aceitou),
    ]
    aprender(cliente, casos, [regra("MAN-001", "Regra existente.")])
    usuario = pedidos[0]["messages"][1]["content"]
    assert "ajustou" in usuario and "Linha 006 com intervalo maior." in usuario
    assert "Regra existente." in usuario and "SN-0002" in usuario
