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


def test_nada_alem_de_confirma_publica_sozinho():
    """Aviso automático só com o Crítico confirmando: qualquer outro veredito, sem parecer ou sem prova não publica."""
    for nivel in NivelAviso:
        for pontos in (0, 1, 5, 6, 30):
            for confianca in (0.0, 0.5, 0.85, 0.99, 1.0):
                for v in (Veredito.enfraquece, Veredito.derruba, Veredito.pede_mais_prova):
                    r = encaminhar(parecer(v, confianca), nivel, pontos, provas_verificadas=True)
                    assert r.status is not StatusCaso.publicado, (v, confianca, nivel, pontos)
                sem_parecer = encaminhar(None, nivel, pontos, provas_verificadas=True)
                assert sem_parecer.status is not StatusCaso.publicado
                nao_verificado = encaminhar(
                    parecer(Veredito.confirma, confianca), nivel, pontos, provas_verificadas=False
                )
                assert nao_verificado.status is StatusCaso.nao_verificado
