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

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agentes import exemplo as casos_exemplo
from .agentes.orquestrador import Orquestrador
from .api import estado
from .api.rotas import auth, entregas, operador, passageiro, sistema
from .config import config
from .nucleo.chuva import chuva
from .nucleo.frota_ao_vivo import frota
from .nucleo.gtfs import gtfs


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    if config.fontes_ao_vivo:
        gtfs.carrega_em_segundo_plano()  # GTFS da SMTR (traçados e pontos)
        frota.iniciar()  # GTFS-RT da SMTR a cada 30 s
        chuva.iniciar()  # Alerta Rio a cada 2 min
        Orquestrador(estado.repositorio, estado.eventos).iniciar()  # Sentinela + agentes sobre dados reais
    if config.mock:
        casos_exemplo.semear(estado.repositorio, estado.relogio.agora())
    yield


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
