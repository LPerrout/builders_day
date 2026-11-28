"""Canal de eventos ao vivo (SSE) para as telas: casos e avisos mudando."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any


class Canal:
    def __init__(self) -> None:
        self._filas: dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}

    def publicar(self, tipo: str, dados: dict[str, Any]) -> None:
        """Pode ser chamado de qualquer thread (os agentes rodam em segundo plano)."""
        msg = f"event: {tipo}\ndata: {json.dumps(dados, default=str, ensure_ascii=False)}\n\n"
        for fila, laco in list(self._filas.items()):
            try:
                laco.call_soon_threadsafe(self._entregar, fila, msg)
            except RuntimeError:
                self._filas.pop(fila, None)  # laço encerrado

    @staticmethod
    def _entregar(fila: asyncio.Queue[str], msg: str) -> None:
        try:
            fila.put_nowait(msg)
        except asyncio.QueueFull:
            pass  # cliente lento: perde esta mensagem, a tela refaz o fetch

    async def assinar(self, heartbeat_s: float = 15.0) -> AsyncIterator[str]:
        fila: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._filas[fila] = asyncio.get_running_loop()
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    yield await asyncio.wait_for(fila.get(), timeout=heartbeat_s)
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            self._filas.pop(fila, None)
