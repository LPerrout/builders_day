"""Bot do Telegram do passageiro: recebe a pergunta, chama o agente do passageiro e responde.

Roda dentro do backend (mesmo processo da API), porque usa a previsão, os avisos aprovados e os
agentes que já estão em memória. Liga sozinho no `main.py` quando `TELEGRAM_BOT_TOKEN` está definido.

- Long polling (`getUpdates`), sem webhook: não precisa de URL pública nem de configurar nada no Telegram.
  Atenção: só **um** processo pode puxar as mensagens por token. Com o bot no Railway, não rode o
  backend local com o mesmo token (o Telegram responde 409 e um dos dois fica esperando).
- Texto: vai para `responder_passageiro` com as últimas 6 mensagens do chat.
- Localização: fica guardada por 30 min para o chat; se vier sozinha, já responde com o ponto mais próximo.
- `/start`: boas-vindas com o botão "Mandar minha localização".
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

log = logging.getLogger("onda.telegram")

API = "https://api.telegram.org"
ESPERA_S = 25  # long polling: o Telegram segura a conexão até chegar mensagem
VALIDADE_LOCALIZACAO_S = 30 * 60
MAX_HISTORICO = 6
MAX_TEXTO = 4000  # limite do Telegram é 4096

BOAS_VINDAS = (
    "Oi! Eu digo quando o seu ônibus chega e aviso se a linha está com problema.\n\n"
    'Mande a linha e o ponto (ex.: "o 483 no Largo da Penha") ou toque no botão abaixo para mandar '
    "sua localização e depois a linha."
)
TECLADO = {
    "keyboard": [[{"text": "📍 Mandar minha localização", "request_location": True}]],
    "resize_keyboard": True,
    "is_persistent": False,
}

Responder = Callable[[str, float | None, float | None, list[dict] | None], Awaitable[str]]


class BotTelegram:
    def __init__(
        self,
        token: str,
        responder: Responder | None = None,
        transporte: httpx.AsyncBaseTransport | None = None,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        if responder is None:
            from .agentes.passageiro import responder_passageiro

            responder = responder_passageiro
        self.responder = responder
        self._url = f"{API}/bot{token}"
        self._transporte = transporte
        self._relogio = relogio
        self._offset = 0
        self._historico: dict[int, deque[dict]] = {}
        self._localizacao: dict[int, tuple[float, float, float]] = {}  # chat → (lat, lon, quando)
        self.respostas = 0

    # ------------------------------------------------------------------ Telegram

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=ESPERA_S + 10, transport=self._transporte)

    async def _chamar(self, http: httpx.AsyncClient, metodo: str, **dados: Any) -> Any:
        r = await http.post(f"{self._url}/{metodo}", json=dados)
        corpo = r.json()
        if not corpo.get("ok"):
            raise ErroTelegram(r.status_code, corpo.get("description", ""))
        return corpo["result"]

    async def enviar(self, http: httpx.AsyncClient, chat: int, texto: str, teclado: dict | None = None) -> None:
        dados: dict[str, Any] = {"chat_id": chat, "text": texto[:MAX_TEXTO]}
        if teclado:
            dados["reply_markup"] = teclado
        await self._chamar(http, "sendMessage", **dados)

    # ------------------------------------------------------------------ uma mensagem

    async def tratar(self, http: httpx.AsyncClient, update: dict) -> None:
        msg = update.get("message") or update.get("edited_message")
        if not msg or "chat" not in msg:
            return
        chat = msg["chat"]["id"]
        texto = (msg.get("text") or "").strip()
        agora = self._relogio()

        if texto.startswith("/start") or texto.startswith("/ajuda"):
            await self.enviar(http, chat, BOAS_VINDAS, TECLADO)
            return

        if "location" in msg:
            loc = msg["location"]
            self._localizacao[chat] = (loc["latitude"], loc["longitude"], agora)
            if not texto:
                texto = "(mandou só a localização)"

        lat = lon = None
        guardada = self._localizacao.get(chat)
        if guardada and agora - guardada[2] <= VALIDADE_LOCALIZACAO_S:
            lat, lon = guardada[0], guardada[1]
        if not texto:
            return  # figurinha, foto etc.

        historico = self._historico.setdefault(chat, deque(maxlen=MAX_HISTORICO))
        try:
            await self._chamar(http, "sendChatAction", chat_id=chat, action="typing")
        except Exception:  # noqa: BLE001 - só o "digitando…"; não impede a resposta
            pass
        resposta = await self.responder(texto, lat, lon, list(historico))
        historico.append({"role": "user", "content": texto})
        historico.append({"role": "assistant", "content": resposta})
        await self.enviar(http, chat, resposta)
        self.respostas += 1

    # ------------------------------------------------------------------ laço

    async def puxar(self, http: httpx.AsyncClient) -> int:
        """Uma rodada de `getUpdates`. Devolve quantas mensagens tratou."""
        updates = await self._chamar(
            http, "getUpdates", offset=self._offset, timeout=ESPERA_S, allowed_updates=["message"]
        )
        for u in updates:
            self._offset = max(self._offset, u["update_id"] + 1)
            try:
                await self.tratar(http, u)
            except Exception:  # noqa: BLE001 - uma mensagem com problema não derruba o bot
                log.exception("erro ao responder a mensagem %s", u.get("update_id"))
        return len(updates)

    async def rodar(self) -> None:
        async with self._http() as http:
            try:
                eu = await self._chamar(http, "getMe")
                log.info("bot do Telegram ligado: @%s", eu.get("username"))
            except Exception as e:  # noqa: BLE001
                log.error("bot do Telegram não ligou (token inválido?): %s", e)
                return
            try:
                # com webhook registrado (ex.: teste com o mesmo token), o getUpdates devolve 409 para sempre
                await self._chamar(http, "deleteWebhook")
            except Exception as e:  # noqa: BLE001
                log.warning("não consegui apagar o webhook do bot: %s", e)
            while True:
                try:
                    await self.puxar(http)
                except ErroTelegram as e:
                    espera = 30 if e.status == 409 else 5
                    log.warning("Telegram recusou getUpdates (%s): %s. Tento de novo em %ss", e.status, e, espera)
                    await asyncio.sleep(espera)
                except (httpx.HTTPError, ValueError) as e:
                    log.warning("falha de rede com o Telegram (%s): %s", type(e).__name__, e)
                    await asyncio.sleep(5)
                except Exception:  # noqa: BLE001 - erro inesperado não pode desligar o bot em silêncio
                    log.exception("erro inesperado no laço do bot do Telegram")
                    await asyncio.sleep(5)


class ErroTelegram(RuntimeError):
    def __init__(self, status: int, descricao: str) -> None:
        super().__init__(descricao)
        self.status = status


def iniciar_se_configurado() -> asyncio.Task | None:
    """Chamado no `main.py`. Sem `TELEGRAM_BOT_TOKEN`, não faz nada."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return None
    return asyncio.create_task(BotTelegram(token).rodar())
