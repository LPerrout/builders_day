"""Fonte principal (API de frota) testada com um minuto real do acervo do desafio.

`tests/dados/gps_483_um_minuto.json`: 130 registros reais da linha 483 (21/11/2026 13:30 UTC,
mesmo formato da API its.mobilidade.rio), mais um registro com relógio errado e um fora do município.
"""

import json
from datetime import datetime
from pathlib import Path

from app.nucleo.frota_ao_vivo import FrotaAoVivo

DADOS = json.loads((Path(__file__).parent / "dados" / "gps_483_um_minuto.json").read_text())
MINUTO = DADOS["minuto_utc"]
AGORA = datetime.fromisoformat(MINUTO.replace("Z", "+00:00")).timestamp() + 60


def test_le_minuto_real_da_api_de_frota():
    f = FrotaAoVivo()
    n = f.ingerir_registros_its(DADOS["registros"], MINUTO)
    assert n == 27  # veículos distintos válidos no minuto
    veiculos = f.veiculos_da_linha("483", agora=AGORA)
    assert len(veiculos) == 27
    assert all(v["fonte"] == "its" for v in veiculos)


def test_descarta_relogio_errado_e_fora_do_municipio():
    f = FrotaAoVivo()
    f.ingerir_registros_its(DADOS["registros"], MINUTO)
    ids = {v["id_veiculo"] for v in f.veiculos_da_linha("483", agora=AGORA)}
    assert "TESTE-RELOGIO" not in ids
    assert "TESTE-FORA" not in ids


def test_resumo_mostra_fonte_e_cobertura():
    f = FrotaAoVivo()
    assert f.resumo_fonte()["fonte_posicoes"] is None
    n = f.ingerir_registros_its(DADOS["registros"], MINUTO)
    f._marcar_fonte("its", n)
    r = f.resumo_fonte()
    assert r["fonte_posicoes"] == "its"
    assert 0 < r["cobertura_estimada"] < 1
