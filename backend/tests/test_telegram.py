"""Bot do Telegram com Telegram e agente falsos (nenhuma chamada sai da máquina)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.api import telegram as tg
from app.main import app

SEGREDO = "segredo-de-teste"


@pytest.fixture
def bot(monkeypatch):
    """Configura o bot e troca o Telegram e o agente por versões que só registram as chamadas."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SEGREDO)
    enviados, perguntas = [], []

    async def telegram_falso(metodo, dados):
        enviados.append((metodo, dados))

    async def agente_falso(texto, lat, lon, historico):
        perguntas.append({"texto": texto, "lat": lat, "lon": lon, "historico": historico})
        return f"resposta {len(perguntas)}"

    monkeypatch.setattr(tg, "chamar_telegram", telegram_falso)
    monkeypatch.setattr(tg, "_responder_agente", agente_falso)
    tg._historicos.clear()
    tg._updates_vistos.clear()
    return enviados, perguntas


def mensagens(enviados):
    return [d for m, d in enviados if m == "sendMessage"]


def msg(chat_id=1, **campos):
    return {"chat": {"id": chat_id}, **campos}


def test_webhook_sem_configuracao_responde_503(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    with TestClient(app) as c:
        assert c.post("/telegram/webhook", json={}).status_code == 503


def test_webhook_com_segredo_errado_responde_403(bot):
    with TestClient(app) as c:
        r = c.post("/telegram/webhook", json={"update_id": 1}, headers={"X-Telegram-Bot-Api-Secret-Token": "x"})
        assert r.status_code == 403


def test_webhook_aceita_e_ignora_update_repetido(bot, monkeypatch):
    processados = []

    async def processar(update):
        processados.append(update["update_id"])

    monkeypatch.setattr(tg, "_processar", processar)
    cab = {"X-Telegram-Bot-Api-Secret-Token": SEGREDO}
    with TestClient(app) as c:
        assert c.post("/telegram/webhook", json={"update_id": 7}, headers=cab).json() == {"ok": True}
        assert c.post("/telegram/webhook", json={"update_id": 7}, headers=cab).json() == {"ok": True}
    assert processados == [7]


def test_status_nao_expoe_segredos(bot):
    with TestClient(app) as c:
        r = c.get("/telegram/status").json()
    assert r == {"token_configurado": True, "segredo_configurado": True}


def test_start_manda_boas_vindas_com_botao_de_localizacao(bot):
    enviados, perguntas = bot
    asyncio.run(tg.tratar_mensagem(msg(text="/start")))
    (m,) = mensagens(enviados)
    assert "483" in m["text"]
    assert m["reply_markup"]["keyboard"][0][0]["request_location"] is True
    assert perguntas == []


def test_audio_ou_foto_explica_o_que_o_bot_entende(bot):
    enviados, perguntas = bot
    asyncio.run(tg.tratar_mensagem(msg(voice={"file_id": "x"})))
    assert mensagens(enviados)[0]["text"] == tg.SO_TEXTO
    assert perguntas == []


def test_texto_e_localizacao_vao_ao_agente_com_historico(bot):
    enviados, perguntas = bot

    async def conversa():
        await tg.tratar_mensagem(msg(text="o 483 tá vindo?"))
        await tg.tratar_mensagem(msg(location={"latitude": -22.84, "longitude": -43.275}))

    asyncio.run(conversa())
    assert perguntas[0] == {"texto": "o 483 tá vindo?", "lat": None, "lon": None, "historico": []}
    assert perguntas[1]["texto"] == "" and perguntas[1]["lat"] == -22.84
    assert [h["role"] for h in perguntas[1]["historico"]] == ["user", "assistant"]
    assert [m["text"] for m in mensagens(enviados)] == ["resposta 1", "resposta 2"]
    assert any(m == "sendChatAction" for m, _ in enviados)


def test_historico_guarda_so_as_ultimas_6_mensagens(bot):
    _, perguntas = bot

    async def conversa():
        for i in range(5):
            await tg.tratar_mensagem(msg(text=f"pergunta {i}"))

    asyncio.run(conversa())
    assert len(perguntas[-1]["historico"]) == tg.MAX_HISTORICO


def test_agente_com_erro_ainda_responde(bot, monkeypatch):
    enviados, _ = bot

    async def agente_quebrado(*_):
        raise RuntimeError("falhou")

    monkeypatch.setattr(tg, "_responder_agente", agente_quebrado)
    asyncio.run(tg.tratar_mensagem(msg(text="linha 999")))
    assert "Tente de novo" in mensagens(enviados)[0]["text"]
