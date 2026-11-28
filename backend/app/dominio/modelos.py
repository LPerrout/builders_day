"""Contratos da API e dos agentes.

Este arquivo é o contrato entre as frentes (T1). Mudou aqui, avise o time:
o frontend espelha estes tipos em `frontend/lib/types.ts`.

Convenções:
- Todo horário é UTC (datetime com fuso). A tela converte para a hora do Rio.
- Identificadores (linha, stop_id, id_veiculo) são sempre texto: "006" não é 6.
- Confiança e risco vão de 0 a 1.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- enums


class ModoRelogio(str, Enum):
    ao_vivo = "ao_vivo"
    replay = "replay"


class TipoEvento(str, Enum):
    buraco = "buraco"
    comboio = "comboio"
    desvio = "desvio"
    atraso = "atraso"
    viagem_nao_saiu = "viagem_nao_saiu"
    excesso_velocidade = "excesso_velocidade"


class Prioridade(str, Enum):
    """Cor na tela = prioridade (ISA-101). O tipo vai escrito."""

    alta = "alta"
    media = "media"
    baixa = "baixa"
    normal = "normal"


class StatusCaso(str, Enum):
    novo = "novo"
    investigando = "investigando"
    em_revisao = "em_revisao"  # Crítico avaliando
    contestado = "contestado"  # Crítico discordou duas vezes
    aguardando_operador = "aguardando_operador"
    publicado = "publicado"
    arquivado = "arquivado"  # descartado sozinho pela política, com registro
    rejeitado = "rejeitado"  # operador rejeitou
    nao_verificado = "nao_verificado"  # estourou limite/tempo ou prova sem recibo


class Veredito(str, Enum):
    confirma = "confirma"
    enfraquece = "enfraquece"
    derruba = "derruba"
    pede_mais_prova = "pede_mais_prova"


class NivelAviso(str, Enum):
    nenhum = "nenhum"
    generico = "generico"  # Service Alert no feed / app
    ativo = "ativo"  # aviso direto a quem está nos pontos afetados


class DecisaoHumana(str, Enum):
    aceitou = "aceitou"
    rejeitou = "rejeitou"
    ajustou = "ajustou"


# ---------------------------------------------------------------- relógio


class Relogio(BaseModel):
    agora: datetime = Field(description="Instante atual do sistema (UTC)")
    modo: ModoRelogio
    velocidade: float = Field(1.0, description="Multiplicador do replay (1 = tempo real)")
    janela_replay: str | None = Field(None, description='Ex.: "replay de 28/11, 13h–14h"')
    dados_de_exemplo: bool = Field(False, description="True enquanto a API serve mocks. A tela mostra um aviso.")


# ---------------------------------------------------------------- previsão


class PrevisaoVeiculo(BaseModel):
    id_veiculo: str
    linha: str
    destino: str
    stop_id: str
    chegada_p50: datetime
    chegada_p10: datetime
    chegada_p90: datetime
    quantis_min: list[float] = Field(description="20 quantis (5%..95%) em minutos a partir de `agora`, para o dotplot")


class Previsao(BaseModel):
    agora: datetime
    linha: str
    stop_id: str
    stop_name: str
    veiculos: list[PrevisaoVeiculo]


class Ponto(BaseModel):
    stop_id: str
    stop_name: str
    sentido: str
    lat: float | None = None
    lon: float | None = None


class LinhaDemo(BaseModel):
    linha: str
    nome: str
    pontos: list[Ponto]


# ---------------------------------------------------------------- agentes


class Prova(BaseModel):
    descricao: str
    ref: str = Field(description="Recibo: id do dado devolvido por uma ferramenta nesta execução")
    verificada: bool = False


class Dossie(BaseModel):
    hipotese: str
    provas: list[Prova]
    alternativas: list[str]
    passageiros_afetados_estimados: int | None = None
    pontos_afetados: int | None = None
    lacunas: list[str] = []
    texto_sugerido: str | None = None
    nivel_sugerido: NivelAviso = NivelAviso.nenhum
    modelo: str


class Parecer(BaseModel):
    veredito: Veredito
    # Depois da votação, confiança MEDIDA: fração das revisões que deram este veredito (3 de 3 = 1.0).
    # Revisão falha conta contra. Com uma revisão só não há o que medir: fica 0.5 e o caso vai ao operador.
    confianca: float = Field(ge=0, le=1)
    votos_a_favor: int | None = None
    votos_total: int | None = None
    confianca_declarada: float | None = None  # número que o próprio modelo escreveu; só para auditoria
    motivos: str
    furo_encontrado: str | None = None
    modelo: str
    avaliado_em: datetime | None = None


class Recibo(BaseModel):
    """O que uma ferramenta devolveu de verdade numa execução. `Prova.ref` aponta para `id`.

    É o que torna o dossiê auditável: qualquer prova pode ser aberta e conferida contra o dado original.
    """

    id: str = Field(description='Ex.: "R3" (Investigador), "C2.1" (Crítico, revisão 2), "R2-1" (2ª investigação)')
    agente: str
    rodada: int = 1
    ferramenta: str
    argumentos: dict[str, Any]
    resultado: Any
    em: datetime


class PassoAgente(BaseModel):
    em: datetime
    agente: str  # sentinela | investigador | critico | recibos | politica | operador | aprendiz
    acao: str  # nome da ferramenta ou etapa
    resumo: str
    ms: int | None = None
    tokens: int | None = None
    custo_usd: float | None = None


# ---------------------------------------------------------------- casos


class CasoResumo(BaseModel):
    id: str
    chave: str = Field(
        description=(
            "tipo:linha:destino:alvo — um caso por chave aberta. Alvo: o traçado (buraco), "
            "o par de veículos (comboio) ou o veículo (atraso). Não é stop_id."
        )
    )
    tipo: TipoEvento
    prioridade: Prioridade
    status: StatusCaso
    etapa_atual: str | None = None
    linha: str
    sentido: str | None = None
    stop_id: str | None = None
    stop_name: str | None = None
    id_veiculo: str | None = None
    titulo: str
    detectado_em: datetime
    atualizado_em: datetime
    confianca: float | None = None
    votos_a_favor: int | None = None  # da revisão independente; None antes do Crítico
    votos_total: int | None = None
    risco: float | None = None
    progresso: list[str] = Field(default_factory=list, description="Etapas dos agentes, em ordem, para o card da fila")


class CasoDetalhe(CasoResumo):
    descricao: str
    evidencia_regra: str
    confianca_regra: float
    detector: str
    planejado_min: float | None = Field(None, description="Intervalo planejado (GTFS frequencies)")
    normal_min: float | None = Field(None, description="Normal do trecho no horário")
    observado_min: float | None = None
    motivo_humano: str | None = Field(None, description="Por que veio para o operador")
    dossie: Dossie | None = None
    parecer: Parecer | None = None
    passos: list[PassoAgente] = []
    recibos: list[Recibo] = Field([], description="Dado completo de cada consulta citada nas provas")
    decisao: Decisao | None = None


class DecisaoEntrada(BaseModel):
    """O nome do operador vem da sessão autenticada, não do corpo da requisição."""

    decisao: DecisaoHumana
    texto_final: str | None = Field(None, max_length=280)
    nivel: NivelAviso | None = Field(None, description="Ao ajustar, o operador pode mudar o nível do aviso")
    motivo: str | None = Field(None, max_length=120, description="Obrigatório ao rejeitar")


class Decisao(BaseModel):
    decisao: DecisaoHumana
    operador: str
    decidido_em: datetime
    texto_final: str | None = None
    nivel: NivelAviso | None = None
    motivo: str | None = None


class Aviso(BaseModel):
    id_caso: str
    linha: str
    stop_ids: list[str]
    texto: str
    nivel: NivelAviso
    publicado_em: datetime
    aprovado_por: str


# ---------------------------------------------------------------- métricas e manual


class Metricas(BaseModel):
    casos_abertos: int
    casos_para_operador_ultima_hora: int
    meta_casos_por_hora: int = 6  # referência EEMUA 191 (< 1 alarme / 10 min)
    decisoes_total: int
    concordancia_ia_operador: float | None = Field(
        None,
        description=(
            "Parcela de decisões em que o operador concordou com a recomendação "
            "(aceitou ou ajustou = concordou; rejeitou = discordou), sobre todas as decisões"
        ),
    )
    meta_concordancia: float = 0.85
    previsao_dentro_2min: float | None = None
    previsao_amostras: int = 0
    aguardando_operador: int = 0
    casos_hoje_por_tipo: dict[str, int] = {}
    tempo_medio_etapa_ms: dict[str, float] = {}
    # antes × depois do Aprendiz (concordância medida fora dos casos que serviram de treino)
    aceitas_sem_ajuste: float | None = Field(
        None, description="Parcela de decisões 'aceitou' (sem ajuste) sobre o total de decisões"
    )
    concordancia_antes_aprendiz: float | None = Field(
        None, description="Concordância das decisões tomadas antes da primeira regra do manual (ou todas, sem regra)"
    )
    decisoes_antes_aprendiz: int = 0
    concordancia_depois_aprendiz: float | None = Field(
        None,
        description=(
            "Concordância das decisões tomadas depois da primeira regra do manual, "
            "excluindo os casos que serviram de treino (origem_decisoes). None se não houver"
        ),
    )
    decisoes_depois_aprendiz: int = 0
    regras_ativas: int = 0


class RegraManual(BaseModel):
    id: str
    regra: str
    origem_decisoes: list[str]
    ativa: bool
    criada_em: datetime


CasoDetalhe.model_rebuild()
