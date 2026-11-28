"""Rotas da API. Swagger em /docs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse

from ..config import config
from ..dominio.modelos import (
    Aviso,
    CasoDetalhe,
    CasoResumo,
    DecisaoEntrada,
    LinhaDemo,
    Metricas,
    Previsao,
    RegraManual,
    Relogio,
    StatusCaso,
)
from ..entregas.csv_organizacao import decisoes_csv, eventos_csv
from ..servicos.repositorio import CasoNaoEncontrado, DecisaoInvalida
from . import estado

sistema = APIRouter(tags=["sistema"])
operador = APIRouter(tags=["operador"])
passageiro = APIRouter(tags=["passageiro"])
entregas = APIRouter(prefix="/export", tags=["entregas do hackathon"])


# ------------------------------------------------------------------ sistema


@sistema.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@sistema.get("/relogio", response_model=Relogio)
def get_relogio() -> Relogio:
    return estado.relogio.estado(dados_de_exemplo=config.mock)


@sistema.get("/stream")
async def stream() -> StreamingResponse:
    """Eventos ao vivo (SSE): `caso` quando um caso muda, `aviso` quando um aviso é publicado."""
    return StreamingResponse(
        estado.eventos.assinar(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ------------------------------------------------------------------ operador


@operador.get("/casos", response_model=list[CasoResumo])
def get_casos(status: StatusCaso | None = None) -> list[CasoResumo]:
    return estado.repositorio.listar_casos(status)


@operador.get("/casos/{id_caso}", response_model=CasoDetalhe)
def get_caso(id_caso: str) -> CasoDetalhe:
    try:
        return estado.repositorio.obter_caso(id_caso)
    except CasoNaoEncontrado:
        raise HTTPException(404, "Caso não encontrado.") from None


@operador.post("/casos/{id_caso}/decisao", response_model=CasoDetalhe)
def post_decisao(id_caso: str, entrada: DecisaoEntrada) -> CasoDetalhe:
    try:
        caso, aviso = estado.repositorio.registrar_decisao(id_caso, entrada, estado.relogio.agora())
    except CasoNaoEncontrado:
        raise HTTPException(404, "Caso não encontrado.") from None
    except DecisaoInvalida as e:
        raise HTTPException(409, str(e)) from None
    estado.eventos.publicar("caso", {"id": caso.id, "status": caso.status.value})
    if aviso is not None:
        estado.eventos.publicar("aviso", aviso.model_dump(mode="json"))
    return caso


@operador.get("/metricas", response_model=Metricas)
def get_metricas() -> Metricas:
    return estado.repositorio.metricas(estado.relogio.agora())


@operador.get("/manual", response_model=list[RegraManual])
def get_manual() -> list[RegraManual]:
    return estado.repositorio.manual()


# ------------------------------------------------------------------ passageiro


@passageiro.get("/linhas", response_model=list[LinhaDemo])
def get_linhas() -> list[LinhaDemo]:
    return estado.previsao.linhas()


@passageiro.get("/previsao", response_model=Previsao)
def get_previsao(linha: str = Query(...), stop_id: str = Query(...)) -> Previsao:
    resultado = estado.previsao.prever(linha, stop_id, estado.relogio.agora())
    if resultado is None:
        raise HTTPException(404, "Linha ou ponto sem previsão disponível.")
    return resultado


@passageiro.get("/avisos", response_model=list[Aviso])
def get_avisos(linha: str | None = None, stop_id: str | None = None) -> list[Aviso]:
    return estado.repositorio.avisos_ativos(linha=linha, stop_id=stop_id)


# ------------------------------------------------------------------ entregas


def _csv(conteudo: str, nome: str) -> PlainTextResponse:
    return PlainTextResponse(
        conteudo,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@entregas.get("/eventos.csv", response_class=PlainTextResponse)
def export_eventos() -> PlainTextResponse:
    return _csv(eventos_csv(estado.repositorio.todos_os_casos()), "eventos.csv")


@entregas.get("/decisoes.csv", response_class=PlainTextResponse)
def export_decisoes() -> PlainTextResponse:
    return _csv(decisoes_csv(estado.repositorio.todos_os_casos()), "decisoes.csv")
