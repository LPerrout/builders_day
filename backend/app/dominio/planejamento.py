"""Contrato do Planejador: diagnóstico do dia por linha e sentido, com sugestão de oferta para a SMTR.

Só fala de OFERTA (intervalo real × programado, comboios, buracos, veículos ativos). Não há dado de
passageiros (bilhetagem), então nada aqui fala de demanda ou lotação.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ClassePlanejamento(str, Enum):
    reforco = "reforco"
    regulacao = "regulacao"
    excesso_oferta = "excesso_oferta"
    ok = "ok"
    dados_insuficientes = "dados_insuficientes"


class StatusSugestao(str, Enum):
    pendente = "pendente"
    aceita = "aceita"
    descartada = "descartada"


class DecisaoPlanejamento(BaseModel):
    decisao: StatusSugestao
    operador: str
    decidido_em: datetime
    motivo: str | None = None
    classe: ClassePlanejamento = Field(description="Classe da sugestão decidida (registro)")
    sugestao: str = Field(description="Texto da sugestão no momento da decisão (registro)")


class DecisaoPlanejamentoEntrada(BaseModel):
    decisao: Literal["aceitar", "descartar"]
    motivo: str | None = Field(None, max_length=120, description="Opcional")


class BaseDados(BaseModel):
    minutos_observados: int
    n_passagens: int
    n_intervalos: int
    texto: str = Field(description='Ex.: "baseado em 2h40 de hoje, 1.240 passagens"')


class IndicadoresLinha(BaseModel):
    casos_hoje: dict[str, int] = Field(description="buraco, comboio e atraso detectados hoje na linha/sentido")
    intervalo_real_mediano_min: float | None = Field(
        None, description="Mediana dos intervalos entre passagens de ônibus diferentes nos pontos"
    )
    intervalo_real_medio_min: float | None = Field(
        None, description="Minutos observados ÷ passagens por ponto (mesma conta do programado). Entra na razão"
    )
    intervalo_programado_min: float | None = Field(
        None, description="GTFS frequencies.txt na janela observada: minutos ÷ viagens programadas"
    )
    razao_intervalo: float | None = Field(
        None, description="real médio ÷ programado (> 1: ônibus mais espaçados que o programado)"
    )
    razao_ultima_hora: float | None = Field(None, description="A mesma razão só na última hora observada")
    veiculos_ativos: int = Field(description="Veículos distintos com posição nos últimos 15 min")


class DiagnosticoLinha(BaseModel):
    linha: str
    sentido: str
    classe: ClassePlanejamento
    sugestao: str | None = Field(None, description="Texto da regra; None em dados_insuficientes")
    motivo_sem_sugestao: str | None = None
    encaminhar_para: str | None = Field(None, description='"estrategista" quando o problema é regularidade')
    indicadores: IndicadoresLinha
    base: BaseDados
    status: StatusSugestao = StatusSugestao.pendente
    decisao: DecisaoPlanejamento | None = None
    casos_exemplo: list[str] = Field([], description="Ids dos casos de hoje que sustentam a sugestão")


class Planejamento(BaseModel):
    gerado_em: datetime
    dia: str = Field(description="Dia do Rio a que o diagnóstico se refere (AAAA-MM-DD)")
    minutos_observados: int
    n_passagens: int
    base_texto: str = Field(description='Ex.: "baseado em 5h10 de dados de hoje"')
    aviso: str
    ressalvas: list[str] = []
    linhas: list[DiagnosticoLinha]
