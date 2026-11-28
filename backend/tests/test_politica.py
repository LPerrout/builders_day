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


def test_aviso_ativo_sempre_chama_operador():
    r = encaminhar(parecer(Veredito.confirma, 0.99), NivelAviso.ativo, 1, provas_verificadas=True)
    assert r.status is StatusCaso.aguardando_operador


def test_baixo_impacto_e_confiante_publica_sozinho():
    r = encaminhar(parecer(Veredito.confirma, 0.9), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.publicado


def test_critico_derruba_com_confianca_arquiva():
    r = encaminhar(parecer(Veredito.derruba, 0.91), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.arquivado


def test_critico_discorda_fica_contestado():
    r = encaminhar(parecer(Veredito.enfraquece, 0.6), NivelAviso.generico, 3, provas_verificadas=True)
    assert r.status is StatusCaso.contestado
