"""Regra de "não ver o futuro" (README da trilha)."""

from datetime import UTC, datetime

from app.nucleo.disponibilidade import disponivel

T = datetime(2026, 11, 21, 13, 47, 20, tzinfo=UTC)


def test_registro_antes_de_t_e_recebido_em_minuto_anterior_vale():
    assert disponivel(datetime(2026, 11, 21, 13, 46, 50, tzinfo=UTC), datetime(2026, 11, 21, 13, 46, tzinfo=UTC), T)


def test_recebido_no_mesmo_minuto_de_t_ainda_nao_vale():
    assert not disponivel(datetime(2026, 11, 21, 13, 46, 50, tzinfo=UTC), datetime(2026, 11, 21, 13, 47, tzinfo=UTC), T)


def test_registro_do_futuro_nao_vale():
    assert not disponivel(datetime(2026, 11, 21, 13, 47, 30, tzinfo=UTC), datetime(2026, 11, 21, 13, 46, tzinfo=UTC), T)
