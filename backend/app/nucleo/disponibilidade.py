"""Regra única de "não ver o futuro" (README da trilha, "O que se pode usar em cada previsão").

Um registro de GPS está disponível no instante T quando:
  1. o `datetime` dele é anterior a T; e
  2. ele foi recebido pelo servidor num minuto anterior ao minuto de T.

Ao vivo, tudo o que já chegou cumpre a regra por construção. Ao reproduzir um dia gravado
(acervo da organização ou o GPS gravado pela onda em `gps_gravado`), quem consulta passa por aqui.
"""

from __future__ import annotations

from datetime import datetime


def minuto_de(t: datetime) -> datetime:
    return t.replace(second=0, microsecond=0)


def disponivel(datetime_registro: datetime, minuto_recebido: datetime, t: datetime) -> bool:
    return datetime_registro < t and minuto_recebido < minuto_de(t)


# A mesma regra em SQL, para a tabela gps_gravado (parâmetro nomeado %(t)s).
SQL_DISPONIVEL = "datetime_veiculo < %(t)s AND minuto_recebido < date_trunc('minute', %(t)s::timestamptz)"
