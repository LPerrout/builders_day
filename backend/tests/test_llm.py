"""Testes do cliente OpenRouter com um transporte falso (nenhuma chamada sai da máquina)."""

import asyncio
import json

import httpx
import pytest

from app.agentes.llm import (
    ClienteLLM,
    ErroLLM,
    Ferramenta,
    extrair_json,
    fornecedor,
    mesmo_fornecedor,
    recibos_validos,
    rodar_agente,
    slug,
)


def resposta(content=None, tool_calls=None, model="m/x", cost=0.001):
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": content, "tool_calls": tool_calls}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost},
        },
    )


def chamada(nome, args, id_="c1"):
    return {"id": id_, "type": "function", "function": {"name": nome, "arguments": json.dumps(args)}}


def cliente(respostas):
    pedidos = []
    fila = list(respostas)

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append(json.loads(request.content))
        r = fila.pop(0)
        return r(request) if callable(r) else r

    return ClienteLLM(chave="teste", transporte=httpx.MockTransport(handler)), pedidos


def rodar(coro):
    return asyncio.run(coro)


def test_nomes_de_modelo():
    assert slug("openrouter:openai/gpt-oss-120b") == "openai/gpt-oss-120b"
    assert fornecedor("openrouter:anthropic/claude-haiku-5.5") == "anthropic"
    assert mesmo_fornecedor("openrouter:anthropic/a", "anthropic/b")
    assert not mesmo_fornecedor("openrouter:anthropic/a", "openrouter:openai/b")


def test_conversa_simples_registra_custo_e_envia_slug():
    c, pedidos = cliente([resposta("oi")])
    r = rodar(c.conversar("openrouter:openai/gpt-oss-120b", [{"role": "user", "content": "oi"}]))
    assert r.texto == "oi" and r.custo_usd == 0.001 and r.tokens_entrada == 10
    assert pedidos[0]["model"] == "openai/gpt-oss-120b"
    assert pedidos[0]["usage"] == {"include": True}


def test_sem_chave_falha_claro():
    with pytest.raises(ErroLLM, match="OPENROUTER_API_KEY"):
        rodar(ClienteLLM(chave="").conversar("x/y", []))


def test_usa_reserva_quando_modelo_falha():
    c, pedidos = cliente([httpx.Response(500), httpx.Response(500), resposta("do reserva", model="g/r")])
    r = rodar(c.conversar("a/principal", [], reserva="g/reserva"))
    assert r.texto == "do reserva"
    assert [p["model"] for p in pedidos] == ["a/principal", "a/principal", "g/reserva"]


def test_agente_chama_ferramenta_e_ganha_recibo():
    vistos = []

    def veiculos(linha: str):
        vistos.append(linha)
        return [{"id": "V1", "parado_min": 12}]

    f = Ferramenta(
        "veiculos_da_linha", "posições", {"type": "object", "properties": {"linha": {"type": "string"}}}, veiculos
    )
    final = json.dumps({"hipotese": "retenção", "provas": [{"ref": "R1"}]})
    c, pedidos = cliente([resposta(tool_calls=[chamada("veiculos_da_linha", {"linha": "483"})]), resposta(final)])

    res = rodar(rodar_agente(c, agente="investigador", modelo="a/m", sistema="s", usuario="u", ferramentas=[f]))

    assert vistos == ["483"]
    assert res.json()["hipotese"] == "retenção"
    assert set(res.recibos) == {"R1"}
    assert recibos_validos(["R1", "R9", "gps:inventado"], res) == [True, False, False]
    assert [p.acao for p in res.passos] == ["pensou", "veiculos_da_linha", "resposta"]
    assert not res.estourou_limite
    msg_ferramenta = pedidos[1]["messages"][-1]
    assert msg_ferramenta["role"] == "tool" and '"recibo": "R1"' in msg_ferramenta["content"]


def test_agente_respeita_limite_de_chamadas():
    f = Ferramenta("x", "x", {"type": "object", "properties": {}}, lambda: {"ok": True})
    c, pedidos = cliente(
        [
            resposta(tool_calls=[chamada("x", {}, "1")]),
            resposta(tool_calls=[chamada("x", {}, "2")]),
            resposta("{}"),
        ]
    )
    res = rodar(rodar_agente(c, agente="a", modelo="a/m", sistema="s", usuario="u", ferramentas=[f], max_chamadas=1))
    assert res.chamadas_ferramenta == 1
    assert res.estourou_limite
    assert pedidos[-1]["tool_choice"] == "none"


def test_erro_na_ferramenta_vai_para_o_agente_e_nao_derruba():
    def quebra():
        raise ValueError("sem dados")

    f = Ferramenta("q", "q", {"type": "object", "properties": {}}, quebra)
    c, pedidos = cliente([resposta(tool_calls=[chamada("q", {})]), resposta("{}")])
    res = rodar(rodar_agente(c, agente="a", modelo="a/m", sistema="s", usuario="u", ferramentas=[f]))
    assert res.recibos == {}
    assert "sem dados" in pedidos[1]["messages"][-1]["content"]


def test_extrair_json_com_cerca_e_texto():
    assert extrair_json('Segue:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extrair_json('resposta {"b": [1, 2]} fim') == {"b": [1, 2]}
    with pytest.raises(ErroLLM):
        extrair_json("sem json")
