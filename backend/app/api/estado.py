"""Instâncias compartilhadas pela aplicação (um processo só: API + tarefas de fundo)."""

from __future__ import annotations

from ..config import config
from ..nucleo.eta_ao_vivo import PrevisaoAoVivo
from ..nucleo.previsao import PrevisaoExemplo, ProvedorPrevisao
from ..servicos.eventos import Canal
from ..servicos.painel import HistoricoMetricas
from ..servicos.relogio import RelogioSistema
from ..servicos.repositorio import Repositorio

relogio = RelogioSistema(config)
repositorio = Repositorio()
eventos = Canal()
# Com as fontes ao vivo ligadas, a previsão usa GTFS + GTFS-RT reais; nos testes, o exemplo.
previsao: ProvedorPrevisao = PrevisaoAoVivo(config.linhas_destaque) if config.fontes_ao_vivo else PrevisaoExemplo()
banco = None  # servicos.banco.Banco quando há DATABASE_URL
historico_metricas = HistoricoMetricas()  # uma foto por minuto (com banco, recarregada no início)
orquestrador = None  # preenchido no main.py com MOCK=false: Sentinela + agentes em segundo plano
planejador = None  # agentes.planejador.Planejador, com PLANEJADOR_ATIVO=true (alimentado pelo orquestrador)
