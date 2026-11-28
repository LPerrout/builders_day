"""Orquestrador ao vivo: liga dados reais, Sentinela, agentes, política e operador.

A cada 30 s, em segundo plano:
    posições ao vivo → passagens por ponto → Sentinela (regras) → casos
    → Investigador (IA) → Crítico (IA, outro fornecedor) → política de risco → operador

- Sem dado inventado: os casos nascem das posições reais (API de frota ou GTFS-RT da SMTR).
- O "normal" vem dos três sábados do acervo do desafio (chegadas observadas, 10h–11h30).
- Aquecimento: a Sentinela só avalia depois de 15 min de passagens ao vivo. Antes disso
  não há como saber se um ponto está sem ônibus ou se o sistema acabou de ligar.
- Orçamento de IA: só prioridade alta e média vão aos agentes, no máximo 2 por ciclo e 30 por hora.
  Sem OPENROUTER_API_KEY, os casos de prioridade alta vão ao operador só com a evidência da regra.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..config import config
from ..dominio.modelos import CasoDetalhe, PassoAgente, Prioridade, StatusCaso
from ..nucleo.fontes import registro_fontes
from ..nucleo.frota_ao_vivo import frota
from ..nucleo.gtfs import gtfs
from ..nucleo.passagens_ao_vivo import FonteAoVivo
from ..servicos.eventos import Canal
from ..servicos.repositorio import Repositorio
from .critico import Critico
from .ferramentas import Ferramentas
from .investigador import Investigador
from .llm import ClienteLLM
from .normal import NormalHistorico
from .passagens import ler_chegadas
from .politica import encaminhar
from .sentinela import GerenciadorCasos, Sentinela

log = logging.getLogger(__name__)

PASTA_HISTORICO = Path(__file__).resolve().parents[2] / "dados_historicos"
CICLO_S = 30
AQUECIMENTO_MIN = 15
MAX_IA_POR_CICLO = 2
MAX_IA_POR_HORA = 30
PRIORIDADES_PARA_IA = {Prioridade.alta, Prioridade.media}
STATUS_PARA_OPERADOR = {StatusCaso.aguardando_operador, StatusCaso.contestado, StatusCaso.nao_verificado}

registro_fontes.registrar("sentinela", "Detecção ao vivo (Sentinela)", "passagens calculadas do GPS ao vivo")


def _agora() -> datetime:
    return datetime.now(UTC)


class Orquestrador:
    def __init__(self, repositorio: Repositorio, eventos: Canal) -> None:
        self.repo = repositorio
        self.eventos = eventos
        self.fonte_estado = registro_fontes.fonte("sentinela")
        arquivos = sorted(PASTA_HISTORICO.glob("chegadas-observadas-*.csv*"))
        self.normal = NormalHistorico.aprender(ler_chegadas(a) for a in arquivos)
        self.sentinela = Sentinela(self.normal, rotulo_normal="sábados 07, 14 e 21/11 (10h–11h30)")
        self.gerente = GerenciadorCasos(prefixo_id="AV")
        self.fonte = FonteAoVivo(frota, gtfs)
        self.primeira_passagem: datetime | None = None
        self.passagens_total = 0
        self.fila_ia: deque[CasoDetalhe] = deque()
        self._ia_feitas: deque[float] = deque()
        self.cliente = ClienteLLM()
        ferramentas = Ferramentas(self.sentinela, self.normal, agora=_agora, repositorio=self.repo).lista()
        self.investigador = Investigador(self.cliente, config.investigador_model, ferramentas, agora=_agora)
        self.critico = Critico(
            self.cliente, config.critico_model, ferramentas, agora=_agora, reserva=config.critico_fallback
        )
        self.fonte_estado.ok(f"normal aprendido em {len(arquivos)} sábados: {self.normal.resumo()}")

    # ------------------------------------------------------------------ ciclo

    def iniciar(self) -> None:
        threading.Thread(target=lambda: asyncio.run(self._laco()), name="orquestrador", daemon=True).start()

    async def _laco(self) -> None:
        await asyncio.to_thread(gtfs.pronto.wait, 300)
        while True:
            try:
                await asyncio.to_thread(self.detectar)
                await self.investigar_fila()
            except Exception:  # noqa: BLE001 - o laço nunca pode morrer
                log.exception("Falha no ciclo do orquestrador")
            await asyncio.sleep(CICLO_S)

    def detectar(self) -> None:
        agora = _agora()
        novas = self.fonte.novas_ate(agora)
        self.sentinela.alimentar(novas)
        self.passagens_total += len(novas)
        if novas and self.primeira_passagem is None:
            self.primeira_passagem = agora
        if self.primeira_passagem is None:
            self.fonte_estado.ok("aguardando as primeiras passagens dos ônibus ao vivo")
            return
        decorrido = (agora - self.primeira_passagem) / timedelta(minutes=1)
        if decorrido < AQUECIMENTO_MIN:
            self.fonte_estado.ok(
                f"aquecendo: {self.passagens_total} passagens; começa a detectar em {AQUECIMENTO_MIN - decorrido:.0f} min"
            )
            return
        mudancas = self.gerente.aplicar(self.sentinela.avaliar(agora), agora)
        for m in mudancas:
            self.repo.salvar_caso(m.caso)
            if m.acao == "aberto":
                self._encaminhar_novo(m.caso, agora)
            self.eventos.publicar("caso", {"id": m.caso.id, "status": m.caso.status.value})
        self.fonte_estado.ok(
            f"ativa: {self.passagens_total} passagens desde o início, {len(self.gerente.abertos())} casos abertos"
        )

    def _encaminhar_novo(self, caso: CasoDetalhe, agora: datetime) -> None:
        if caso.prioridade not in PRIORIDADES_PARA_IA:
            return  # fica registrado como detectado; não ocupa a IA nem o operador
        if self.cliente.configurado:
            self.fila_ia.append(caso)
        elif caso.prioridade is Prioridade.alta:
            caso.status = StatusCaso.aguardando_operador
            caso.motivo_humano = "A IA está desligada neste ambiente. O caso vem só com a evidência da regra."
            caso.passos.append(PassoAgente(em=agora, agente="politica", acao="sem_ia", resumo=caso.motivo_humano))

    # ------------------------------------------------------------------ agentes

    async def investigar_fila(self) -> None:
        limite_hora = time.time() - 3600
        while self._ia_feitas and self._ia_feitas[0] < limite_hora:
            self._ia_feitas.popleft()
        feitos = 0
        while self.fila_ia and feitos < MAX_IA_POR_CICLO and len(self._ia_feitas) < MAX_IA_POR_HORA:
            caso = self.fila_ia.popleft()
            if caso.status is not StatusCaso.novo:
                continue  # encerrado ou já tratado enquanto esperava
            self._ia_feitas.append(time.time())
            feitos += 1
            await self._investigar(caso)

    async def _investigar(self, caso: CasoDetalhe) -> None:
        self.eventos.publicar("caso", {"id": caso.id, "status": "investigando"})
        await self.investigador.investigar(caso)
        if caso.status is StatusCaso.em_revisao:
            self.eventos.publicar("caso", {"id": caso.id, "status": "em_revisao"})
            await self.critico.revisar(caso)
            d = caso.dossie
            rota = encaminhar(
                caso.parecer,
                d.nivel_sugerido if d else None,  # type: ignore[arg-type]
                d.pontos_afetados if d else None,
                provas_verificadas=bool(d and d.provas and all(p.verificada for p in d.provas)),
            )
            caso.status = rota.status
            caso.passos.append(PassoAgente(em=_agora(), agente="politica", acao="decidir_destino", resumo=rota.motivo))
            if rota.status in STATUS_PARA_OPERADOR:
                caso.motivo_humano = rota.motivo
            elif rota.status is StatusCaso.publicado:
                aviso = self.repo.publicar_automatico(caso, _agora())
                if aviso is not None:
                    self.eventos.publicar("aviso", aviso.model_dump(mode="json"))
        elif caso.status is StatusCaso.nao_verificado:
            caso.motivo_humano = "A investigação não conseguiu comprovar todas as provas. Confira a evidência da regra."
        caso.atualizado_em = _agora()
        self.repo.salvar_caso(caso)
        self.eventos.publicar("caso", {"id": caso.id, "status": caso.status.value})
