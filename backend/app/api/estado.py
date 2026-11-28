"""Instâncias compartilhadas pela aplicação (um processo só: API + tarefas de fundo)."""

from __future__ import annotations

from ..config import config
from ..nucleo.previsao import PrevisaoExemplo, ProvedorPrevisao
from ..servicos.eventos import Canal
from ..servicos.relogio import RelogioSistema
from ..servicos.repositorio import Repositorio

relogio = RelogioSistema(config)
repositorio = Repositorio()
eventos = Canal()
previsao: ProvedorPrevisao = PrevisaoExemplo()  # troca pela previsão real do núcleo
