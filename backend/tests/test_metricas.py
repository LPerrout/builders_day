from datetime import UTC, datetime, timedelta

from app.dominio.modelos import CasoDetalhe, Decisao, DecisaoHumana, Prioridade, RegraManual, StatusCaso, TipoEvento
from app.servicos.repositorio import Repositorio

T0 = datetime(2025, 11, 28, 13, 0, tzinfo=UTC)


def caso(id_caso: str, decisao: DecisaoHumana | None = None, decidido_em: datetime | None = None) -> CasoDetalhe:
    c = CasoDetalhe(
        id=id_caso,
        chave=f"buraco:483:ida:{id_caso}",
        tipo=TipoEvento.buraco,
        prioridade=Prioridade.alta,
        status=StatusCaso.aguardando_operador,
        linha="483",
        titulo="Caso de teste",
        detectado_em=T0,
        atualizado_em=T0,
        descricao="d",
        evidencia_regra="e",
        confianca_regra=0.9,
        detector="teste",
    )
    if decisao is not None:
        c.decisao = Decisao(decisao=decisao, operador="Daniel", decidido_em=decidido_em or T0)
    return c


def regra(origem: list[str], criada_em: datetime, ativa: bool = True) -> RegraManual:
    return RegraManual(id=f"R-{criada_em.minute}", regra="r", origem_decisoes=origem, ativa=ativa, criada_em=criada_em)


def test_sem_decisoes_tudo_vazio():
    m = Repositorio().metricas(T0)
    assert m.concordancia_ia_operador is None
    assert m.aceitas_sem_ajuste is None
    assert m.concordancia_antes_aprendiz is None
    assert m.concordancia_depois_aprendiz is None
    assert m.decisoes_antes_aprendiz == 0
    assert m.decisoes_depois_aprendiz == 0
    assert m.regras_ativas == 0


def test_sem_regras_antes_e_geral_e_depois_nulo():
    repo = Repositorio()
    repo.salvar_caso(caso("A", DecisaoHumana.aceitou))
    repo.salvar_caso(caso("B", DecisaoHumana.ajustou))
    repo.salvar_caso(caso("C", DecisaoHumana.rejeitou))
    repo.salvar_caso(caso("D", DecisaoHumana.aceitou))
    m = repo.metricas(T0)
    assert m.concordancia_ia_operador == 0.75
    assert m.concordancia_antes_aprendiz == m.concordancia_ia_operador
    assert m.decisoes_antes_aprendiz == 4
    assert m.concordancia_depois_aprendiz is None
    assert m.decisoes_depois_aprendiz == 0


def test_aceitas_sem_ajuste():
    repo = Repositorio()
    repo.salvar_caso(caso("A", DecisaoHumana.aceitou))
    repo.salvar_caso(caso("B", DecisaoHumana.ajustou))
    repo.salvar_caso(caso("C", DecisaoHumana.rejeitou))
    repo.salvar_caso(caso("D", DecisaoHumana.aceitou))
    m = repo.metricas(T0)
    assert m.aceitas_sem_ajuste == 0.5
    assert m.concordancia_ia_operador == 0.75


def test_separacao_antes_depois_e_exclusao_de_origem():
    repo = Repositorio()
    corte = T0 + timedelta(minutes=10)
    antes = T0 + timedelta(minutes=5)
    depois = T0 + timedelta(minutes=20)
    # antes da regra: 1 concordou, 1 rejeitou (um deles é origem e continua no "antes")
    repo.salvar_caso(caso("A1", DecisaoHumana.rejeitou, antes))
    repo.salvar_caso(caso("A2", DecisaoHumana.aceitou, antes))
    # depois da regra: um caso de treino (excluído), um que concordou, um que rejeitou, outro que ajustou
    repo.salvar_caso(caso("D0", DecisaoHumana.rejeitou, depois))
    repo.salvar_caso(caso("D1", DecisaoHumana.aceitou, depois))
    repo.salvar_caso(caso("D2", DecisaoHumana.ajustou, depois))
    repo.salvar_caso(caso("D3", DecisaoHumana.rejeitou, depois))
    repo.salvar_caso(caso("SEM-DECISAO"))
    repo.salvar_regra(regra(["A1", "D0"], corte))
    repo.salvar_regra(regra(["A2"], corte + timedelta(minutes=1), ativa=False))

    m = repo.metricas(T0 + timedelta(hours=1))
    assert m.decisoes_antes_aprendiz == 2
    assert m.concordancia_antes_aprendiz == 0.5
    assert m.decisoes_depois_aprendiz == 3
    assert m.concordancia_depois_aprendiz == 2 / 3
    assert m.regras_ativas == 1
    assert m.decisoes_total == 6
    assert m.concordancia_ia_operador == 3 / 6
