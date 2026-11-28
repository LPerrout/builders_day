"""Rotas da API. Swagger em /docs.

Públicas: sistema, passageiro e entregas do hackathon.
Protegidas (token do operador): tudo em `operador`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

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
from ..nucleo.chuva import chuva
from ..nucleo.fontes import registro_fontes
from ..nucleo.frota_ao_vivo import frota
from ..nucleo.gtfs import gtfs
from ..servicos.autenticacao import CredenciaisInvalidas, MuitasTentativas, Operador, SessaoInvalida, autenticador
from ..servicos.repositorio import CasoNaoEncontrado, DecisaoInvalida, motivo_encerramento
from . import estado

# ------------------------------------------------------------------ autenticação

_bearer = HTTPBearer(auto_error=False)


def operador_logado(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Operador:
    if cred is None:
        raise HTTPException(401, "Entre com seu usuário de operador.")
    try:
        return autenticador.validar(cred.credentials)
    except SessaoInvalida:
        raise HTTPException(401, "Sessão expirada ou inválida. Entre de novo.") from None


class EntradaLogin(BaseModel):
    usuario: str
    senha: str


class Sessao(BaseModel):
    token: str
    usuario: str
    nome: str
    expira_em: int


auth = APIRouter(prefix="/auth", tags=["autenticação"])
sistema = APIRouter(tags=["sistema"])
operador = APIRouter(tags=["operador"], dependencies=[Depends(operador_logado)])
passageiro = APIRouter(tags=["passageiro"])
entregas = APIRouter(prefix="/export", tags=["entregas do hackathon"])


@auth.post("/entrar", response_model=Sessao)
def entrar(dados: EntradaLogin, request: Request) -> Sessao:
    ip = request.client.host if request.client else "?"
    try:
        token, op, expira = autenticador.entrar(dados.usuario, dados.senha, ip)
    except MuitasTentativas:
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.") from None
    except CredenciaisInvalidas:
        raise HTTPException(401, "Usuário ou senha incorretos.") from None
    return Sessao(token=token, usuario=op.usuario, nome=op.nome, expira_em=expira)


@auth.get("/eu")
def eu(op: Operador = Depends(operador_logado)) -> dict[str, str]:
    return {"usuario": op.usuario, "nome": op.nome}


# ------------------------------------------------------------------ sistema


@sistema.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@sistema.get("/relogio", response_model=Relogio)
def get_relogio() -> Relogio:
    return estado.relogio.estado(dados_de_exemplo=config.mock)


@sistema.get("/fontes")
def get_fontes() -> list[dict]:
    """Saúde de cada fonte externa: última leitura boa, última falha e detalhe."""
    return [
        {
            "id": f.id,
            "nome": f.nome,
            "url": f.url,
            "disponivel": f.disponivel,
            "ultimo_ok": f.ultimo_ok,
            "ultima_falha": f.ultima_falha,
            "detalhe": f.detalhe,
        }
        for f in registro_fontes.todas()
    ]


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
        caso = estado.repositorio.obter_caso(id_caso)
    except CasoNaoEncontrado:
        raise HTTPException(404, "Caso não encontrado.") from None
    return caso.model_copy(update={"motivo_encerramento": motivo_encerramento(caso)})


@operador.post("/casos/{id_caso}/decisao", response_model=CasoDetalhe)
def post_decisao(id_caso: str, entrada: DecisaoEntrada, op: Operador = Depends(operador_logado)) -> CasoDetalhe:
    try:
        caso, aviso = estado.repositorio.registrar_decisao(id_caso, entrada, op.nome, estado.relogio.agora())
    except CasoNaoEncontrado:
        raise HTTPException(404, "Caso não encontrado.") from None
    except DecisaoInvalida as e:
        raise HTTPException(409, str(e)) from None
    estado.eventos.publicar("caso", {"id": caso.id, "status": caso.status.value})
    if aviso is not None:
        estado.eventos.publicar("aviso", aviso.model_dump(mode="json"))
    return caso


@operador.get("/decisoes")
def get_decisoes() -> list[dict]:
    """Registro de decisões: o que a IA sugeriu, o que o operador decidiu, quem e quando."""
    linhas = []
    for c in estado.repositorio.todos_os_casos():
        if c.decisao is None:
            continue
        linhas.append(
            {
                "id_caso": c.id,
                "linha": c.linha,
                "tipo": c.tipo.value,
                "titulo": c.titulo,
                "sugestao_ia": (c.dossie.nivel_sugerido.value if c.dossie else "nenhum"),
                "texto_sugerido": c.dossie.texto_sugerido if c.dossie else None,
                "confianca_ia": c.parecer.confianca if c.parecer else None,
                "decisao": c.decisao.decisao.value,
                "texto_final": c.decisao.texto_final,
                "motivo": c.decisao.motivo,
                "operador": c.decisao.operador,
                "decidido_em": c.decisao.decidido_em,
                "modelo_investigador": c.dossie.modelo if c.dossie else None,
                "modelo_triagem": c.parecer.modelo if c.parecer else None,
            }
        )
    return sorted(linhas, key=lambda x: x["decidido_em"], reverse=True)


def _com_benchmark(m: Metricas) -> Metricas:
    r = estado.benchmark.resumo(estado.relogio.agora())
    m.previsao_dentro_2min, m.previsao_amostras = r["dentro_2min"], r["chegaram"]
    return m


@operador.get("/metricas", response_model=Metricas)
def get_metricas() -> Metricas:
    return _com_benchmark(estado.repositorio.metricas(estado.relogio.agora()))


class EntradaCongelar(BaseModel):
    linha: str
    stop_id: str


@operador.post("/benchmark/congelar")
def post_congelar(entrada: EntradaCongelar) -> dict:
    """Congela a previsão de agora para a linha e o ponto; a chegada real é conferida depois, sozinha."""
    agora = estado.relogio.agora()
    previsao = estado.previsao.prever(entrada.linha, entrada.stop_id, agora)
    if previsao is None or not previsao.veiculos:
        raise HTTPException(404, "Sem ônibus com previsão para esta linha e este ponto agora.")
    novos = estado.benchmark.congelar(previsao, agora)
    if not novos:
        raise HTTPException(404, "Nenhum ônibus a caminho deste ponto agora.")
    return {"lote": novos[0].lote, "previsoes": [i.como_dict() for i in novos]}


@operador.get("/benchmark")
def get_benchmark() -> dict:
    """Previsões congeladas x chegadas reais: % até 2 min, faixa P10–P90, erro e viés, por horizonte e linha."""
    return estado.benchmark.resumo(estado.relogio.agora())


@operador.get("/metricas/painel")
def get_painel(horas: int = 6) -> dict:
    """Tela de métricas do operador: foto atual, série no tempo, funil dos agentes, operadores, custo e linhas."""
    from ..servicos.painel import extras_operacao, montar_painel

    painel = montar_painel(
        estado.repositorio,
        estado.relogio.agora(),
        estado.historico_metricas,
        extras_operacao(estado),
        estado.banco,
        max(1, min(horas, 24)),
    )
    r = estado.benchmark.resumo(estado.relogio.agora())
    painel["metricas"].update(previsao_dentro_2min=r["dentro_2min"], previsao_amostras=r["chegaram"])
    return painel


@operador.get("/manual", response_model=list[RegraManual])
def get_manual() -> list[RegraManual]:
    return estado.repositorio.manual()


@operador.get("/cidade")
def get_cidade() -> dict:
    """Panorama da cidade agora: ônibus com posição ao vivo e chuva."""
    estacoes, medido = chuva.em_cache()
    chovendo = sorted((e for e in estacoes if (e["mm_1h"] or 0) > 0), key=lambda e: -(e["mm_1h"] or 0))
    return {
        **frota.resumo_fonte(),
        "onibus_ao_vivo": frota.total_ativos(),
        "chuva_medida_em": medido,
        "estacoes_total": len(estacoes),
        "estacoes_com_chuva": len(chovendo),
        "maior_chuva": chovendo[0] if chovendo else None,
    }


@operador.get("/linhas/{linha}/mapa")
def get_mapa_linha(linha: str, stop_id: str | None = None) -> dict:
    """Traçados e pontos (GTFS), ônibus ao vivo com situação (GTFS-RT) e chuva perto do ponto (Alerta Rio)."""
    if not gtfs.pronto.is_set():
        raise HTTPException(503, "O GTFS ainda está carregando. Tente em alguns segundos.")
    tracados = gtfs.tracados_da_linha(linha)
    if not tracados:
        raise HTTPException(404, f"A linha {linha} não está no GTFS.")
    veiculos = frota.veiculos_da_linha(linha)
    resumo: dict[str, int] = {"movimento": 0, "parado": 0, "ponto_final": 0, "indefinido": 0}
    for v in veiculos:
        resumo[v["situacao"]] = resumo.get(v["situacao"], 0) + 1
    ref = next((p for t in tracados for p in t.paradas if p.stop_id == stop_id), None) or tracados[0].paradas[0]
    return {
        "linha": linha,
        "nome_linha": tracados[0].nome_linha,
        "ponto_referencia": {"stop_id": ref.stop_id, "nome": ref.nome, "lat": ref.lat, "lon": ref.lon},
        "tracados": [
            {
                "shape_id": t.shape_id,
                "destino": t.destino,
                "direction_id": t.direction_id,
                "cor": t.cor,
                "pontos": t.pontos(),
                "paradas": [{"stop_id": p.stop_id, "nome": p.nome, "lat": p.lat, "lon": p.lon} for p in t.paradas],
            }
            for t in tracados
        ],
        "veiculos": veiculos,
        "resumo_frota": {"total": len(veiculos), **resumo},
        **frota.resumo_fonte(),
        "chuva_proxima": chuva.proximas(ref.lat, ref.lon, 2),
    }


# ------------------------------------------------------------------ passageiro


@passageiro.get("/linhas", response_model=list[LinhaDemo])
def get_linhas() -> list[LinhaDemo]:
    return estado.previsao.linhas()


@passageiro.get("/linhas/{linha}", response_model=LinhaDemo)
def get_linha(linha: str) -> LinhaDemo:
    resultado = estado.previsao.pontos(linha)
    if resultado is None:
        raise HTTPException(404, "Linha não encontrada.")
    return resultado


@passageiro.get("/previsao", response_model=Previsao)
def get_previsao(linha: str = Query(...), stop_id: str = Query(...)) -> Previsao:
    resultado = estado.previsao.prever(linha, stop_id, estado.relogio.agora())
    if resultado is None:
        raise HTTPException(404, "Linha ou ponto sem previsão disponível.")
    return resultado


@passageiro.get("/ponto/mapa")
def get_mapa_ponto(linha: str = Query(...), stop_id: str = Query(...)) -> dict:
    """Para o mapa “lá vem o ônibus”: o ponto, o trajeto que passa nele e os ônibus da linha."""
    if not gtfs.pronto.is_set():
        raise HTTPException(503, "Carregando dados da linha. Tente em alguns segundos.")
    for t in gtfs.tracados_da_linha(linha):
        p = next((p for p in t.paradas if p.stop_id == stop_id), None)
        if p:
            veiculos = [v for v in frota.veiculos_da_linha(linha, max_idade_s=300) if v["shape_id"] == t.shape_id]
            return {
                "ponto": {"stop_id": p.stop_id, "nome": p.nome, "lat": p.lat, "lon": p.lon},
                "destino": t.destino,
                "pontos": t.pontos(),
                "veiculos": veiculos,
            }
    raise HTTPException(404, "Ponto não encontrado nesta linha.")


@passageiro.get("/avisos", response_model=list[Aviso])
def get_avisos(linha: str | None = None, stop_id: str | None = None) -> list[Aviso]:
    return estado.repositorio.avisos_ativos(linha=linha, stop_id=stop_id, agora=estado.relogio.agora())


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
