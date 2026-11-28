"""Ponto de entrada da API: monta o app, o CORS e as rotas.

Mapa do backend (detalhes em docs/ARQUITETURA.md):
    dominio/   tipos compartilhados (o contrato)
    nucleo/    dados: GTFS, GTFS-RT, chuva, previsão           (Marcos)
    agentes/   Sentinela, Investigador, Crítico, política        (Tiago)
    servicos/  relógio, repositório, eventos ao vivo, autenticação
    api/       rotas HTTP por público
    entregas/  CSVs no formato da organização
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agentes import exemplo as casos_exemplo
from .agentes.orquestrador import montar  # registra a fonte "sentinela" em /fontes
from .api import estado
from .api.rotas import auth, entregas, operador, passageiro, sistema
from .bot_telegram import iniciar_se_configurado as iniciar_bot_telegram
from .config import config
from .nucleo.chuva import chuva
from .nucleo.frota_ao_vivo import frota
from .nucleo.gtfs import gtfs

# Logs dos agentes e do bot no console (Railway mostra). Só os loggers do app: o httpx fica em WARNING
# porque a URL do Telegram leva o token.
_saida = logging.StreamHandler()
_saida.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
for _nome in ("onda", "app"):
    _log = logging.getLogger(_nome)
    _log.setLevel(logging.INFO)
    _log.addHandler(_saida)
    _log.propagate = False
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    if config.fontes_ao_vivo:
        gtfs.carrega_em_segundo_plano()  # GTFS da SMTR (traçados e pontos)
        frota.iniciar()  # GTFS-RT da SMTR a cada 30 s
        chuva.iniciar()  # Alerta Rio a cada 2 min
    tarefa_agentes = None
    if config.mock:
        casos_exemplo.semear(estado.repositorio, estado.relogio.agora())
    else:
        # Sentinela + Investigador + Crítico + política + Aprendiz em segundo plano
        # (GPS ao vivo; replay do 21/11 com SENTINELA_FONTE=replay)
        estado.orquestrador = montar(estado, config)
        if estado.orquestrador is not None:
            tarefa_agentes = asyncio.create_task(estado.orquestrador.rodar())
        else:
            logging.getLogger("onda").warning("MOCK=false, mas o orquestrador não subiu (veja os avisos acima)")
    tarefa_bot = iniciar_bot_telegram()  # bot do passageiro, se houver TELEGRAM_BOT_TOKEN
    yield
    for tarefa in (tarefa_agentes, tarefa_bot):
        if tarefa is not None:
            tarefa.cancel()


app = FastAPI(
    title="onda · Torre de Controle",
    version="0.1.0",
    description="Central de operação com agentes de IA para a mobilidade do Rio. Dados: SMTR, Prefeitura do Rio de Janeiro.",
    lifespan=ciclo_de_vida,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
for rotas in (auth, sistema, operador, passageiro, entregas):
    app.include_router(rotas)
