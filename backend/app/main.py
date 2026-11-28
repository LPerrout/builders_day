"""Ponto de entrada da API: monta o app, o CORS e as rotas.

Mapa do backend (detalhes em docs/ARQUITETURA.md):
    dominio/   tipos compartilhados (o contrato)
    nucleo/    dados: GPS, GTFS, gêmeo digital, previsão        (Marcos)
    agentes/   Sentinela, Investigador, Crítico, política        (Tiago)
    servicos/  relógio, repositório de casos, eventos ao vivo
    api/       rotas HTTP por público
    entregas/  CSVs no formato da organização
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agentes import exemplo as casos_exemplo
from .api import estado
from .api.rotas import entregas, operador, passageiro, sistema
from .config import config


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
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
for rotas in (sistema, operador, passageiro, entregas):
    app.include_router(rotas)
