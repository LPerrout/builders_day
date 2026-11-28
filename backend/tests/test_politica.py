from app.agentes.politica import encaminhar
from app.dominio.modelos import NivelAviso, Parecer, StatusCaso, Veredito


def parecer(veredito: Veredito, confianca: float) -> Parecer:
    return Parecer(veredito=veredito, confianca=confianca, motivos="teste", modelo="teste")


def test_prova_sem_recibo_vai_como_nao_verificado():
    r = encaminhar(parecer(Veredito.confirma, 0.99), NivelAviso.generico, 2, provas_verificadas=False)
    assert r.status is StatusCaso.nao_verificado


def test_confianca_baixa_chama_operador():
    r = encaminhar(parecer(Veredito.confirma, 0.82), NivelAviso.generico, 11, provas_verificadas=True)
    assert r.status is StatusCaso.aguardando_operador
    assert "82%" in r.motivo


def votado(veredito: Veredito, a: int, t: int) -> Parecer:
    return Parecer(
        veredito=veredito, confianca=round(a / t, 2), votos_a_favor=a, votos_total=t, motivos="t", modelo="t"
    )


def test_votacao_fala_em_revisoes_nao_em_porcentagem():
    r = encaminhar(votado(Veredito.confirma, 2, 3), NivelAviso.generico, 2, provas_verificadas=True)
    assert r.status is StatusCaso.aguardando_operador
    assert "2 de 3 revisões" in r.motivo and "3 de 3" in r.motivo and "%" not in r.motivo
    r = encaminhar(votado(Veredito.confirma, 3, 3), NivelAviso.generico, 2, provas_verificadas=True)
    assert r.status is StatusCaso.publicado and "3 de 3 revisões" in r.motivo
    r = encaminhar(votado(Veredito.derruba, 3, 3), NivelAviso.generico, 2, provas_verificadas=True)
    assert r.status is StatusCaso.arquivado


def test_uma_revisao_so_vai_ao_operador():
    r = encaminhar(votado(Veredito.confirma, 1, 1).model_copy(update={"confianca": 0.5}), NivelAviso.generico, 2, True)
    assert r.status is StatusCaso.aguardando_operador and "uma revisão" in r.motivo


def test_aviso_ativo_sempre_chama_operador():
    r = encaminhar(parecer(Veredito.confirma, 0.99), NivelAviso.ativo, 1, provas_verificadas=True)
    assert r.status is StatusCaso.aguardando_operador


def test_baixo_impacto_e_confiante_publica_sozinho():
    r = encaminhar(parecer(Veredito.confirma, 0.9), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.publicado


def test_critico_derruba_com_confianca_arquiva():
    r = encaminhar(parecer(Veredito.derruba, 0.91), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.arquivado


def test_enfraquece_baixo_impacto_registra_sem_operador():
    r = encaminhar(parecer(Veredito.enfraquece, 0.6), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.arquivado
    assert "sem operador" in r.motivo


def test_enfraquece_sem_aviso_registra_sem_operador():
    r = encaminhar(parecer(Veredito.enfraquece, 0.6), NivelAviso.nenhum, None, provas_verificadas=True)
    assert r.status is StatusCaso.arquivado


def test_enfraquece_aviso_ativo_fica_contestado():
    r = encaminhar(parecer(Veredito.enfraquece, 0.6), NivelAviso.ativo, 1, provas_verificadas=True)
    assert r.status is StatusCaso.contestado


def test_enfraquece_muitos_pontos_fica_contestado():
    r = encaminhar(parecer(Veredito.enfraquece, 0.6), NivelAviso.generico, 11, provas_verificadas=True)
    assert r.status is StatusCaso.contestado


def test_pede_mais_prova_fica_contestado():
    r = encaminhar(parecer(Veredito.pede_mais_prova, 0.5), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.contestado
