import json
from datetime import timedelta

from app.agentes.estrategista import estrategista_para_ferramenta, sugerir_retencao
from app.agentes.normal import NormalHistorico
from app.agentes.sentinela import Sentinela
from tests.test_sentinela import T0, historico, p


def _cenario(offsets_min: list[float]) -> tuple[Sentinela, NormalHistorico]:
    """Veículos A, B, C... passando nos pontos 1..6; `offsets_min` é a hora do ponto 1 de cada um."""
    normal = NormalHistorico.aprender([historico(8)])
    s = Sentinela(normal)
    for nome, off in zip("ABCD", offsets_min, strict=False):
        s.alimentar(p(f"V{nome}", seq, T0 + timedelta(minutes=off + (seq - 1) * 2)) for seq in range(1, 7))
    return s, normal


AGORA = T0 + timedelta(minutes=31)


def test_comboio_gera_sugestao_para_o_de_tras_do_par_colado():
    # VA e VB passam colados (0,5 min); VC vem 17 min atrás de VB
    s, normal = _cenario([0, 0.5, 17.5])
    r = sugerir_retencao(s, normal, "371", "s1", AGORA)
    assert r is not None
    assert r.id_veiculo == "VB"
    assert 1.0 <= r.segurar_min <= 6.0
    assert r.intervalo_antes_min == (0.5, 17.0)
    a, b = r.intervalo_depois_min
    assert abs(a - b) < abs(r.intervalo_antes_min[0] - r.intervalo_antes_min[1])
    assert abs((a + b) - 17.5) < 0.2
    assert "VB" in r.texto and r.premissas
    assert r.motivo == "comboio"
    assert "comboio" in r.texto


def test_buraco_gera_sugestao_para_o_veiculo_a_frente_do_vazio():
    # VA e VB com 4 min (acima de 30% do normal de 8 min: não é comboio); VC vem 23 min atrás de VB
    s, normal = _cenario([0, 4, 27])
    r = sugerir_retencao(s, normal, "371", "s1", T0 + timedelta(minutes=40))
    assert r is not None
    assert r.motivo == "buraco"
    assert r.id_veiculo == "VB"
    assert r.intervalo_antes_min == (4.0, 23.0)
    assert r.intervalo_depois_min == (10.0, 17.0)
    assert "buraco" in r.texto and "4/23" in r.texto and "10/17" in r.texto


def test_limite_de_segurar_respeitado():
    s, normal = _cenario([0, 0.5, 17.5])
    r = sugerir_retencao(s, normal, "371", "s1", AGORA, max_segurar_min=3.0)
    assert r is not None
    assert r.segurar_min == 3.0
    assert r.intervalo_depois_min == (3.5, 14.0)


def test_intervalos_equilibrados_nao_geram_sugestao():
    s, normal = _cenario([0, 8, 16])
    assert sugerir_retencao(s, normal, "371", "s1", AGORA) is None


def test_linha_sem_dados():
    s = Sentinela(NormalHistorico.aprender([historico(8)]))
    assert sugerir_retencao(s, s.normal, "999", "s1", AGORA) is None


def test_ferramenta_devolve_dict_serializavel():
    s, normal = _cenario([0, 0.5, 17.5])
    f = estrategista_para_ferramenta(s, normal, lambda: AGORA)
    assert f.nome == "sugerir_retencao"
    r = f.funcao(linha="371", shape_id="s1")
    assert json.loads(json.dumps(r))["id_veiculo"] == "VB"
    vazio = f.funcao(linha="999", shape_id="s1")
    assert vazio["sugestao"] is None and vazio["motivo"]
    json.dumps(vazio)
