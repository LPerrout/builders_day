"""Ferramenta `alternativas`: outras linhas no mesmo ponto que seguem pelo mesmo trajeto."""

import json
from datetime import timedelta

from app.agentes.ferramentas import Ferramentas
from app.agentes.normal import NormalHistorico
from app.agentes.sentinela import Sentinela
from tests.test_sentinela import ONTEM, T0, historico, p

AGORA = T0 + timedelta(minutes=30)


def _historico_linha(servico: str, shape: str, intervalo: float, pontos: int) -> list:
    return [
        p(f"{servico}H{v}", s, ONTEM + timedelta(minutes=v * intervalo + (s - 1) * 2), servico, shape)
        for v in range(10)
        for s in range(1, pontos + 1)
    ]


def cenario(ultima_b_min: float = 25.0) -> Ferramentas:
    """Linha 371 (afetada) vai de P01 a P08. B (500) cobre P02..P06, C (600) cruza só em P02 e P03,
    D (700) cruza em P02 e vai para trás/outro lado (P20, P21)."""
    normal = NormalHistorico.aprender(
        [
            historico(8, pontos=8),
            _historico_linha("500", "sb", 10, 6),
            _historico_linha("600", "sc", 10, 3),
        ]
    )
    s = Sentinela(normal)
    s.alimentar(p("A0", seq, T0 + timedelta(minutes=seq)) for seq in range(1, 9))
    s.alimentar(p("B0", seq, T0 + timedelta(minutes=ultima_b_min + seq - 2), "500", "sb") for seq in range(2, 7))
    s.alimentar(p("C0", seq, T0 + timedelta(minutes=20 + seq), "600", "sc") for seq in range(2, 4))
    return Ferramentas(s, normal, agora=lambda: AGORA)


def test_linha_com_pontos_em_comum_a_frente_aparece():
    r = cenario().alternativas("P02", "371")
    assert [a["linha"] for a in r["alternativas"]] == ["500"]
    b = r["alternativas"][0]
    assert b["pontos_em_comum_a_frente"] == 4  # P03..P06
    assert b["proximos_pontos_em_comum"][:3] == ["Ponto 3", "Ponto 4", "Ponto 5"]
    assert len(b["proximos_pontos_em_comum"]) <= 5
    assert b["intervalo_normal_min"] == 10.0
    # última em P02 há 5 min + normal de 10 min => chega em 5 min
    assert b["ultima_passagem_ha_min"] == 5.0
    assert b["chega_em_min"] == 5.0
    assert b["estimativa"] == "normal"
    assert "intervalo normal" in b["base"]


def test_linha_que_so_cruza_no_ponto_nao_aparece():
    r = cenario().alternativas("P02", "371")
    assert "600" not in [a["linha"] for a in r["alternativas"]]  # só 1 ponto em comum (P03)


def test_linha_afetada_nunca_aparece():
    r = cenario().alternativas("P02", "371")
    assert "371" not in [a["linha"] for a in r["alternativas"]]


def test_estimativa_fraca_quando_a_chegada_prevista_ja_passou():
    r = cenario(ultima_b_min=5.0).alternativas("P02", "371")  # P02 às 08 min + 10 = 18 < 30 (agora)
    b = r["alternativas"][0]
    assert b["estimativa"] == "fraca"
    assert b["chega_em_min"] == 5.0  # metade do intervalo normal
    assert "metade" in b["base"]


def test_ponto_sem_outras_linhas_devolve_lista_vazia():
    r = cenario().alternativas("P08", "371")
    assert r["alternativas"] == []
    assert r["nota"]


def test_limite_de_resultados_e_ordenacao():
    f = cenario()
    # E (800) tem 2 pontos em comum e chega antes, mas B tem mais pontos em comum e deve vir primeiro
    f.sentinela.alimentar(p("E0", seq, T0 + timedelta(minutes=27 + seq), "800", "se") for seq in range(2, 5))
    todas = f.alternativas("P02", "371")["alternativas"]
    assert [a["linha"] for a in todas] == ["500", "800"]
    assert todas[0]["pontos_em_comum_a_frente"] > todas[1]["pontos_em_comum_a_frente"]
    assert [a["linha"] for a in f.alternativas("P02", "371", max_resultados=1)["alternativas"]] == ["500"]


def test_ferramenta_registrada_e_resultado_serializavel():
    f = cenario()
    ferramenta = next(x for x in f.lista() if x.nome == "alternativas")
    assert set(ferramenta.parametros["required"]) == {"stop_id", "linha_afetada"}
    r = ferramenta.funcao(stop_id="P02", linha_afetada="371")
    json.dumps(r)
    assert r["stop_id"] == "P02" and r["linha_afetada"] == "371"
    assert {"linha", "sentido", "chega_em_min", "estimativa"} <= set(r["alternativas"][0])
