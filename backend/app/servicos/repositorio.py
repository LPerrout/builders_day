"""Repositório de casos, decisões e avisos.

Versão em memória para o esqueleto. A troca por Postgres mantém esta interface:
quem consome (API, agentes) não muda.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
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


NOMES_ETAPA = {
    "sentinela": "Sentinela detectou",
    "investigador": "Investigador",
    "recibos": "Provas checadas",
    "critico": "Crítico",
    "politica": "Encaminhado",
    "operador": "Operador decidiu",
}


NAO_SAO_CONSULTAS = {"pensou", "resposta", "falhou"}
STATUS_ENCERRADOS = {StatusCaso.publicado, StatusCaso.arquivado, StatusCaso.rejeitado}
AGENTES_QUE_ENCERRAM = {"politica", "sentinela", "sistema", "operador"}
VALIDADE_AVISO = timedelta(minutes=60)


def consultas_por_investigacao(caso: CasoDetalhe) -> list[int]:
    """Chamadas de ferramenta com recibo, por investigação (a 2ª vem depois da contestação do Crítico).
    Não conta `pensou`, `resposta`, `falhou` nem chamadas recusadas por limite (essas não têm recibo)."""
    rodadas: list[int] = []
    anterior: str | None = None
    for p in caso.passos:
        if p.agente == "investigador" and anterior not in (None, "investigador"):
            rodadas.append(0)  # o Investigador voltou depois de outra etapa: nova investigação
        elif p.agente == "investigador" and not rodadas:
            rodadas.append(0)
        if p.agente == "investigador" and p.acao not in NAO_SAO_CONSULTAS and p.resumo.startswith("["):
            rodadas[-1] += 1
        anterior = p.agente
    return rodadas


def motivo_encerramento(caso: CasoDetalhe) -> str | None:
    if caso.status not in STATUS_ENCERRADOS:
        return None
    for p in reversed(caso.passos):
        if p.agente in AGENTES_QUE_ENCERRAM:
            return p.resumo
    return None


def progresso(caso: CasoDetalhe) -> list[str]:
    """Resumo das etapas para o card da fila: quem já trabalhou no caso, em ordem."""
    etapas: list[str] = []
    rodadas = consultas_por_investigacao(caso)
    rotulo_inv = "Investigador (" + " + ".join(str(n) for n in rodadas) + " consultas)" if rodadas else "Investigador"
    for p in caso.passos:
        nome = NOMES_ETAPA.get(p.agente, p.agente)
        if p.agente == "investigador":
            nome = rotulo_inv
        elif p.agente == "critico" and caso.parecer:
            nome = f"Crítico {caso.parecer.veredito.value.replace('_', ' ')}"
        if not etapas or etapas[-1] != nome:
            etapas.append(nome)
    if caso.status.value in ("investigando", "em_revisao") and caso.etapa_atual:
        etapas.append(f"{NOMES_ETAPA.get(caso.etapa_atual, caso.etapa_atual)} trabalhando…")
    return etapas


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
        self.ao_mudar: Callable[[], None] | None = None  # o banco (se houver) é avisado para gravar

    def _mudou(self) -> None:
        if self.ao_mudar is not None:
            self.ao_mudar()

    # -------------------------------------------------------------- casos

    def salvar_caso(self, caso: CasoDetalhe) -> None:
        with self._lock:
            self._casos[caso.id] = caso
        self._mudou()

    def listar_casos(self, status: StatusCaso | None = None) -> list[CasoResumo]:
        with self._lock:
            casos = list(self._casos.values())
        if status is not None:
            casos = [c for c in casos if c.status == status]
        ordem = {"alta": 0, "media": 1, "baixa": 2, "normal": 3}
        casos.sort(
            key=lambda c: (c.status not in STATUS_ABERTOS, ordem[c.prioridade.value], -c.detectado_em.timestamp())
        )
        return [
            CasoResumo(
                **{
                    **c.model_dump(include=set(CasoResumo.model_fields)),
                    "progresso": progresso(c),
                    "motivo_encerramento": motivo_encerramento(c),
                }
            )
            for c in casos
        ]

    def obter_caso(self, id_caso: str) -> CasoDetalhe:
        with self._lock:
            caso = self._casos.get(id_caso)
        if caso is None:
            raise CasoNaoEncontrado(id_caso)
        return caso

    def todos_os_casos(self) -> list[CasoDetalhe]:
        with self._lock:
            return list(self._casos.values())

    def maior_numero(self, prefixo: str) -> int:
        """Maior número de caso já usado com este prefixo (a Sentinela continua dali depois de um reinício)."""
        maior = 0
        for c in self.todos_os_casos():
            pre, _, num = c.id.partition("-")
            if pre == prefixo and num.isdigit():
                maior = max(maior, int(num))
        return maior

    # -------------------------------------------------------------- decisão humana

    def registrar_decisao(
        self, id_caso: str, entrada: DecisaoEntrada, operador: str, agora: datetime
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
            if entrada.decisao is DecisaoHumana.rejeitou and not (entrada.motivo or "").strip():
                raise DecisaoInvalida("Para rejeitar, informe o motivo.")

            texto = (entrada.texto_final or "").strip() or (caso.dossie.texto_sugerido if caso.dossie else None)
            nivel = caso.dossie.nivel_sugerido if caso.dossie else NivelAviso.nenhum
            if entrada.decisao is DecisaoHumana.ajustou and entrada.nivel is not None:
                nivel = entrada.nivel
            caso.decisao = Decisao(
                decisao=entrada.decisao,
                operador=operador,
                decidido_em=agora,
                texto_final=texto if entrada.decisao is not DecisaoHumana.rejeitou else entrada.texto_final,
                nivel=nivel if entrada.decisao is not DecisaoHumana.rejeitou else None,
                motivo=(entrada.motivo or "").strip() or None,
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
        self._mudou()
        return caso, aviso

    def publicar_automatico(self, caso: CasoDetalhe, agora: datetime) -> Aviso | None:
        """Aviso publicado pela política de risco (baixo impacto e confiança alta), sem operador."""
        if not caso.dossie or not caso.dossie.texto_sugerido or caso.dossie.nivel_sugerido is NivelAviso.nenhum:
            return None
        aviso = Aviso(
            id_caso=caso.id,
            linha=caso.linha,
            stop_ids=[caso.stop_id] if caso.stop_id else [],
            texto=caso.dossie.texto_sugerido,
            nivel=caso.dossie.nivel_sugerido,
            publicado_em=agora,
            aprovado_por="publicação automática (baixo risco)",
        )
        with self._lock:
            self._avisos.append(aviso)
        self._mudou()
        return aviso

    # -------------------------------------------------------------- avisos e manual

    def publicar_aviso(self, aviso: Aviso) -> None:
        """Aviso publicado sem operador (a política de risco julgou de baixo risco). Fica registrado como os outros."""
        with self._lock:
            self._avisos.append(aviso)
        self._mudou()

    def todos_os_avisos(self) -> list[Aviso]:
        """Na ordem de publicação (a lista só cresce)."""
        with self._lock:
            return list(self._avisos)

    def expirar_avisos(self, id_caso: str, agora: datetime, motivo: str) -> int:
        """Marca os avisos do caso como expirados (não apaga: seguem no registro). Devolve quantos expiraram."""
        n = 0
        with self._lock:
            for a in self._avisos:
                if a.id_caso == id_caso and a.expirado_em is None:
                    a.expirado_em, a.motivo_expiracao = agora, motivo
                    n += 1
        if n:
            self._mudou()
        return n

    def avisos_ativos(
        self, linha: str | None = None, stop_id: str | None = None, agora: datetime | None = None
    ) -> list[Aviso]:
        """Só os que valem agora: não expirados pela Sentinela e com menos de 60 min de publicados."""
        with self._lock:
            avisos = [a for a in self._avisos if a.expirado_em is None]
        if agora is not None:
            avisos = [a for a in avisos if agora - a.publicado_em < VALIDADE_AVISO]
        if linha:
            avisos = [a for a in avisos if a.linha == linha]
        if stop_id:
            avisos = [a for a in avisos if not a.stop_ids or stop_id in a.stop_ids]
        return sorted(avisos, key=lambda a: a.publicado_em, reverse=True)

    def salvar_regra(self, regra: RegraManual) -> None:
        with self._lock:
            self._regras.append(regra)
        self._mudou()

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
        por_tipo: dict[str, int] = {}
        tempos: dict[str, list[int]] = {}
        for c in casos:
            if c.detectado_em.date() == agora.date():
                por_tipo[c.tipo.value] = por_tipo.get(c.tipo.value, 0) + 1
            for p in c.passos:
                if p.ms is not None:
                    tempos.setdefault(p.agente, []).append(p.ms)
        return Metricas(
            aguardando_operador=sum(1 for c in casos if c.status in STATUS_DECIDIVEIS and c.decisao is None),
            casos_hoje_por_tipo=por_tipo,
            tempo_medio_etapa_ms={k: round(sum(v) / len(v)) for k, v in tempos.items()},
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
