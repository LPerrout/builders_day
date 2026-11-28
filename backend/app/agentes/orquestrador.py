"""Orquestrador: tarefa de fundo que liga as peças prontas, na ordem certa.

Fonte das passagens (`montar`):
    - ao vivo (padrão com `FONTES_AO_VIVO`): posições reais do GTFS-RT → passagens por ponto
      (`nucleo/passagens_ao_vivo.py`, Luiz). O normal vem dos três sábados do acervo. Aquecimento:
      a Sentinela só avalia depois de `AQUECIMENTO_MIN` de passagens ao vivo;
    - replay do 21/11 (`SENTINELA_FONTE=replay`, ou sem fontes ao vivo): reserva se a frota cair.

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

from ..dominio.modelos import Aviso, CasoDetalhe, PassoAgente, Prioridade, RegraManual, StatusCaso, Veredito
from ..nucleo.fontes import registro_fontes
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
AQUECIMENTO_MIN = 15.0  # só na fonte ao vivo: antes disso não dá para separar "ponto sem ônibus" de "acabou de ligar"
MOTIVO_SEM_IA = "A IA está desligada neste ambiente. O caso vem só com a evidência da regra."

registro_fontes.registrar("sentinela", "Detecção ao vivo (Sentinela)", "passagens calculadas do GPS ao vivo")


class Repo(Protocol):
    def salvar_caso(self, caso: CasoDetalhe) -> None: ...
    def todos_os_casos(self) -> list[CasoDetalhe]: ...
    def manual(self) -> list[RegraManual]: ...
    def salvar_regra(self, regra: RegraManual) -> None: ...
    def publicar_automatico(self, caso: CasoDetalhe, agora: datetime) -> Aviso | None: ...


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
        aquecimento_min: float = 0.0,
        ia_ligada: bool = True,
        esperar: Callable[[], Any] | None = None,
        fonte_estado: Any = None,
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
        self.aquecimento_min, self.ia_ligada = aquecimento_min, ia_ligada
        self.esperar = esperar  # bloqueante, roda numa thread antes do laço (ex.: GTFS carregado)
        self.fonte_estado = fonte_estado or registro_fontes.fonte("sentinela")
        self.ferramentas: Any = None  # Ferramentas da Sentinela, para o agente do passageiro
        self.planejador: Any = None  # Planejador (PLANEJADOR_ATIVO): recebe as mesmas passagens
        self.passagens_total = 0
        self._primeira_passagem: datetime | None = None

    # ------------------------------------------------------------------ ciclo

    def ciclo(self, novas: list | None = None, agora: datetime | None = None) -> list[CasoDetalhe]:
        """Um passo da Sentinela + seleção. Devolve os casos que devem ir aos agentes agora.

        `novas`: passagens já lidas da fonte (o laço lê numa thread: a fonte ao vivo projeta a frota toda).
        """
        agora = agora or self.agora()
        if novas is None:
            novas = self.fonte.novas_ate(agora)
        self.sentinela.alimentar(novas)
        if self.planejador is not None:
            try:
                self.planejador.alimentar(novas)
            except Exception:  # noqa: BLE001 - o Planejador nunca derruba a Sentinela
                log.exception("planejador: falha ao alimentar")
        self.passagens_total += len(novas)
        self.stats.ciclos += 1
        if novas and self._primeira_passagem is None:
            self._primeira_passagem = agora
        if self.aquecimento_min > 0 and self._primeira_passagem is None:
            self.fonte_estado.ok("aguardando as primeiras passagens dos ônibus")
            return []
        decorrido = (agora - self._primeira_passagem) / timedelta(minutes=1) if self._primeira_passagem else 0.0
        if decorrido < self.aquecimento_min:
            self.fonte_estado.ok(
                f"aquecendo: {self.passagens_total} passagens; começa a detectar em "
                f"{self.aquecimento_min - decorrido:.0f} min"
            )
            return []
        mudados: list[CasoDetalhe] = []
        for m in self.gerente.aplicar(self.sentinela.avaliar(agora), agora):
            if m.acao == "aberto":
                self.stats.casos_da_sentinela += 1
            self._gravar(m.caso)
            if m.acao in ("aberto", "atualizado", "reaberto"):
                mudados.append(m.caso)
        self.fonte_estado.ok(
            f"ativa: {self.passagens_total} passagens desde o início, {len(self.gerente.abertos())} casos abertos"
        )
        if not self.ia_ligada:
            self._sem_ia(mudados)
            return []
        return self.selecionar(mudados)

    def _sem_ia(self, casos: list[CasoDetalhe]) -> None:
        """Sem chave do OpenRouter: casos de prioridade alta vão ao operador só com a evidência da regra."""
        for c in casos:
            if c.prioridade is Prioridade.alta and c.status is StatusCaso.novo:
                c.status, c.motivo_humano = StatusCaso.aguardando_operador, MOTIVO_SEM_IA
                c.passos.append(PassoAgente(em=self.agora(), agente="politica", acao="sem_ia", resumo=MOTIVO_SEM_IA))
                self._gravar(c)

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
        aviso = self.repo.publicar_automatico(caso, self.agora())
        if aviso is not None:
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
        if self.esperar is not None:
            await asyncio.to_thread(self.esperar)
        try:
            while True:
                try:
                    agora = self.agora()
                    # a leitura da fonte é pesada (frota inteira): fica fora do laço de eventos da API
                    novas = await asyncio.to_thread(self.fonte.novas_ate, agora)
                    for caso in self.ciclo(novas, agora):
                        self._disparar(self.tratar(caso))
                    if self.apr is not None:
                        self._disparar(self.aprender_se_preciso())
                except Exception as e:
                    self.stats.erros += 1
                    log.exception("erro no ciclo")
                    self.fonte_estado.falha(f"erro no ciclo: {type(e).__name__}: {e}")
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

PASTA_HISTORICO = Path(__file__).resolve().parents[2] / "dados_historicos"


def _rotulo(arquivos: list[Path]) -> str:
    dias = [a.name.split("-")[-1][:2] + "/" + a.name.split("-")[-2] for a in arquivos]
    lista = ", ".join(dias[:-1]) + " e " + dias[-1] if len(dias) > 1 else dias[0]
    return f"sábados {lista} (10h–11h30)"


def _montar_planejador(estado: Any, agora: Callable[[], datetime], ao_vivo: bool) -> Any:
    """Planejador com a programação do GTFS. Ao vivo, os veículos ativos vêm da frota (posição nos últimos
    15 min); no replay, das passagens."""
    from collections import Counter

    from ..nucleo.gtfs import gtfs
    from .planejador import JANELA_ATIVOS_MIN, Planejador

    contar = None
    if ao_vivo:
        from ..nucleo.frota_ao_vivo import frota

        def contar(_agora: datetime) -> dict[tuple[str, str], int]:
            limite = time.time() - JANELA_ATIVOS_MIN * 60
            n: Counter[tuple[str, str]] = Counter()
            for _vid, meta, rastro in frota.instantaneo():
                tracado = gtfs.tracados.get(meta.get("shape_id") or "")
                if tracado and meta.get("linha") and rastro[-1].t >= limite:
                    n[(meta["linha"], tracado.destino)] += 1
            return n

    return Planejador(programacao=gtfs, casos=estado.repositorio.todos_os_casos, agora=agora, contar_ativos=contar)


def montar(estado: Any, cfg: Any, pasta: Path | None = None) -> Orquestrador | None:
    """Monta o orquestrador. Fonte: `SENTINELA_FONTE` (ao_vivo | replay); sem ela, ao vivo se `FONTES_AO_VIVO`.

    - Ao vivo: passagens do GTFS-RT real, relógio real, normal dos três sábados, aquecimento de 15 min.
    - Replay de 21/11 (reserva): com `MODO=replay` e `REPLAY_INICIO` num dia gravado, usa o relógio da central;
      senão, um relógio de replay próprio a partir de `SENTINELA_REPLAY_INICIO` (padrão 21/11, 10h20 no Rio),
      exposto em `orquestrador.relogio_replay` (a tela mostra esse horário). O normal vem dos outros dias.
    Sem os arquivos do acervo, devolve None (e a central segue sem agentes).
    """
    import os
    from datetime import UTC

    from .aprendiz import Aprendiz
    from .critico import Critico
    from .ferramentas import Ferramentas
    from .investigador import Investigador
    from .llm import ClienteLLM
    from .normal import NormalHistorico
    from .passagens import FonteReplay, ler_chegadas

    pasta = pasta or PASTA_HISTORICO
    arquivos = sorted(pasta.glob("chegadas-observadas-*.csv*"))
    if not arquivos:
        log.warning("sem chegadas observadas em %s: orquestrador desligado", pasta)
        return None
    modo = os.getenv("SENTINELA_FONTE") or ("ao_vivo" if getattr(cfg, "fontes_ao_vivo", False) else "replay")
    fonte_estado = registro_fontes.fonte("sentinela")

    relogio_replay: RelogioReplay | None = None
    extras: dict[str, Any] = {}
    fonte: FontePassagens
    if modo == "ao_vivo":
        from ..nucleo.frota_ao_vivo import frota
        from ..nucleo.gtfs import gtfs
        from ..nucleo.passagens_ao_vivo import FonteAoVivo

        def agora() -> datetime:
            return datetime.now(UTC)

        normal = NormalHistorico.aprender(ler_chegadas(a) for a in arquivos)
        rotulo = _rotulo(arquivos)
        fonte = FonteAoVivo(frota, gtfs)
        gerente = GerenciadorCasos(prefixo_id="AV")
        extras = {"aquecimento_min": AQUECIMENTO_MIN, "esperar": lambda: gtfs.pronto.wait(300)}
        descricao = "ao vivo"
    else:
        dias_gravados = {a.name.split("chegadas-observadas-")[1][:10] for a in arquivos}
        dia_central = cfg.replay_inicio.strftime("%Y-%m-%d") if getattr(cfg, "modo", None) == "replay" else None
        if dia_central in dias_gravados:
            agora = estado.relogio.agora  # a central já está em replay de um dia gravado
            dia = dia_central
        else:
            inicio = datetime.fromisoformat(os.getenv("SENTINELA_REPLAY_INICIO", "2026-11-21T13:20:00+00:00"))
            velocidade = float(os.getenv("SENTINELA_REPLAY_VELOCIDADE", "1"))
            relogio_replay = RelogioReplay(inicio, velocidade, f"replay de {inicio:%d/%m}")
            agora, dia = relogio_replay.agora, inicio.strftime("%Y-%m-%d")
        alvo = [a for a in arquivos if dia in a.name]
        outros = [a for a in arquivos if dia not in a.name]
        if not alvo or not outros:
            log.warning("sem chegadas do dia %s e de outros dias em %s: orquestrador desligado", dia, pasta)
            return None
        normal = NormalHistorico.aprender(ler_chegadas(a) for a in outros)
        rotulo = _rotulo(outros)
        fonte = FonteReplay(ler_chegadas(alvo[0]))
        gerente = GerenciadorCasos()
        descricao = f"replay de {dia[8:10]}/{dia[5:7]}"

    sentinela = Sentinela(normal, rotulo_normal=rotulo)
    ferr = Ferramentas(sentinela, normal, agora=agora, repositorio=estado.repositorio)
    ferramentas = ferr.lista()
    cliente = ClienteLLM()
    if not cliente.configurado:
        log.warning("OPENROUTER_API_KEY vazia: a Sentinela roda; casos de prioridade alta vão ao operador sem IA")
    gerente.continuar_de(estado.repositorio.maior_numero(gerente.prefixo_id))  # casos recuperados do banco
    o = Orquestrador(
        fonte=fonte,
        sentinela=sentinela,
        gerente=gerente,
        investigador=Investigador(cliente, cfg.investigador_model, ferramentas, agora=agora),
        critico=Critico(cliente, cfg.critico_model, ferramentas, agora=agora, reserva=cfg.critico_fallback),
        aprendiz=Aprendiz(cliente, cfg.aprendiz_model, agora=agora),
        repositorio=estado.repositorio,
        eventos=estado.eventos,
        agora=agora,
        relogio_replay=relogio_replay,
        ia_ligada=cliente.configurado,
        fonte_estado=fonte_estado,
        **extras,
    )
    o.ferramentas = ferr  # o agente do passageiro reusa `alternativas`
    if getattr(cfg, "planejador_ativo", False):
        o.planejador = estado.planejador = _montar_planejador(estado, agora, ao_vivo=modo == "ao_vivo")
    fonte_estado.ok(f"{descricao}: normal aprendido nos {rotulo}")
    log.info("orquestrador montado: %s, normal dos %s", descricao, rotulo)
    return o
