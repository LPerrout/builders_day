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
