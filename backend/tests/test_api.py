import csv
import io

from fastapi.testclient import TestClient

from app.entregas.csv_organizacao import COLUNAS_DECISOES, COLUNAS_EVENTOS
from app.main import app


def entrar(c: TestClient) -> dict[str, str]:
    r = c.post("/auth/entrar", json={"usuario": "teste", "senha": "senha-de-teste"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_health_relogio_e_fontes_sao_publicos():
    with TestClient(app) as c:
        assert c.get("/health").json() == {"status": "ok"}
        assert c.get("/relogio").json()["dados_de_exemplo"] is True
        assert {f["id"] for f in c.get("/fontes").json()} == {"gtfs", "frota_its", "gtfs_rt", "chuva", "sentinela"}


def test_operador_exige_login():
    with TestClient(app) as c:
        assert c.get("/casos").status_code == 401
        assert c.get("/casos", headers={"Authorization": "Bearer lixo.lixo"}).status_code == 401


def test_senha_errada_e_token_adulterado():
    with TestClient(app) as c:
        assert c.post("/auth/entrar", json={"usuario": "teste", "senha": "errada"}).status_code == 401
        token = entrar(c)["Authorization"].split()[1]
        corpo, assinatura = token.split(".")
        adulterado = corpo[:-2] + ("AA" if corpo[-2:] != "AA" else "BB") + "." + assinatura
        assert c.get("/auth/eu", headers={"Authorization": f"Bearer {adulterado}"}).status_code == 401
        assert c.get("/auth/eu", headers={"Authorization": f"Bearer {token}"}).json()["usuario"] == "teste"


def test_fila_ordena_aberto_e_prioridade_alta_primeiro():
    with TestClient(app) as c:
        casos = c.get("/casos", headers=entrar(c)).json()
        assert casos[0]["id"] == "EX-0001"
        assert casos[-1]["status"] == "arquivado"


def test_decisao_registra_operador_logado_e_publica_aviso():
    with TestClient(app) as c:
        h = entrar(c)
        r = c.post(
            "/casos/EX-0001/decisao", headers=h, json={"decisao": "ajustou", "texto_final": "Linha 483 com atraso."}
        )
        assert r.status_code == 200
        assert r.json()["status"] == "publicado"
        assert r.json()["decisao"]["operador"] == "Operador de demonstração"
        avisos = c.get("/avisos", params={"linha": "483"}).json()
        assert avisos and avisos[0]["texto"] == "Linha 483 com atraso."
        assert c.post("/casos/EX-0001/decisao", headers=h, json={"decisao": "aceitou"}).status_code == 409


def test_ajustar_exige_texto():
    with TestClient(app) as c:
        r = c.post("/casos/EX-0002/decisao", headers=entrar(c), json={"decisao": "ajustou"})
        assert r.status_code == 409


def test_exportacoes_seguem_modelo_da_organizacao():
    with TestClient(app) as c:
        ev = list(csv.reader(io.StringIO(c.get("/export/eventos.csv").text)))
        de = list(csv.reader(io.StringIO(c.get("/export/decisoes.csv").text)))
        assert ev[0] == COLUNAS_EVENTOS
        assert de[0] == COLUNAS_DECISOES


def test_previsao_exemplo_tem_20_quantis_ordenados():
    with TestClient(app) as c:
        p = c.get("/previsao", params={"linha": "483", "stop_id": "EX-483-01"}).json()
        q = p["veiculos"][0]["quantis_min"]
        assert len(q) == 20 and q == sorted(q)
        assert c.get("/previsao", params={"linha": "999", "stop_id": "x"}).status_code == 404


def test_rejeitar_exige_motivo_e_registra():
    with TestClient(app) as c:
        h = entrar(c)
        assert c.post("/casos/EX-0001/decisao", headers=h, json={"decisao": "rejeitou"}).status_code == 409
        r = c.post("/casos/EX-0001/decisao", headers=h, json={"decisao": "rejeitou", "motivo": "ruído de GPS"})
        assert r.status_code == 200 and r.json()["decisao"]["motivo"] == "ruído de GPS"
        registro = c.get("/decisoes", headers=h).json()
        assert registro[0]["id_caso"] == "EX-0001" and registro[0]["motivo"] == "ruído de GPS"


def test_fila_mostra_progresso_dos_agentes_e_contador():
    with TestClient(app) as c:
        h = entrar(c)
        caso = next(x for x in c.get("/casos", headers=h).json() if x["id"] == "EX-0001")
        assert caso["progresso"][0] == "Sentinela detectou"
        assert any(e.startswith("Crítico") for e in caso["progresso"])
        assert c.get("/metricas", headers=h).json()["aguardando_operador"] >= 1


# ---------------------------------------------------------------- correções de 28/11 (card e avisos)

from datetime import UTC, datetime, timedelta  # noqa: E402

from app.api import estado  # noqa: E402
from app.dominio.modelos import Aviso, NivelAviso, PassoAgente, StatusCaso  # noqa: E402
from app.servicos.repositorio import Repositorio, consultas_por_investigacao, progresso  # noqa: E402
from tests.test_critico import caso_com_dossie  # noqa: E402

T = datetime(2026, 11, 21, 14, tzinfo=UTC)


def _passo(agente, acao, resumo="x"):
    return PassoAgente(em=T, agente=agente, acao=acao, resumo=resumo)


def _investigacao(consultas: int, recusadas: int = 0):
    passos = [_passo("investigador", "pensou", "pediu ver_evento")]
    passos += [_passo("investigador", "ver_evento", f"[R{i + 1}] {{}} → ok") for i in range(consultas)]
    passos += [_passo("investigador", "ver_evento", "{} → limite de consultas atingido") for _ in range(recusadas)]
    passos += [_passo("investigador", "resposta", "sem JSON"), _passo("investigador", "resposta", "{...}")]
    return passos


def test_card_conta_so_consultas_com_recibo():
    _, _, caso = caso_com_dossie()
    caso.passos = [
        _passo("sentinela", "regra:buraco"),
        *_investigacao(7, recusadas=2),
        _passo("recibos", "conferir_provas"),
    ]
    assert consultas_por_investigacao(caso) == [7]  # 7, não 12 (pensou + 2 respostas + 2 recusadas)
    assert "Investigador (7 consultas)" in progresso(caso)

    caso.passos += [_passo("critico", "resposta"), _passo("politica", "contestacao"), *_investigacao(5)]
    assert "Investigador (7 + 5 consultas)" in progresso(caso)


def test_motivo_do_encerramento_chega_na_fila():
    _, _, caso = caso_com_dossie()
    caso.id = "TESTE-ARQ-1"
    caso.status = StatusCaso.arquivado
    motivo = "Registrado sem operador: a revisão achou a evidência fraca, e o aviso seria de baixo impacto."
    caso.passos.append(_passo("politica", "arquivado", motivo))
    with TestClient(app) as c:
        estado.repositorio.salvar_caso(caso)
        h = entrar(c)
        resumo = next(x for x in c.get("/casos", headers=h).json() if x["id"] == "TESTE-ARQ-1")
        assert resumo["motivo_encerramento"] == motivo
        abertos = [x for x in c.get("/casos", headers=h).json() if x["status"] == "aguardando_operador"]
        assert all(x["motivo_encerramento"] is None for x in abertos)


def _aviso(id_caso: str, publicado_em: datetime) -> Aviso:
    return Aviso(
        id_caso=id_caso,
        linha="TST",
        stop_ids=[],
        texto="aviso",
        nivel=NivelAviso.generico,
        publicado_em=publicado_em,
        aprovado_por="teste",
    )


def test_aviso_some_quando_o_caso_encerra_ou_passa_de_60_min():
    repo = Repositorio()
    repo.publicar_aviso(_aviso("A", T))
    repo.publicar_aviso(_aviso("B", T))
    assert {a.id_caso for a in repo.avisos_ativos(agora=T + timedelta(minutes=5))} == {"A", "B"}

    assert repo.expirar_avisos("A", T + timedelta(minutes=10), "A condição detectada terminou (Sentinela).") == 1
    assert [a.id_caso for a in repo.avisos_ativos(agora=T + timedelta(minutes=10))] == ["B"]
    assert [a.id_caso for a in repo.avisos_ativos(agora=T + timedelta(minutes=61))] == []  # B passou de 60 min

    registro = repo.todos_os_avisos()  # expirado continua no registro, com horário e motivo
    assert len(registro) == 2
    a = next(x for x in registro if x.id_caso == "A")
    assert a.expirado_em == T + timedelta(minutes=10) and "Sentinela" in a.motivo_expiracao


def test_avisos_publico_so_mostra_ativos():
    agora = estado.relogio.agora()
    with TestClient(app) as c:
        estado.repositorio.publicar_aviso(_aviso("TESTE-AV-1", agora - timedelta(minutes=1)))
        estado.repositorio.publicar_aviso(_aviso("TESTE-AV-VELHO", agora - timedelta(minutes=90)))
        ids = {a["id_caso"] for a in c.get("/avisos", params={"linha": "TST"}).json()}
        assert ids == {"TESTE-AV-1"}
        estado.repositorio.expirar_avisos("TESTE-AV-1", agora, "A condição detectada terminou (Sentinela).")
        assert c.get("/avisos", params={"linha": "TST"}).json() == []
        assert any(a.id_caso == "TESTE-AV-1" for a in estado.repositorio.todos_os_avisos())


def test_detalhe_do_caso_encerrado_traz_o_motivo():
    _, _, caso = caso_com_dossie()
    caso.id = "TESTE-ARQ-2"
    caso.status = StatusCaso.arquivado
    caso.passos.append(
        _passo("sentinela", "encerrado", "A condição terminou antes da investigação. Arquivado com registro.")
    )
    with TestClient(app) as c:
        estado.repositorio.salvar_caso(caso)
        detalhe = c.get("/casos/TESTE-ARQ-2", headers=entrar(c)).json()
        assert detalhe["motivo_encerramento"].startswith("A condição terminou")
