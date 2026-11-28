"""Orquestrador: tarefa de fundo que liga as peças prontas, na ordem certa.

Ciclo (a cada `CICLO_S` segundos):
    1. a Sentinela recebe as passagens já conhecidas no instante do relógio e abre, atualiza, reabre
       ou encerra casos; todo caso mudado é gravado e publicado na hora ("Sentinela detectou"):
       o alerta não espera os agentes;
    2. seleção: só prioridade alta e média, no máximo `MAX_POR_CICLO` por ciclo (ordem de risco),
       `MAX_PARALELO` investigações ao mesmo tempo e teto de `MAX_POR_HORA` por hora (custo);
       caso reaberto ou atualizado só volta aos agentes se a prioridade subiu;
    3. por caso, numa tarefa assíncrona:
       Investigador → (em revisão) Crítico com o manual → (pede mais prova) 1 volta de contestação
       → `politica.encaminhar()` → grava e publica a cada etapa, com passos e recibos;
       qualquer exceção vira `nao_verificado`; o laço nunca cai;
    4. com `MIN_DECISOES_APRENDER` decisões novas do operador, o Aprendiz escreve regras.

Os casos que não vão aos agentes ficam na fila só com a evidência da regra e entram no eventos.csv.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from ..dominio.modelos import Aviso, CasoDetalhe, NivelAviso, PassoAgente, Prioridade, RegraManual, StatusCaso, Veredito
from . import politica
from .passagens import FontePassagens
from .sentinela import GerenciadorCasos, Sentinela

log = logging.getLogger("onda.orquestrador")

CICLO_S = 20.0
MAX_POR_CICLO = 3
MAX_PARALELO = 3
MAX_POR_HORA = 60
MIN_DECISOES_APRENDER = 3
PRIORIDADES_IA = {Prioridade.alta, Prioridade.media}
ORDEM = {Prioridade.normal: 0, Prioridade.baixa: 1, Prioridade.media: 2, Prioridade.alta: 3}
STATUS_HUMANO = {StatusCaso.aguardando_operador, StatusCaso.contestado, StatusCaso.nao_verificado}


class Repo(Protocol):
    def salvar_caso(self, caso: CasoDetalhe) -> None: ...
    def todos_os_casos(self) -> list[CasoDetalhe]: ...
    def manual(self) -> list[RegraManual]: ...
    def salvar_regra(self, regra: RegraManual) -> None: ...
    def publicar_aviso(self, aviso: Aviso) -> None: ...


class Canal(Protocol):
    def publicar(self, tipo: str, dados: dict[str, Any]) -> None: ...


def regras_ativas(manual: list[RegraManual], limite: int = 8) -> list[str]:
    ativas = sorted((r for r in manual if r.ativa), key=lambda r: r.criada_em, reverse=True)
    return [r.regra for r in ativas[:limite]]


class RelogioReplay:
    """Relógio próprio do replay, para quando a central roda no modo ao vivo (mapa e passageiro reais)
    e os casos rodam sobre um dia gravado. A tela deve mostrar este horário junto dos casos."""

    def __init__(self, inicio: datetime, velocidade: float = 1.0, rotulo: str = "") -> None:
        self.inicio, self.velocidade, self.rotulo = inicio, velocidade, rotulo
        self._t0 = time.monotonic()

    def agora(self) -> datetime:
        return self.inicio + timedelta(seconds=(time.monotonic() - self._t0) * self.velocidade)


@dataclass
class Estatisticas:
    ciclos: int = 0
    casos_da_sentinela: int = 0
    selecionados: int = 0
    investigados: int = 0
    contestacoes: int = 0
    publicados_sozinhos: int = 0
    para_operador: int = 0
    arquivados_pela_politica: int = 0
    regras_aprendidas: int = 0
    pulados_por_teto: int = 0
    erros: int = 0
    custo_usd: float = 0.0


class Orquestrador:
    def __init__(
        self,
        *,
        fonte: FontePassagens,
        sentinela: Sentinela,
        gerente: GerenciadorCasos,
        investigador: Any,
        critico: Any,
        aprendiz: Any | None,
        repositorio: Repo,
        eventos: Canal,
        agora: Callable[[], datetime],
        relogio_replay: RelogioReplay | None = None,
    ) -> None:
        self.fonte, self.sentinela, self.gerente = fonte, sentinela, gerente
        self.inv, self.crit, self.apr = investigador, critico, aprendiz
        self.repo, self.ev, self.agora = repositorio, eventos, agora
        self.relogio_replay = relogio_replay
        self.stats = Estatisticas()
        self._sem = asyncio.Semaphore(MAX_PARALELO)
        self._em_andamento: set[str] = set()
        self._prioridade_tratada: dict[str, Prioridade] = {}
        self._inicios: deque[float] = deque()  # instantes (monotônicos) das investigações, para o teto por hora
        self._tarefas: set[asyncio.Task] = set()
        self._decisoes_aprendidas: set[str] = set()
        self._aprendendo = False

    # ------------------------------------------------------------------ ciclo

    def ciclo(self) -> list[CasoDetalhe]:
        """Um passo da Sentinela + seleção. Devolve os casos que devem ir aos agentes agora."""
        agora = self.agora()
        self.sentinela.alimentar(self.fonte.novas_ate(agora))
        mudados: list[CasoDetalhe] = []
        for m in self.gerente.aplicar(self.sentinela.avaliar(agora), agora):
            if m.acao == "aberto":
                self.stats.casos_da_sentinela += 1
            self._gravar(m.caso)
            if m.acao in ("aberto", "atualizado", "reaberto"):
                mudados.append(m.caso)
        self.stats.ciclos += 1
        return self.selecionar(mudados)

    def selecionar(self, casos: list[CasoDetalhe]) -> list[CasoDetalhe]:
        candidatos = []
        for c in casos:
            if c.prioridade not in PRIORIDADES_IA or c.id in self._em_andamento or c.decisao is not None:
                continue
            if c.status not in (StatusCaso.novo,):
                # já tratado: só volta se a prioridade subiu
                anterior = self._prioridade_tratada.get(c.id)
                if anterior is None or ORDEM[c.prioridade] <= ORDEM[anterior]:
                    continue
            elif c.id in self._prioridade_tratada and ORDEM[c.prioridade] <= ORDEM[self._prioridade_tratada[c.id]]:
                continue  # reaberto sem piorar: não reinvestiga
            candidatos.append(c)
        candidatos.sort(key=lambda c: (ORDEM[c.prioridade], c.confianca_regra), reverse=True)

        agora_m = time.monotonic()
        while self._inicios and agora_m - self._inicios[0] > 3600:
            self._inicios.popleft()
        vagas = min(MAX_POR_CICLO, MAX_POR_HORA - len(self._inicios))
        if len(candidatos) > max(vagas, 0) and len(self._inicios) >= MAX_POR_HORA:
            self.stats.pulados_por_teto += len(candidatos)
        escolhidos = candidatos[: max(vagas, 0)]
        for c in escolhidos:
            self._prioridade_tratada[c.id] = c.prioridade
            self._inicios.append(agora_m)
        self.stats.selecionados += len(escolhidos)
        return escolhidos

    # ------------------------------------------------------------------ um caso pelos agentes

    async def tratar(self, caso: CasoDetalhe) -> None:
        self._em_andamento.add(caso.id)
        try:
            async with self._sem:
                await self._fluxo(caso)
        except Exception as e:  # um caso com problema não derruba a central
            self.stats.erros += 1
            log.exception("erro no caso %s", caso.id)
            caso.status, caso.etapa_atual = StatusCaso.nao_verificado, None
            caso.motivo_humano = "Falha técnica ao investigar este caso."
            caso.passos.append(
                PassoAgente(em=self.agora(), agente="politica", acao="erro", resumo=f"{type(e).__name__}: {e}"[:300])
            )
            self._gravar(caso)
        finally:
            self._em_andamento.discard(caso.id)

    async def _fluxo(self, caso: CasoDetalhe) -> None:
        regras = regras_ativas(self.repo.manual())
        caso.parecer = None  # reinvestigação (prioridade subiu) começa um parecer novo

        self._somar(await self.inv.investigar(caso, regras))
        self.stats.investigados += 1
        self._gravar(caso)

        if caso.status is StatusCaso.em_revisao:
            self._somar(await self.crit.revisar(caso, regras))
            self._gravar(caso)
            pa = caso.parecer
            if pa is not None and pa.veredito is Veredito.pede_mais_prova:
                self.stats.contestacoes += 1
                contestacao = pa.furo_encontrado or pa.motivos
                caso.passos.append(
                    PassoAgente(
                        em=self.agora(), agente="critico", acao="contestou", resumo=f"Devolveu: {contestacao}"[:300]
                    )
                )
                self._somar(await self.inv.investigar(caso, regras, contestacao=contestacao))
                self._gravar(caso)
                if caso.status is StatusCaso.em_revisao:
                    self._somar(await self.crit.revisar(caso, regras))

        self._encaminhar(caso)
        self._gravar(caso)

    def _encaminhar(self, caso: CasoDetalhe) -> None:
        d, pa = caso.dossie, caso.parecer
        if caso.status is StatusCaso.nao_verificado or d is None:
            enc = politica.Encaminhamento(
                StatusCaso.nao_verificado,
                "A investigação não terminou com provas verificadas. Confira o rastro antes de decidir.",
            )
        elif pa is not None and pa.veredito is Veredito.pede_mais_prova:
            enc = politica.Encaminhamento(
                StatusCaso.contestado, "O revisor continuou pedindo provas depois da segunda investigação."
            )
        else:
            provas_ok = bool(d.provas) and all(p.verificada for p in d.provas)
            enc = politica.encaminhar(pa, d.nivel_sugerido, d.pontos_afetados, provas_ok)
        caso.status, caso.etapa_atual = enc.status, None
        caso.atualizado_em = self.agora()
        if enc.status in STATUS_HUMANO:
            caso.motivo_humano = enc.motivo
            self.stats.para_operador += 1
        elif enc.status is StatusCaso.publicado:
            self.stats.publicados_sozinhos += 1
            self._aviso_automatico(caso)
        else:
            self.stats.arquivados_pela_politica += 1
        caso.passos.append(PassoAgente(em=self.agora(), agente="politica", acao=enc.status.value, resumo=enc.motivo))

    def _aviso_automatico(self, caso: CasoDetalhe) -> None:
        d = caso.dossie
        if not d or not d.texto_sugerido or d.nivel_sugerido is NivelAviso.nenhum:
            return
        aviso = Aviso(
            id_caso=caso.id,
            linha=caso.linha,
            stop_ids=[caso.stop_id] if caso.stop_id else [],
            texto=d.texto_sugerido,
            nivel=d.nivel_sugerido,
            publicado_em=self.agora(),
            aprovado_por="política automática (baixo risco)",
        )
        self.repo.publicar_aviso(aviso)
        self.ev.publicar("aviso", aviso.model_dump(mode="json"))

    # ------------------------------------------------------------------ Aprendiz

    async def aprender_se_preciso(self) -> int:
        if self.apr is None or self._aprendendo:
            return 0
        decididos = [c for c in self.repo.todos_os_casos() if c.decisao is not None and not c.id.startswith("EX-")]
        novos = [c for c in decididos if c.id not in self._decisoes_aprendidas]
        if len(novos) < MIN_DECISOES_APRENDER:
            return 0
        self._aprendendo = True
        try:
            regras = await self.apr.aprender(decididos, self.repo.manual())
            for regra in regras:
                self.repo.salvar_regra(regra)
                self.ev.publicar("manual", regra.model_dump(mode="json"))
            self._decisoes_aprendidas.update(c.id for c in novos)
            self.stats.regras_aprendidas += len(regras)
            return len(regras)
        finally:
            self._aprendendo = False

    # ------------------------------------------------------------------ laço

    async def rodar(self, ciclo_s: float = CICLO_S) -> None:
        log.info("orquestrador ligado: ciclo de %.0f s", ciclo_s)
        try:
            while True:
                try:
                    for caso in self.ciclo():
                        self._disparar(self.tratar(caso))
                    if self.apr is not None:
                        self._disparar(self.aprender_se_preciso())
                except Exception:
                    self.stats.erros += 1
                    log.exception("erro no ciclo")
                await asyncio.sleep(ciclo_s)
        finally:
            for t in self._tarefas:
                t.cancel()

    def _disparar(self, coro: Any) -> None:
        tarefa = asyncio.create_task(coro)
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)

    # ------------------------------------------------------------------ auxiliares

    def _gravar(self, caso: CasoDetalhe) -> None:
        self.repo.salvar_caso(caso)
        self.ev.publicar("caso", {"id": caso.id, "status": caso.status.value, "etapa": caso.etapa_atual})

    def _somar(self, resultado: Any) -> None:
        custo = getattr(resultado, "custo_usd", None)
        if custo:
            self.stats.custo_usd += custo


# ---------------------------------------------------------------------- montagem

PASTA_REPLAY = Path(__file__).resolve().parents[1] / "dados_replay"


def montar(estado: Any, cfg: Any, pasta: Path | None = None) -> Orquestrador | None:
    """Monta o orquestrador sobre o replay de um dia gravado (`app/dados_replay/`).

    - Com `MODO=replay` e `REPLAY_INICIO` num dia gravado, usa o relógio da central.
    - Senão (ex.: `MODO=ao_vivo`, mapa e passageiro reais), usa um relógio de replay próprio a partir de
      `SENTINELA_REPLAY_INICIO` (padrão 21/11, 10h20 no Rio), exposto em `orquestrador.relogio_replay`.
    O normal é aprendido nos outros dias. Sem os arquivos, devolve None (e a central segue sem agentes).
    """
    import os

    from .aprendiz import Aprendiz
    from .critico import Critico
    from .ferramentas import Ferramentas
    from .investigador import Investigador
    from .llm import ClienteLLM
    from .normal import NormalHistorico
    from .passagens import FonteReplay, ler_chegadas

    pasta = pasta or PASTA_REPLAY
    arquivos = sorted(pasta.glob("chegadas-observadas-*.csv*"))
    dias_gravados = {a.name.split("chegadas-observadas-")[1][:10] for a in arquivos}

    relogio_replay: RelogioReplay | None = None
    dia_central = cfg.replay_inicio.strftime("%Y-%m-%d") if cfg.modo == "replay" else None
    if dia_central in dias_gravados:
        agora: Callable[[], datetime] = estado.relogio.agora  # a central já está em replay de um dia gravado
        dia = dia_central
    else:
        inicio = datetime.fromisoformat(os.getenv("SENTINELA_REPLAY_INICIO", "2026-11-21T13:20:00+00:00"))
        relogio_replay = RelogioReplay(inicio, float(os.getenv("SENTINELA_REPLAY_VELOCIDADE", "1")), "replay de 21/11")
        agora, dia = relogio_replay.agora, inicio.strftime("%Y-%m-%d")

    alvo = [a for a in arquivos if dia in a.name]
    outros = [a for a in arquivos if dia not in a.name]
    if not alvo or not outros:
        log.warning("sem chegadas do dia %s e de outros dias em %s: orquestrador desligado", dia, pasta)
        return None

    normal = NormalHistorico.aprender(ler_chegadas(a) for a in outros)
    rotulo = "sábados " + " e ".join(a.name.split("-")[-1][:2] + "/" + a.name.split("-")[-2] for a in outros)
    sentinela = Sentinela(normal, rotulo_normal=rotulo)
    ferr = Ferramentas(sentinela, normal, agora=agora, repositorio=estado.repositorio)
    ferramentas = ferr.lista()
    cliente = ClienteLLM()
    if not cliente.configurado:
        log.warning("OPENROUTER_API_KEY vazia: a Sentinela roda, mas os agentes vão falhar e os casos irão ao operador")
    o = Orquestrador(
        fonte=FonteReplay(ler_chegadas(alvo[0])),
        sentinela=sentinela,
        gerente=GerenciadorCasos(),
        investigador=Investigador(cliente, cfg.investigador_model, ferramentas, agora=agora),
        critico=Critico(cliente, cfg.critico_model, ferramentas, agora=agora, reserva=cfg.critico_fallback),
        aprendiz=Aprendiz(cliente, cfg.aprendiz_model, agora=agora),
        repositorio=estado.repositorio,
        eventos=estado.eventos,
        agora=agora,
        relogio_replay=relogio_replay,
    )
    o.ferramentas = ferr  # o agente do passageiro reusa `alternativas`
    return o
