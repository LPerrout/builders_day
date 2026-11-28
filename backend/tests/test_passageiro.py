"""Agente do passageiro com modelo falso e previsão falsa (nenhuma chamada sai da máquina)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx

from app.agentes.llm import ClienteLLM
from app.agentes.passageiro import MSG_SEM_MODELO, AgentePassageiro, FerramentasPassageiro
from app.dominio.modelos import Aviso, LinhaDemo, NivelAviso, Ponto, Previsao, PrevisaoVeiculo
from app.servicos.repositorio import Repositorio
from tests.test_investigador import modelo_falso, pede

AGORA = datetime(2026, 11, 28, 17, 50, tzinfo=UTC)  # 14h50 no Rio

LINHAS = {
    "483": LinhaDemo(
        linha="483",
        nome="Penha – General Osório",
        pontos=[
            Ponto(stop_id="A1", stop_name="Largo da Penha", sentido="General Osório", lat=-22.840, lon=-43.275),
            Ponto(stop_id="A2", stop_name="Av. Brasil, km 14", sentido="General Osório", lat=-22.860, lon=-43.250),
        ],
    ),
    "629": LinhaDemo(
        linha="629",
        nome="Irajá – Saens Peña",
        pontos=[
            Ponto(stop_id="B1", stop_name="José Sombra", sentido="Saens Peña", lat=-22.830, lon=-43.330),
            Ponto(stop_id="B2", stop_name="Vicente de Carvalho", sentido="Saens Peña", lat=-22.853, lon=-43.312),
        ],
    ),
}


class PrevisaoFalsa:
    def linhas(self):
        return [LinhaDemo(linha=k, nome=v.nome, pontos=[]) for k, v in LINHAS.items()]

    def pontos(self, linha):
        return LINHAS.get(linha)

    def prever(self, linha, stop_id, agora):
        demo = LINHAS.get(linha)
        ponto = next((p for p in demo.pontos if p.stop_id == stop_id), None) if demo else None
        if ponto is None:
            return None
        v = PrevisaoVeiculo(
            id_veiculo="V1",
            linha=linha,
            destino=ponto.sentido,
            stop_id=stop_id,
            chegada_p10=agora + timedelta(minutes=2),
            chegada_p50=agora + timedelta(minutes=4),
            chegada_p90=agora + timedelta(minutes=6),
            quantis_min=[4.0] * 20,
        )
        return Previsao(agora=agora, linha=linha, stop_id=stop_id, stop_name=ponto.stop_name, veiculos=[v])


def texto(t):
    return {"role": "assistant", "content": t}


def agente(respostas, repo=None):
    cliente, pedidos = modelo_falso(respostas)
    a = AgentePassageiro(cliente, "openrouter:anthropic/falso", PrevisaoFalsa(), repo or Repositorio(), lambda: AGORA)
    return a, pedidos


def resultados_das_ferramentas(pedidos):
    """Conteúdo devolvido por cada ferramenta, como o modelo viu."""
    return [json.loads(m["content"]) for m in pedidos[-1]["messages"] if m["role"] == "tool"]


# ------------------------------------------------------------------ ferramentas (sem modelo)


def test_previsao_vem_em_faixa_no_horario_do_rio():
    f = FerramentasPassageiro(PrevisaoFalsa(), Repositorio(), lambda: AGORA)
    r = f.previsao_no_ponto("483", "A1")
    assert r["disponivel"] and r["onibus"][0]["chega_entre"] == "14h52 e 14h56"
    assert r["onibus"][0]["em_minutos"] == 4


def test_localizacao_ordena_pontos_do_mais_proximo():
    f = FerramentasPassageiro(PrevisaoFalsa(), Repositorio(), lambda: AGORA, lat=-22.852, lon=-43.311)
    r = f.pontos_da_linha("629")
    assert r["pontos"][0]["stop_id"] == "B2" and r["pontos"][0]["distancia_m"] < 200


def test_linha_que_nao_existe():
    f = FerramentasPassageiro(PrevisaoFalsa(), Repositorio(), lambda: AGORA)
    assert f.pontos_da_linha("999")["linha_existe"] is False
    assert f.buscar_linha("999")["encontrada"] is False
    assert f.buscar_linha("penha")["linhas"][0]["linha"] == "483"  # por bairro, sem acento
    assert f.previsao_no_ponto("999", "A1")["disponivel"] is False


def test_sem_alternativas_a_ferramenta_nao_aparece():
    f = FerramentasPassageiro(PrevisaoFalsa(), Repositorio(), lambda: AGORA)
    assert "alternativas" not in [x.nome for x in f.lista()]


# ------------------------------------------------------------------ laço com modelo falso


def test_483_ta_vindo_consulta_aviso_e_previsao():
    repo = Repositorio()
    repo.publicar_aviso(
        Aviso(
            id_caso="SN-1",
            linha="483",
            stop_ids=["A1"],
            texto="Linha 483 com intervalo maior que o normal.",
            nivel=NivelAviso.generico,
            publicado_em=AGORA,
            aprovado_por="op",
        )
    )
    a, pedidos = agente(
        [
            pede("pontos_da_linha", {"linha": "483"}),
            pede("avisos", {"linha": "483", "stop_id": "A1"}),
            pede("previsao", {"linha": "483", "stop_id": "A1"}),
            texto("Atenção: a 483 está com intervalo maior. O próximo chega ao Largo da Penha entre 14h52 e 14h56."),
        ],
        repo,
    )
    resp = asyncio.run(a.responder("o 483 tá vindo?"))
    assert "14h52 e 14h56" in resp
    vistos = resultados_das_ferramentas(pedidos)
    assert vistos[1]["dados"]["avisos"][0]["texto"].startswith("Linha 483")
    assert vistos[2]["dados"]["onibus"][0]["chega_entre"] == "14h52 e 14h56"
    assert "não compartilhou a localização" in pedidos[0]["messages"][1]["content"]


def test_localizacao_perto_de_ponto_da_629():
    a, pedidos = agente(
        [
            pede("pontos_da_linha", {"linha": "629"}),
            pede("previsao", {"linha": "629", "stop_id": "B2"}),
            texto("No ponto Vicente de Carvalho, o 629 chega entre 14h52 e 14h56."),
        ]
    )
    resp = asyncio.run(a.responder("quando passa o 629?", lat=-22.852, lon=-43.311))
    assert "Vicente de Carvalho" in resp
    assert resultados_das_ferramentas(pedidos)[0]["dados"]["pontos"][0]["nome"] == "Vicente de Carvalho"


def test_historico_entra_no_prompt():
    a, pedidos = agente([texto("Qual ponto você está?")])
    hist = [{"role": "user", "content": "e o 483?"}, {"role": "assistant", "content": "Em qual ponto?"}]
    asyncio.run(a.responder("perto da Penha", historico=hist))
    msg = pedidos[0]["messages"][1]["content"]
    assert "Passageiro: e o 483?" in msg and "Você: Em qual ponto?" in msg


def test_modelo_fora_do_ar_responde_com_honestidade():
    cliente = ClienteLLM(chave="x", transporte=httpx.MockTransport(lambda r: httpx.Response(500, json={"error": "x"})))
    a = AgentePassageiro(cliente, "openrouter:anthropic/falso", PrevisaoFalsa(), Repositorio(), lambda: AGORA)
    assert asyncio.run(a.responder("o 483 tá vindo?")) == MSG_SEM_MODELO


def test_sem_chave_nao_chama_o_modelo():
    a = AgentePassageiro(ClienteLLM(chave=""), "openrouter:x/y", PrevisaoFalsa(), Repositorio(), lambda: AGORA)
    assert asyncio.run(a.responder("o 483 tá vindo?")) == MSG_SEM_MODELO
