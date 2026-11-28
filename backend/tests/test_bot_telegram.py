"""Bot do Telegram com Telegram falso e agente falso (nada sai da máquina)."""

import asyncio
import json

import httpx

from app.bot_telegram import BOAS_VINDAS, VALIDADE_LOCALIZACAO_S, BotTelegram


class TelegramFalso:
    def __init__(self, updates=None, status=200, ok=True):
        self.updates, self.status, self.ok = list(updates or []), status, ok
        self.pedidos = []

    def handler(self, request):
        metodo = request.url.path.rsplit("/", 1)[-1]
        dados = json.loads(request.content or b"{}")
        self.pedidos.append((metodo, dados))
        if not self.ok:
            return httpx.Response(self.status, json={"ok": False, "description": "Conflict"})
        resultado = {"getUpdates": lambda: self.updates, "getMe": lambda: {"username": "onda_bot"}}.get(metodo)
        return httpx.Response(200, json={"ok": True, "result": resultado() if resultado else True})

    def enviadas(self):
        return [d for m, d in self.pedidos if m == "sendMessage"]


class AgenteFalso:
    def __init__(self):
        self.chamadas = []

    async def __call__(self, texto, lat, lon, historico):
        self.chamadas.append((texto, lat, lon, historico))
        return f"resposta {len(self.chamadas)}"


def msg(update_id, chat=7, texto=None, loc=None):
    m = {"message_id": update_id, "chat": {"id": chat}}
    if texto is not None:
        m["text"] = texto
    if loc:
        m["location"] = {"latitude": loc[0], "longitude": loc[1]}
    return {"update_id": update_id, "message": m}


def rodada(updates, relogio=lambda: 0.0, agente=None):
    tg, agente = TelegramFalso(updates), agente or AgenteFalso()
    bot = BotTelegram("123:abc", agente, httpx.MockTransport(tg.handler), relogio=relogio)

    async def go():
        async with bot._http() as http:
            return await bot.puxar(http)

    n = asyncio.run(go())
    return bot, tg, agente, n


def test_start_manda_boas_vindas_com_botao_de_localizacao():
    _, tg, agente, _ = rodada([msg(1, texto="/start")])
    [enviada] = tg.enviadas()
    assert enviada["text"] == BOAS_VINDAS and enviada["reply_markup"]["keyboard"][0][0]["request_location"]
    assert agente.chamadas == []


def test_texto_vai_ao_agente_e_a_resposta_volta_ao_chat():
    bot, tg, agente, n = rodada([msg(10, texto="o 483 tá vindo?")])
    assert n == 1 and agente.chamadas == [("o 483 tá vindo?", None, None, [])]
    assert tg.enviadas() == [{"chat_id": 7, "text": "resposta 1"}]
    assert ("sendChatAction", {"chat_id": 7, "action": "typing"}) in tg.pedidos
    assert bot._offset == 11  # a mesma mensagem não é lida de novo


def test_localizacao_fica_guardada_para_a_proxima_pergunta():
    _, tg, agente, _ = rodada([msg(1, loc=(-22.85, -43.31)), msg(2, texto="e o 629?")])
    assert agente.chamadas[0][:3] == ("(mandou só a localização)", -22.85, -43.31)
    texto, lat, lon, hist = agente.chamadas[1]
    assert (texto, lat, lon) == ("e o 629?", -22.85, -43.31)
    assert hist[0]["role"] == "user" and hist[1] == {"role": "assistant", "content": "resposta 1"}


def test_localizacao_vencida_nao_e_usada():
    tempos = iter([0.0, VALIDADE_LOCALIZACAO_S + 1])
    _, _, agente, _ = rodada([msg(1, loc=(-22.85, -43.31)), msg(2, texto="e o 629?")], relogio=lambda: next(tempos))
    assert agente.chamadas[1][1:3] == (None, None)


def test_chats_diferentes_nao_misturam_historico():
    _, _, agente, _ = rodada([msg(1, chat=1, texto="483"), msg(2, chat=2, texto="629")])
    assert agente.chamadas[1][3] == []


def test_erro_numa_mensagem_nao_derruba_as_outras():
    class Quebra(AgenteFalso):
        async def __call__(self, texto, lat, lon, historico):
            if texto == "quebra":
                raise RuntimeError("x")
            return await super().__call__(texto, lat, lon, historico)

    bot, tg, _, n = rodada([msg(1, texto="quebra"), msg(2, texto="o 483?")], agente=Quebra())
    assert n == 2 and tg.enviadas() == [{"chat_id": 7, "text": "resposta 1"}] and bot._offset == 3


def test_sem_token_nao_liga():
    from app.bot_telegram import iniciar_se_configurado

    assert iniciar_se_configurado() is None  # conftest zera TELEGRAM_BOT_TOKEN
