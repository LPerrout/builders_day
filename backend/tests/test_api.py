import csv
import io

from fastapi.testclient import TestClient

from app.entregas.csv_organizacao import COLUNAS_DECISOES, COLUNAS_EVENTOS
from app.main import app


def cliente() -> TestClient:
    return TestClient(app)


def test_health_e_relogio():
    with cliente() as c:
        assert c.get("/health").json() == {"status": "ok"}
        r = c.get("/relogio").json()
        assert r["modo"] in {"replay", "ao_vivo"}
        assert r["dados_de_exemplo"] is True


def test_fila_ordena_aberto_e_prioridade_alta_primeiro():
    with cliente() as c:
        casos = c.get("/casos").json()
        assert casos[0]["id"] == "EX-0001"
        assert casos[-1]["status"] == "arquivado"


def test_decisao_publica_aviso_e_nao_aceita_duas_vezes():
    with cliente() as c:
        r = c.post(
            "/casos/EX-0001/decisao",
            json={"decisao": "ajustou", "operador": "Daniel", "texto_final": "Linha 483 com atraso."},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "publicado"
        avisos = c.get("/avisos", params={"linha": "483"}).json()
        assert avisos and avisos[0]["texto"] == "Linha 483 com atraso."
        assert c.post("/casos/EX-0001/decisao", json={"decisao": "aceitou", "operador": "Daniel"}).status_code == 409


def test_ajustar_exige_texto():
    with cliente() as c:
        r = c.post("/casos/EX-0002/decisao", json={"decisao": "ajustou", "operador": "Ana"})
        assert r.status_code == 409


def test_exportacoes_seguem_modelo_da_organizacao():
    with cliente() as c:
        ev = list(csv.reader(io.StringIO(c.get("/export/eventos.csv").text)))
        de = list(csv.reader(io.StringIO(c.get("/export/decisoes.csv").text)))
        assert ev[0] == COLUNAS_EVENTOS
        assert de[0] == COLUNAS_DECISOES


def test_previsao_tem_20_quantis_ordenados():
    with cliente() as c:
        p = c.get("/previsao", params={"linha": "483", "stop_id": "EX-483-01"}).json()
        q = p["veiculos"][0]["quantis_min"]
        assert len(q) == 20 and q == sorted(q)
        assert c.get("/previsao", params={"linha": "999", "stop_id": "x"}).status_code == 404
