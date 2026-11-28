"""Canal de eventos ao vivo (SSE) para as telas: casos e avisos mudando."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any


class Canal:
    def __init__(self) -> None:
        self._filas: set[asyncio.Queue[str]] = set()

    def publicar(self, tipo: str, dados: dict[str, Any]) -> None:
        msg = f"event: {tipo}\ndata: {json.dumps(dados, default=str, ensure_ascii=False)}\n\n"
        for fila in list(self._filas):
            try:
                fila.put_nowait(msg)
            except asyncio.QueueFull:
                pass  # cliente lento: perde esta mensagem, a tela refaz o fetch

    async def assinar(self, heartbeat_s: float = 15.0) -> AsyncIterator[str]:
        fila: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._filas.add(fila)
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    yield await asyncio.wait_for(fila.get(), timeout=heartbeat_s)
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            self._filas.discard(fila)
