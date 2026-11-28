"""Benchmark ao vivo: previsão congelada x chegada real."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agentes.passagens import Passagem
from app.main import app
from app.servicos.benchmark import Benchmark
from tests.test_api import entrar

T = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)


def previsao(*veiculos):
    """veiculos: (id, minutos_p50); faixa P10–P90 de ±2 min."""
    return SimpleNamespace(
        linha="483",
        stop_id="P1",
        stop_name="Largo da Penha",
        veiculos=[
            SimpleNamespace(
                id_veiculo=v,
                destino="General Osório",
                chegada_p10=T + timedelta(minutes=m - 2),
                chegada_p50=T + timedelta(minutes=m),
                chegada_p90=T + timedelta(minutes=m + 2),
            )
            for v, m in veiculos
        ],
    )


def passou(veiculo, stop, minutos):
    instante = T + timedelta(minutes=minutos)
    return Passagem(veiculo, "483", "s", "d", 10, stop, "Largo da Penha", instante, instante + timedelta(seconds=40))


def test_congela_confere_com_a_chegada_real_e_calcula_a_taxa():
    b = Benchmark()
    lote = b.congelar(previsao(("A", 4), ("B", 12), ("C", 25)), T)
    assert len(lote) == 3 and all(i.status == "aguardando" for i in lote)

    # A chega 1 min depois do previsto (acerto), B 3 min depois (erro), C em outro ponto (não conta)
    assert b.registrar_passagens([passou("A", "P1", 5), passou("B", "P1", 15), passou("C", "OUTRO", 20)]) == 2
    r = b.resumo(T + timedelta(minutes=16))
    assert (r["chegaram"], r["aguardando"]) == (2, 1)
    assert r["dentro_2min"] == 0.5
    assert r["dentro_da_faixa"] == 0.5  # A dentro de P10–P90, B fora
    assert r["vies_s"] == 120  # (+60 + 180) / 2: chegam depois do previsto
    assert r["por_horizonte"][0] == {"horizonte": "até 5 min", "amostras": 1, "dentro_2min": 1.0}


def test_passagem_antes_do_congelamento_nao_conta_e_sem_chegada_expira():
    b = Benchmark()
    b.congelar(previsao(("A", 4)), T)
    assert b.registrar_passagens([passou("A", "P1", -1)]) == 0  # passou antes de congelar
    r = b.resumo(T + timedelta(minutes=4 + 2 + 21))  # P90 + 20 min sem passagem
    assert r["sem_chegada"] == 1 and r["chegaram"] == 0 and r["dentro_2min"] is None


def test_previsao_que_ja_devia_ter_chegado_nao_e_congelada():
    b = Benchmark()
    assert b.congelar(previsao(("A", 0), ("B", 3)), T)[0].id_veiculo == "B"


def test_api_congela_e_mostra_no_painel():
    with TestClient(app) as c:
        h = entrar(c)
        r = c.post("/benchmark/congelar", headers=h, json={"linha": "483", "stop_id": "EX-483-01"})
        assert r.status_code == 200 and r.json()["previsoes"]
        assert c.post("/benchmark/congelar", headers=h, json={"linha": "999", "stop_id": "x"}).status_code == 404
        painel = c.get("/benchmark", headers=h).json()
        assert painel["congeladas"] >= 1 and painel["referencias"]["meta_prefeitura"] == 0.9
        assert c.post("/benchmark/congelar", json={"linha": "483", "stop_id": "EX-483-01"}).status_code == 401
