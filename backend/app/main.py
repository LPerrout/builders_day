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
import os
from contextlib import asynccontextmanager
from datetime import timedelta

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
from .servicos.banco import Banco, foto_metricas
from .servicos.painel import extras_operacao

log = logging.getLogger("onda")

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
    if config.database_url and not config.mock:
        _ligar_banco()  # antes dos agentes: a Sentinela continua a numeração dos casos gravados
    tarefa_metricas = asyncio.create_task(_fotografar_metricas())
    tarefa_benchmark = (
        asyncio.create_task(_congelar_automatico()) if config.fontes_ao_vivo and not config.mock else None
    )
    if config.mock:
        casos_exemplo.semear(estado.repositorio, estado.relogio.agora())
    else:
        # Sentinela + Investigador + Crítico + política + Aprendiz em segundo plano
        # (GPS ao vivo; replay do 21/11 com SENTINELA_FONTE=replay)
        estado.orquestrador = montar(estado, config)
        if estado.orquestrador is not None:
            estado.orquestrador.ao_passagens = estado.benchmark.registrar_passagens  # chegada real das previsões
            tarefa_agentes = asyncio.create_task(estado.orquestrador.rodar())
        else:
            log.warning("MOCK=false, mas o orquestrador não subiu (veja os avisos acima)")
    tarefa_bot = iniciar_bot_telegram()  # bot do passageiro, se houver TELEGRAM_BOT_TOKEN
    yield
    for tarefa in (tarefa_agentes, tarefa_bot, tarefa_metricas, tarefa_benchmark):
        if tarefa is not None:
            tarefa.cancel()
    if estado.banco is not None:
        estado.banco.parar()


def _ligar_banco() -> None:
    """Postgres: cria as tabelas, recupera o que já estava gravado e liga a gravação em segundo plano.
    Se o banco não responder, a operação segue em memória (e o painel de métricas mostra o aviso)."""
    banco = Banco(config.database_url, estado.repositorio, extras=lambda: extras_operacao(estado))
    try:
        banco.preparar()
        banco.carregar()
        desde = estado.relogio.agora() - timedelta(hours=24)
        estado.historico_metricas.carregar(banco.historico_metricas(desde))
        estado.benchmark.carregar(banco.carregar_benchmark())
    except Exception as e:  # noqa: BLE001
        log.error("banco indisponível, seguindo só em memória: %s", e)
        return
    estado.repositorio.ao_mudar = banco.avisar
    estado.benchmark.ao_mudar = banco.avisar
    banco.benchmark = estado.benchmark
    if config.fontes_ao_vivo:
        frota.gravador = banco.gravar_gps  # cada leitura do GPS fica gravada (base do modo histórico)
    banco.iniciar()
    estado.banco = banco
    log.info("banco ligado: gravando casos, decisões, avisos e métricas no PostgreSQL")


async def _congelar_automatico() -> None:
    """Benchmark contínuo: a cada BENCHMARK_MIN minutos, congela a previsão das linhas de destaque no ponto do meio
    de cada sentido. A chegada real é conferida sozinha quando o ônibus passa."""
    intervalo = max(1, int(os.getenv("BENCHMARK_MIN", "5"))) * 60
    await asyncio.to_thread(gtfs.pronto.wait, 300)
    while True:
        await asyncio.sleep(intervalo)
        agora = estado.relogio.agora()
        for linha in config.linhas_destaque:
            for t in gtfs.tracados_da_linha(linha):
                if len(t.paradas) < 3:
                    continue
                ponto = t.paradas[len(t.paradas) // 2].stop_id
                try:
                    previsao = await asyncio.to_thread(estado.previsao.prever, linha, ponto, agora)
                    if previsao is not None and previsao.veiculos:
                        estado.benchmark.congelar(previsao, agora)
                except Exception:  # noqa: BLE001
                    log.exception("benchmark: falha ao congelar %s em %s", linha, ponto)


async def _fotografar_metricas() -> None:
    """Uma foto da operação por minuto para a série da tela de métricas."""
    while True:
        try:
            estado.historico_metricas.adicionar(
                foto_metricas(estado.repositorio, estado.relogio.agora(), extras_operacao(estado))
            )
        except Exception:  # noqa: BLE001
            log.exception("falha ao calcular a foto de métricas")
        await asyncio.sleep(60)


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
