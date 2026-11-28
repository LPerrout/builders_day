"""Repositório de casos, decisões e avisos.

Versão em memória para o esqueleto. A troca por Postgres mantém esta interface:
quem consome (API, agentes) não muda.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

from ..dominio.modelos import (
    Aviso,
    CasoDetalhe,
    CasoResumo,
    Decisao,
    DecisaoEntrada,
    DecisaoHumana,
    Metricas,
    NivelAviso,
    PassoAgente,
    RegraManual,
    StatusCaso,
)

STATUS_ABERTOS = {
    StatusCaso.novo,
    StatusCaso.investigando,
    StatusCaso.em_revisao,
    StatusCaso.contestado,
    StatusCaso.aguardando_operador,
    StatusCaso.nao_verificado,
}
STATUS_DECIDIVEIS = {StatusCaso.aguardando_operador, StatusCaso.contestado, StatusCaso.nao_verificado}


class CasoNaoEncontrado(LookupError):
    pass


class DecisaoInvalida(ValueError):
    pass


class Repositorio:
    def __init__(self) -> None:
        self._casos: dict[str, CasoDetalhe] = {}
        self._avisos: list[Aviso] = []
        self._regras: list[RegraManual] = []
        self._lock = threading.Lock()

    # -------------------------------------------------------------- casos

    def salvar_caso(self, caso: CasoDetalhe) -> None:
        with self._lock:
            self._casos[caso.id] = caso

    def listar_casos(self, status: StatusCaso | None = None) -> list[CasoResumo]:
        with self._lock:
            casos = list(self._casos.values())
        if status is not None:
            casos = [c for c in casos if c.status == status]
        ordem = {"alta": 0, "media": 1, "baixa": 2, "normal": 3}
        casos.sort(
            key=lambda c: (c.status not in STATUS_ABERTOS, ordem[c.prioridade.value], -c.detectado_em.timestamp())
        )
        return [CasoResumo(**c.model_dump(include=set(CasoResumo.model_fields))) for c in casos]

    def obter_caso(self, id_caso: str) -> CasoDetalhe:
        with self._lock:
            caso = self._casos.get(id_caso)
        if caso is None:
            raise CasoNaoEncontrado(id_caso)
        return caso

    def todos_os_casos(self) -> list[CasoDetalhe]:
        with self._lock:
            return list(self._casos.values())

    # -------------------------------------------------------------- decisão humana

    def registrar_decisao(
        self, id_caso: str, entrada: DecisaoEntrada, agora: datetime
    ) -> tuple[CasoDetalhe, Aviso | None]:
        with self._lock:
            caso = self._casos.get(id_caso)
            if caso is None:
                raise CasoNaoEncontrado(id_caso)
            if caso.decisao is not None:
                raise DecisaoInvalida("Este caso já foi decidido.")
            if caso.status not in STATUS_DECIDIVEIS:
                raise DecisaoInvalida(f"O caso está em '{caso.status.value}' e não aguarda decisão.")
            if entrada.decisao is DecisaoHumana.ajustou and not (entrada.texto_final or "").strip():
                raise DecisaoInvalida("Para ajustar, envie o texto final do aviso.")

            texto = (entrada.texto_final or "").strip() or (caso.dossie.texto_sugerido if caso.dossie else None)
            nivel = caso.dossie.nivel_sugerido if caso.dossie else NivelAviso.nenhum
            caso.decisao = Decisao(
                decisao=entrada.decisao,
                operador=entrada.operador.strip(),
                decidido_em=agora,
                texto_final=texto if entrada.decisao is not DecisaoHumana.rejeitou else entrada.texto_final,
            )

            aviso: Aviso | None = None
            if entrada.decisao is DecisaoHumana.rejeitou:
                caso.status = StatusCaso.rejeitado
            elif nivel is NivelAviso.nenhum or not texto:
                caso.status = StatusCaso.arquivado
            else:
                caso.status = StatusCaso.publicado
                aviso = Aviso(
                    id_caso=caso.id,
                    linha=caso.linha,
                    stop_ids=[caso.stop_id] if caso.stop_id else [],
                    texto=texto,
                    nivel=nivel,
                    publicado_em=agora,
                    aprovado_por=caso.decisao.operador,
                )
                self._avisos.append(aviso)

            caso.etapa_atual = None
            caso.atualizado_em = agora
            caso.passos.append(
                PassoAgente(
                    em=agora,
                    agente="operador",
                    acao=entrada.decisao.value,
                    resumo=f"{caso.decisao.operador} {entrada.decisao.value} · status {caso.status.value}",
                )
            )
            return caso, aviso

    # -------------------------------------------------------------- avisos e manual

    def avisos_ativos(self, linha: str | None = None, stop_id: str | None = None) -> list[Aviso]:
        with self._lock:
            avisos = list(self._avisos)
        if linha:
            avisos = [a for a in avisos if a.linha == linha]
        if stop_id:
            avisos = [a for a in avisos if not a.stop_ids or stop_id in a.stop_ids]
        return sorted(avisos, key=lambda a: a.publicado_em, reverse=True)

    def salvar_regra(self, regra: RegraManual) -> None:
        with self._lock:
            self._regras.append(regra)

    def manual(self) -> list[RegraManual]:
        with self._lock:
            return list(self._regras)

    # -------------------------------------------------------------- métricas

    @staticmethod
    def _concordancia(decisoes: list[Decisao]) -> float | None:
        """Aceitou ou ajustou = concordou com a recomendação; rejeitou = discordou."""
        if not decisoes:
            return None
        return sum(1 for d in decisoes if d.decisao is not DecisaoHumana.rejeitou) / len(decisoes)

    def metricas(self, agora: datetime) -> Metricas:
        casos = self.todos_os_casos()
        regras = self.manual()
        decididos = [c for c in casos if c.decisao is not None]
        decisoes = [c.decisao for c in decididos if c.decisao]
        concordam = sum(1 for d in decisoes if d.decisao is not DecisaoHumana.rejeitou)
        aceitas = sum(1 for d in decisoes if d.decisao is DecisaoHumana.aceitou)

        # Antes x depois do Aprendiz: os casos que originaram regras não entram no "depois" (seriam circulares).
        if regras:
            corte = min(r.criada_em for r in regras)
            treino = {i for r in regras for i in r.origem_decisoes}
            antes = [c.decisao for c in decididos if c.decisao and c.decisao.decidido_em < corte]
            depois = [
                c.decisao for c in decididos if c.decisao and c.decisao.decidido_em >= corte and c.id not in treino
            ]
        else:
            antes, depois = decisoes, []

        uma_hora = agora - timedelta(hours=1)
        para_operador = sum(1 for c in casos if c.motivo_humano and c.detectado_em >= uma_hora)
        return Metricas(
            casos_abertos=sum(1 for c in casos if c.status in STATUS_ABERTOS),
            casos_para_operador_ultima_hora=para_operador,
            decisoes_total=len(decididos),
            concordancia_ia_operador=(concordam / len(decisoes)) if decisoes else None,
            aceitas_sem_ajuste=(aceitas / len(decisoes)) if decisoes else None,
            concordancia_antes_aprendiz=self._concordancia(antes),
            decisoes_antes_aprendiz=len(antes),
            concordancia_depois_aprendiz=self._concordancia(depois),
            decisoes_depois_aprendiz=len(depois),
            regras_ativas=sum(1 for r in regras if r.ativa),
        )
