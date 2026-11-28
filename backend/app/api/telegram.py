"""Bot do Telegram: o canal do passageiro. Quem responde é o agente em `agentes/passageiro.py`.

Fluxo:
    Telegram ──POST /telegram/webhook──► confere o segredo ─► responde 200 na hora
                                                   └─► em segundo plano: "digitando…" ─► agente ─► sendMessage

Variáveis de ambiente (no Railway, nunca no código):
    TELEGRAM_BOT_TOKEN        token do @BotFather
    TELEGRAM_WEBHOOK_SECRET   texto aleatório; o Telegram devolve no cabeçalho X-Telegram-Bot-Api-Secret-Token

Registrar o webhook depois do deploy:
    curl -s "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
        -d "url=https://<backend>/telegram/webhook" -d "secret_token=$TELEGRAM_WEBHOOK_SECRET"
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
from collections import OrderedDict, deque
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

log = logging.getLogger("onda.telegram")

telegram = APIRouter(prefix="/telegram", tags=["telegram"])

MAX_HISTORICO = 6  # últimas mensagens por conversa que vão para o agente
MAX_TEXTO = 4000  # o Telegram aceita até 4096 caracteres por mensagem
INTERVALO_DIGITANDO = 4.0  # a ação "digitando" some depois de ~5 s

BOAS_VINDAS = (
    "Oi! Eu sou o OONDA e digo quando o seu ônibus chega.\n\n"
    'Pergunte pela linha, por exemplo: "O 483 tá vindo?"\n'
    "Ou toque em 📍 Enviar minha localização para eu achar o ponto mais perto de você."
)
SO_TEXTO = "Por enquanto entendo texto e localização. Escreva o número da linha ou envie sua localização. 📍"
TECLADO_LOCALIZACAO = {
    "keyboard": [[{"text": "📍 Enviar minha localização", "request_location": True}]],
    "resize_keyboard": True,
    "is_persistent": True,
}

# Memória do bot (some num reinício, o que basta para a demo)
_historicos: dict[int, deque[dict[str, str]]] = {}
_travas: dict[int, asyncio.Lock] = {}
_updates_vistos: OrderedDict[int, None] = OrderedDict()  # o Telegram reenvia se demorar: ignora repetidos
_tarefas: set[asyncio.Task] = set()  # referência forte para as tarefas em segundo plano
_cliente: httpx.AsyncClient | None = None


def _token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _segredo() -> str:
    return os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()


def _http() -> httpx.AsyncClient:
    global _cliente
    if _cliente is None:
        _cliente = httpx.AsyncClient(timeout=15.0)
    return _cliente


async def chamar_telegram(metodo: str, dados: dict[str, Any]) -> None:
    """Chama a Bot API. Nunca levanta exceção: um erro de envio não pode derrubar o bot."""
    try:
        r = await _http().post(f"https://api.telegram.org/bot{_token()}/{metodo}", json=dados)
        if r.status_code != 200:
            log.warning("Telegram %s respondeu %s: %s", metodo, r.status_code, r.text[:200])
    except Exception as e:
        log.warning("falha ao chamar o Telegram (%s): %s", metodo, e)


async def enviar(chat_id: int, texto: str, teclado: dict | None = None) -> None:
    dados: dict[str, Any] = {"chat_id": chat_id, "text": texto[:MAX_TEXTO]}
    if teclado:
        dados["reply_markup"] = teclado
    await chamar_telegram("sendMessage", dados)


async def _digitando(chat_id: int) -> None:
    """Renova o "digitando…" enquanto o agente pensa (o primeiro já foi enviado)."""
    while True:
        await asyncio.sleep(INTERVALO_DIGITANDO)
        await chamar_telegram("sendChatAction", {"chat_id": chat_id, "action": "typing"})


async def _responder_agente(texto: str, lat: float | None, lon: float | None, historico: list[dict]) -> str:
    # importa aqui para o módulo carregar mesmo sem o agente configurado
    from ..agentes.passageiro import responder_passageiro

    return await responder_passageiro(texto, lat, lon, historico)


async def tratar_mensagem(msg: dict[str, Any]) -> None:
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id is None:
        return
    texto = (msg.get("text") or "").strip()
    local = msg.get("location")

    if texto.split("@")[0].lower() in ("/start", "/ajuda", "/help"):
        _historicos.pop(chat_id, None)
        await enviar(chat_id, BOAS_VINDAS, TECLADO_LOCALIZACAO)
        return
    if not texto and not local:
        await enviar(chat_id, SO_TEXTO)
        return

    lat = lon = None
    if local:
        lat, lon = local.get("latitude"), local.get("longitude")
    registro_usuario = texto or f"(enviei minha localização: {lat:.5f}, {lon:.5f})"

    # uma resposta por vez em cada conversa, para o histórico não embaralhar
    async with _travas.setdefault(chat_id, asyncio.Lock()):
        historico = _historicos.setdefault(chat_id, deque(maxlen=MAX_HISTORICO))
        await chamar_telegram("sendChatAction", {"chat_id": chat_id, "action": "typing"})
        digitando = asyncio.create_task(_digitando(chat_id))
        try:
            resposta = await _responder_agente(texto, lat, lon, list(historico))
        except Exception:  # o agente já evita exceções; isto é só a última rede de proteção
            log.exception("agente do passageiro falhou no chat %s", chat_id)
            resposta = "Desculpe, não consegui consultar a previsão agora. Tente de novo em alguns instantes."
        finally:
            digitando.cancel()
        historico.append({"role": "user", "content": registro_usuario})
        historico.append({"role": "assistant", "content": resposta})
        await enviar(chat_id, resposta)


async def _processar(update: dict[str, Any]) -> None:
    msg = update.get("message") or update.get("edited_message")
    if msg:
        try:
            await tratar_mensagem(msg)
        except Exception:
            log.exception("erro ao tratar a mensagem do Telegram")


@telegram.post("/webhook")
async def webhook(request: Request) -> dict[str, bool]:
    """Recebe as mensagens do Telegram. Responde na hora e processa em segundo plano."""
    if not _token() or not _segredo():
        raise HTTPException(503, "Bot do Telegram não configurado.")
    recebido = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(recebido.encode(), _segredo().encode()):
        raise HTTPException(403, "Segredo do webhook inválido.")

    update = await request.json()
    update_id = update.get("update_id")
    if update_id is not None:
        if update_id in _updates_vistos:
            return {"ok": True}
        _updates_vistos[update_id] = None
        while len(_updates_vistos) > 1000:
            _updates_vistos.popitem(last=False)

    tarefa = asyncio.create_task(_processar(update))
    _tarefas.add(tarefa)
    tarefa.add_done_callback(_tarefas.discard)
    return {"ok": True}


@telegram.get("/status")
def status() -> dict[str, bool]:
    """Diz se o bot está configurado no servidor (sem expor token nem segredo)."""
    return {"token_configurado": bool(_token()), "segredo_configurado": bool(_segredo())}
