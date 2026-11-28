"""Relógio único do sistema.

Toda consulta "no instante T" usa `relogio.agora()`. No replay, o tempo anda a partir de
`REPLAY_INICIO` na velocidade `REPLAY_VELOCIDADE`. Ninguém chama `datetime.now()` direto.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from ..config import Config
from ..dominio.modelos import ModoRelogio, Relogio


class RelogioSistema:
    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._modo = ModoRelogio(cfg.modo)
        self._t0_real = time.monotonic()

    @property
    def modo(self) -> ModoRelogio:
        return self._modo

    def agora(self) -> datetime:
        if self._modo is ModoRelogio.ao_vivo:
            return datetime.now(UTC)
        decorrido = (time.monotonic() - self._t0_real) * self._cfg.replay_velocidade
        return self._cfg.replay_inicio + timedelta(seconds=decorrido)

    def estado(self, dados_de_exemplo: bool) -> Relogio:
        return Relogio(
            agora=self.agora(),
            modo=self._modo,
            velocidade=1.0 if self._modo is ModoRelogio.ao_vivo else self._cfg.replay_velocidade,
            janela_replay=None if self._modo is ModoRelogio.ao_vivo else self._cfg.replay_rotulo,
            dados_de_exemplo=dados_de_exemplo,
        )
