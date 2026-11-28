"""Persistência no PostgreSQL. Roda só com TEST_DATABASE_URL (ex.: Postgres local no Docker); no CI é pulado.

docker run -d --rm --name onda-pg -e POSTGRES_PASSWORD=teste -e POSTGRES_DB=onda -p 55432:5432 postgres:16-alpine
TEST_DATABASE_URL=postgresql://postgres:teste@localhost:55432/onda pytest tests/test_banco.py
"""

import os
from datetime import timedelta

import pytest

from app.dominio.modelos import (
    DecisaoEntrada,
    DecisaoHumana,
    Parecer,
    PassoAgente,
    RegraManual,
    StatusCaso,
    Veredito,
)
from app.servicos.banco import MOTIVO_REINICIO, Banco
from app.servicos.painel import HistoricoMetricas, montar_painel
from app.servicos.repositorio import Repositorio
from tests.test_critico import caso_com_dossie
from tests.test_investigador import AGORA

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="sem TEST_DATABASE_URL")


@pytest.fixture
def url():
    import psycopg

    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    return URL


def _caso_aguardando():
    _, _, caso = caso_com_dossie()
    caso.parecer = Parecer(veredito=Veredito.confirma, confianca=0.7, motivos="m", modelo="openai/falso")
    caso.status = StatusCaso.aguardando_operador
    caso.motivo_humano = "confiança abaixo de 85%"
    caso.passos.append(
        PassoAgente(em=AGORA, agente="critico", acao="resposta", resumo="ok", ms=900, tokens=50, custo_usd=0.001)
    )
    return caso


def _consulta(url, sql):
    import psycopg

    with psycopg.connect(url) as conn:
        return conn.execute(sql).fetchall()


def test_grava_caso_historico_passos_decisao_aviso_e_metricas(url):
    repo = Repositorio()
    banco = Banco(url, repo, extras=lambda: {"onibus_ao_vivo": 1500}, agora=lambda: AGORA)
    banco.preparar()
    caso = _caso_aguardando()
    repo.salvar_caso(caso)
    banco.sincronizar()

    assert _consulta(url, "SELECT id, status, veredito_critico, modelo_critico FROM casos") == [
        (caso.id, "aguardando_operador", "confirma", "openai/falso")
    ]
    passos = len(caso.passos)
    assert _consulta(url, "SELECT count(*) FROM passos_agente")[0][0] == passos

    repo.registrar_decisao(
        caso.id,
        DecisaoEntrada(decisao=DecisaoHumana.ajustou, texto_final="Linha 371 com atraso."),
        "daniel",
        AGORA + timedelta(minutes=3),
    )
    repo.salvar_regra(RegraManual(id="MAN-001", regra="r", origem_decisoes=[caso.id], ativa=True, criada_em=AGORA))
    banco.sincronizar()
    banco.sincronizar()  # nada mudou: não duplica nada

    assert _consulta(url, "SELECT status FROM casos")[0][0] == "publicado"
    assert [r[0] for r in _consulta(url, "SELECT status FROM casos_status_historico ORDER BY id")] == [
        "aguardando_operador",
        "publicado",
    ]
    assert _consulta(url, "SELECT count(*) FROM passos_agente")[0][0] == passos + 1  # + passo do operador
    assert _consulta(
        url, "SELECT operador, decisao, recomendacao_ia, concordou, tempo_ate_decisao_s FROM decisoes"
    ) == [
        ("daniel", "ajustou", "avisar", True, int((AGORA + timedelta(minutes=3) - caso.detectado_em).total_seconds()))
    ]
    assert _consulta(url, "SELECT texto, automatico FROM avisos") == [("Linha 371 com atraso.", False)]
    assert _consulta(url, "SELECT id FROM regras_manual") == [("MAN-001",)]
    # uma foto por minuto: a primeira (antes da decisão) vale para todo o minuto
    assert _consulta(url, "SELECT onibus_ao_vivo, decisoes_total FROM metricas_snapshot") == [(1500, 0)]
    assert _consulta(url, "SELECT decisoes FROM vw_concordancia_ia_operador") == [(1,)]


def test_reinicio_recupera_tudo_e_arquiva_o_que_estava_em_analise(url):
    repo = Repositorio()
    banco = Banco(url, repo, agora=lambda: AGORA)
    banco.preparar()
    aguardando = _caso_aguardando()
    _, _, em_analise = caso_com_dossie()
    em_analise.id = "AV-0042"
    em_analise.status = StatusCaso.investigando
    repo.salvar_caso(aguardando)
    repo.salvar_caso(em_analise)
    banco.sincronizar()

    novo_repo = Repositorio()
    novo = Banco(url, novo_repo, agora=lambda: AGORA)
    novo.preparar()
    assert novo.carregar() == 2
    assert novo_repo.obter_caso(aguardando.id).status is StatusCaso.aguardando_operador  # segue na fila do operador
    recuperado = novo_repo.obter_caso("AV-0042")
    assert recuperado.status is StatusCaso.arquivado
    assert recuperado.passos[-1].resumo == MOTIVO_REINICIO
    assert novo_repo.maior_numero("AV") == 42  # a Sentinela continua do 43

    novo.sincronizar()  # o arquivamento vai para o banco e para o histórico de status
    assert _consulta(url, "SELECT status FROM casos WHERE id = 'AV-0042'")[0][0] == "arquivado"
    assert _consulta(url, "SELECT count(*) FROM casos_status_historico WHERE caso_id = 'AV-0042'")[0][0] == 2


def test_painel_monta_funil_operadores_e_historico(url):
    repo = Repositorio()
    caso = _caso_aguardando()
    repo.salvar_caso(caso)
    repo.registrar_decisao(
        caso.id, DecisaoEntrada(decisao=DecisaoHumana.aceitou), "daniel", AGORA + timedelta(minutes=2)
    )
    hist = HistoricoMetricas()
    hist.adicionar({"em": AGORA.isoformat(), "casos_abertos": 3})
    p = montar_painel(repo, AGORA, hist, {}, None, horas=6)
    assert p["funil"]["detectados"] == 1 and p["funil"]["decididos_pelo_operador"] == 1
    assert p["por_operador"][0]["operador"] == "daniel" and p["por_operador"][0]["concordancia"] == 1.0
    assert p["historico"] == [{"em": AGORA.isoformat(), "casos_abertos": 3}]
    assert p["banco"]["ligado"] is False


def test_expiracao_do_aviso_e_decisao_sobrevivem_ao_reinicio(url):
    repo = Repositorio()
    banco = Banco(url, repo, agora=lambda: AGORA)
    banco.preparar()
    caso = _caso_aguardando()
    repo.salvar_caso(caso)
    repo.registrar_decisao(caso.id, DecisaoEntrada(decisao=DecisaoHumana.aceitou), "daniel", AGORA)
    banco.sincronizar()
    repo.expirar_avisos(caso.id, AGORA + timedelta(minutes=20), "A condição detectada terminou (Sentinela).")
    banco.sincronizar()
    assert _consulta(url, "SELECT motivo_expiracao FROM avisos")[0][0].endswith("(Sentinela).")

    novo_repo = Repositorio()
    novo = Banco(url, novo_repo, agora=lambda: AGORA)
    novo.preparar()
    novo.carregar()
    aviso = novo_repo.todos_os_avisos()[0]
    assert aviso.expirado_em == AGORA + timedelta(minutes=20)
    assert novo_repo.avisos_ativos(agora=AGORA + timedelta(minutes=21)) == []
    assert novo_repo.obter_caso(caso.id).decisao.operador == "daniel"


def test_gps_gravado_respeita_a_regra_de_nao_ver_o_futuro(url):
    from datetime import UTC, datetime

    banco = Banco(url, Repositorio(), agora=lambda: AGORA)
    banco.preparar()
    t = datetime(2026, 11, 28, 16, 20, 30, tzinfo=UTC)
    m = lambda h, mi, s: datetime(2026, 11, 28, h, mi, s, tzinfo=UTC)  # noqa: E731
    banco.gravar_gps(
        [
            ("its", "V1", "483", None, -22.9, -43.2, 20.0, m(16, 18, 10), m(16, 19, 5)),  # disponível
            ("its", "V1", "483", None, -22.8, -43.1, 22.0, m(16, 19, 40), m(16, 20, 2)),  # recebido no minuto de t
            ("its", "V2", "483", None, -22.7, -43.0, None, m(16, 20, 40), m(16, 19, 59)),  # futuro
            ("gtfs_rt", "V3", "629", None, -22.6, -43.0, None, m(16, 17, 0), m(16, 17, 30)),
        ]
    )
    assert _consulta(url, "SELECT count(*) FROM gps_gravado")[0][0] == 4
    vistos = {r["id_veiculo"]: r for r in banco.registros_disponiveis(t)}
    assert set(vistos) == {"V1", "V3"}
    assert vistos["V1"]["lat"] == -22.9  # a posição mais nova de V1 ainda não tinha chegado em t
    assert [r["id_veiculo"] for r in banco.registros_disponiveis(t, linha="629")] == ["V3"]


def test_benchmark_grava_e_volta_depois_do_reinicio(url):
    from app.servicos.benchmark import Benchmark
    from tests.test_benchmark import T as TB
    from tests.test_benchmark import passou, previsao

    repo, bench = Repositorio(), Benchmark()
    banco = Banco(url, repo, agora=lambda: AGORA)
    banco.benchmark = bench
    banco.preparar()
    bench.congelar(previsao(("A", 4), ("B", 12)), TB)
    bench.registrar_passagens([passou("A", "P1", 5)])
    banco.sincronizar()
    assert _consulta(url, "SELECT id_veiculo, status, erro_s FROM previsoes_congeladas ORDER BY id_veiculo") == [
        ("A", "chegou", 60),
        ("B", "aguardando", None),
    ]

    novo = Banco(url, Repositorio(), agora=lambda: AGORA)
    novo.preparar()
    outro = Benchmark()
    outro.carregar(novo.carregar_benchmark())
    assert outro.registrar_passagens([passou("B", "P1", 13)]) == 1  # a pendente segue sendo conferida
    assert outro.resumo(TB + timedelta(minutes=14))["chegaram"] == 2
