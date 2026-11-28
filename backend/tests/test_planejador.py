from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.agentes.passagens import Passagem
from app.agentes.planejador import RIO, Planejador, classificar
from app.dominio.modelos import CasoDetalhe, Prioridade, StatusCaso, TipoEvento
from app.dominio.planejamento import BaseDados, ClassePlanejamento, IndicadoresLinha
from app.nucleo.gtfs import GTFS

# 28/11/2026 é sábado
INICIO = datetime(2026, 11, 28, 10, 0, tzinfo=RIO)


def ind(razao=1.0, real=10.0, prog=10.0, buraco=0, comboio=0, atraso=0, ultima_hora=None, ativos=5):
    return IndicadoresLinha(
        casos_hoje={"buraco": buraco, "comboio": comboio, "atraso": atraso},
        intervalo_real_mediano_min=real,
        intervalo_real_medio_min=real,
        intervalo_programado_min=prog,
        razao_intervalo=razao,
        razao_ultima_hora=ultima_hora,
        veiculos_ativos=ativos,
    )


def base(minutos=160, intervalos=120, passagens=1240):
    return BaseDados(minutos_observados=minutos, n_passagens=passagens, n_intervalos=intervalos, texto="")


# ---------------------------------------------------------------------- classificação


def test_reforco():
    c = classificar(ind(razao=1.8, real=18.5, prog=10.3, buraco=3), base())
    assert c.classe == ClassePlanejamento.reforco
    assert c.sugestao == "Avaliar reforço de frota: intervalo real 18,5 min contra 10,3 programados, 3 buracos hoje"


def test_regulacao_liga_ao_estrategista():
    c = classificar(ind(razao=1.1, real=11.0, prog=10.0, comboio=4), base())
    assert c.classe == ClassePlanejamento.regulacao
    assert "4 comboios hoje" in c.sugestao
    assert c.encaminhar_para == "estrategista"


def test_regulacao_nao_vira_reforco_com_razao_normal():
    # comboio + buraco com intervalo médio normal pede regulação, não mais ônibus
    c = classificar(ind(razao=1.0, buraco=5, comboio=3), base())
    assert c.classe == ClassePlanejamento.regulacao


def test_excesso_oferta_sustentado_e_poucos_casos():
    c = classificar(ind(razao=0.5, real=5.0, prog=10.0, ultima_hora=0.55), base())
    assert c.classe == ClassePlanejamento.excesso_oferta
    assert c.sugestao == "Mais ônibus que o programado: intervalo real 5 min contra 10. Avaliar redistribuição"


def test_excesso_nao_sustentado_ou_com_casos_fica_ok():
    assert classificar(ind(razao=0.5, ultima_hora=0.9), base()).classe == ClassePlanejamento.ok
    assert classificar(ind(razao=0.5, buraco=1, comboio=1), base()).classe == ClassePlanejamento.ok


def test_ok():
    c = classificar(ind(razao=1.0), base())
    assert (c.classe, c.sugestao) == (ClassePlanejamento.ok, "Dentro do programado")


def test_razao_alta_sem_buracos_nao_diz_dentro_do_programado():
    c = classificar(ind(razao=2.0, real=20.0, prog=10.0, buraco=1), base())
    assert c.classe == ClassePlanejamento.ok
    assert c.sugestao == (
        "Sem sugestão: intervalo real 20 min contra 10 programados, 1 buraco e 0 comboios hoje. Acompanhar"
    )


def test_dados_insuficientes_sem_sugestao():
    for b in (base(minutos=59), base(intervalos=29)):
        c = classificar(ind(razao=2.0, buraco=5), b)
        assert c.classe == ClassePlanejamento.dados_insuficientes
        assert c.sugestao is None and "dados insuficientes" in c.motivo_sem_sugestao
    sem_prog = classificar(ind(razao=None, prog=None), base())
    assert sem_prog.classe == ClassePlanejamento.dados_insuficientes
    # 1h30 numa linha de 30 min: só 3 ônibus por ponto, pouco para comparar com o programado
    curta = classificar(ind(razao=0.5, real=15.0, prog=30.0), base(minutos=90))
    assert (
        curta.classe == ClassePlanejamento.dados_insuficientes
        and "4 intervalos programados" in curta.motivo_sem_sugestao
    )


# ---------------------------------------------------------------------- GTFS: intervalo programado


def gtfs_falso() -> GTFS:
    g = GTFS()
    g._calendario = {"S_REG": ({5}, "20221231", "20271231"), "U_REG": ({0, 1, 2, 3, 4}, "20221231", "20271231")}
    g.frequencias = {
        "s1": [("S_REG", 10 * 3600, 11 * 3600, 600), ("S_REG", 11 * 3600, 12 * 3600, 1200), ("U_REG", 0, 86400, 60)]
    }
    return g


def test_intervalo_programado_pela_janela_e_pelo_dia_da_semana():
    g = gtfs_falso()
    # 10h30–11h30 de sábado: 3 viagens (a cada 10) + 1,5 (a cada 20) = 4,5 viagens em 60 min
    v = g.intervalo_programado("s1", INICIO + timedelta(minutes=30), INICIO + timedelta(minutes=90))
    assert round(v, 2) == round(60 / 4.5, 2)
    assert g.intervalo_programado("s1", INICIO + timedelta(hours=5), INICIO + timedelta(hours=6)) is None
    assert g.intervalo_programado("outro", INICIO, INICIO + timedelta(hours=1)) is None


def test_calendar_dates_tira_o_servico():
    g = gtfs_falso()
    g._excecoes = {"20261128": {"S_REG": 2}}
    assert g.intervalo_programado("s1", INICIO, INICIO + timedelta(hours=1)) is None


# ---------------------------------------------------------------------- Planejador de ponta a ponta


class Programado:
    def __init__(self, minutos: dict[str, float]) -> None:
        self.minutos = minutos

    def intervalo_programado(self, shape_id, inicio, fim):
        return self.minutos.get(shape_id)


def passagens(servico, shape, destino, a_cada_min, duracao_min, pontos=4, frota=6):
    saida = []
    for k in range(int(duracao_min // a_cada_min) + 1):
        t0 = INICIO + timedelta(minutes=k * a_cada_min)
        for seq in range(1, pontos + 1):
            t = t0 + timedelta(minutes=2 * seq)
            saida.append(
                Passagem(f"V{k % frota}", servico, shape, destino, seq, f"P{seq}", f"Ponto {seq}", t.astimezone(UTC), t)
            )
    return saida


def caso(id_, linha, sentido, tipo, minutos=30):
    t = INICIO + timedelta(minutes=minutos)
    return CasoDetalhe(
        id=id_,
        chave=f"{tipo.value}:{linha}:{sentido}:x",
        tipo=tipo,
        prioridade=Prioridade.media,
        status=StatusCaso.novo,
        linha=linha,
        sentido=sentido,
        titulo="t",
        detectado_em=t,
        atualizado_em=t,
        descricao="d",
        evidencia_regra="e",
        confianca_regra=0.8,
        detector="sentinela",
    )


def montar(casos, agora_min=200):
    return Planejador(
        programacao=Programado({"s100": 10.0, "s200": 10.0, "s300": 10.0}),
        casos=lambda: casos,
        agora=lambda: INICIO + timedelta(minutes=agora_min),
    )


def test_planejador_de_ponta_a_ponta():
    casos = [
        caso("AV-0001", "100", "Centro", TipoEvento.buraco, 40),
        caso("AV-0002", "100", "Centro", TipoEvento.buraco, 80),
        caso("AV-0003", "100", "Centro", TipoEvento.atraso, 90),
        *[caso(f"AV-01{i}", "200", "Barra", TipoEvento.comboio, 20 * i) for i in range(4)],
        caso("AV-0900", "100", "Centro", TipoEvento.buraco, -60 * 24),  # ontem: não conta
    ]
    p = montar(casos)
    p.alimentar(passagens("100", "s100", "Centro", 20, 180))  # real 20 × 10 programados, 2 buracos → reforço
    p.alimentar(passagens("200", "s200", "Barra", 10, 180))  # razão 1, 4 comboios → regulação
    p.alimentar(passagens("300", "s300", "Tijuca", 10, 30))  # 30 min só → dados insuficientes
    r = p.diagnostico()

    classes = [(d.linha, d.classe) for d in r.linhas]
    assert classes == [
        ("100", ClassePlanejamento.reforco),
        ("200", ClassePlanejamento.regulacao),
        ("300", ClassePlanejamento.dados_insuficientes),
    ]
    reforco = r.linhas[0]
    assert reforco.indicadores.intervalo_real_mediano_min == 20.0
    # médio: 186 min ÷ 10 passagens por ponto
    assert reforco.indicadores.intervalo_real_medio_min == 18.6
    assert reforco.indicadores.razao_intervalo == 1.86
    assert reforco.indicadores.casos_hoje == {"buraco": 2, "comboio": 0, "atraso": 1}
    assert reforco.sugestao == "Avaliar reforço de frota: intervalo real 18,6 min contra 10 programados, 2 buracos hoje"
    assert reforco.casos_exemplo[:2] == ["AV-0002", "AV-0001"]  # buracos primeiro, mais recente antes
    assert reforco.status.value == "pendente"
    assert reforco.base.minutos_observados == 186 and reforco.base.n_passagens == 40  # 10h02 a 13h08
    assert reforco.base.texto == "baseado em 3h06 de hoje, 40 passagens"
    assert r.linhas[2].sugestao is None
    assert "oferta" in r.aviso and "demanda" in r.aviso


def test_veiculos_ativos_pelas_passagens_dos_ultimos_15_min():
    p = montar([], agora_min=185)
    p.alimentar(passagens("100", "s100", "Centro", 5, 180, frota=12))
    d = p.diagnostico().linhas[0]
    # agora 13h05: desde 12h50 passaram as saídas 33 a 36 (V9, V10, V11 e V0); V8 passou por último às 12h48
    assert d.indicadores.veiculos_ativos == 4


def test_cache_e_novo_dia():
    p = montar([])
    p.alimentar(passagens("100", "s100", "Centro", 10, 120))
    primeiro = p.diagnostico()
    p.alimentar(passagens("200", "s200", "Barra", 10, 120))
    assert len(p.diagnostico().linhas) == len(primeiro.linhas)  # cache de 2 min
    assert len(p.diagnostico(forcar=True).linhas) == 2
    amanha = INICIO + timedelta(days=1)
    p.alimentar([Passagem("V1", "300", "s300", "Tijuca", 1, "P1", "P", amanha, amanha)])
    assert [d.linha for d in p.diagnostico(forcar=True).linhas] == ["300"]


def test_rota_desligada_por_padrao():
    from app.main import app

    with TestClient(app) as c:
        r = c.post("/auth/entrar", json={"usuario": "teste", "senha": "senha-de-teste"})
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        assert c.get("/planejamento").status_code == 401
        assert c.get("/planejamento", headers=h).status_code == 404


def test_mediana_curta_nao_engana_a_razao():
    # linha de 30 min com um buraco de 70 min: a mediana dos intervalos vistos cai, a contagem não
    p = Planejador(programacao=Programado({"s1": 30.0}), casos=lambda: [], agora=lambda: INICIO + timedelta(hours=5))
    saidas = [0, 15, 30, 100, 115, 130, 200, 215, 230, 300]  # 10 ônibus em 5h = 1 a cada 30 min
    lista = []
    for k, m in enumerate(saidas):
        for seq in range(1, 5):
            t = INICIO + timedelta(minutes=m + seq)
            lista.append(Passagem(f"V{k}", "798", "s1", "Deodoro", seq, f"P{seq}", "", t, t))
    p.alimentar(lista)
    ind = p.diagnostico().linhas[0].indicadores
    assert ind.intervalo_real_mediano_min == 15.0
    assert ind.intervalo_real_medio_min == 30.3 and ind.razao_intervalo == 1.01  # 303 min (10h01–15h04) ÷ 10


# ---------------------------------------------------------------------- aprovação humana


def planejador_com_reforco():
    casos = [
        caso("AV-0001", "100", "Centro", TipoEvento.buraco, 40),
        caso("AV-0002", "100", "Centro", TipoEvento.buraco, 80),
    ]
    p = montar(casos)
    p.alimentar(passagens("100", "s100", "Centro", 20, 180))
    p.alimentar(passagens("300", "s300", "Tijuca", 10, 30))  # dados insuficientes
    return p


def test_decisao_aceitar_registra_nome_horario_e_sugestao():
    p = planejador_com_reforco()
    agora = INICIO + timedelta(hours=4)
    d = p.registrar_decisao("100", "Centro", "aceitar", "Daniel", agora)
    assert d.status.value == "aceita"
    assert (d.decisao.operador, d.decisao.decidido_em, d.decisao.motivo) == ("Daniel", agora, None)
    assert d.decisao.classe == ClassePlanejamento.reforco and d.decisao.sugestao == d.sugestao
    assert p.diagnostico().linhas[0].status.value == "aceita"  # vale também no GET (inclusive com cache)


def test_decisao_descartar_com_motivo_e_erros():
    import pytest

    from app.agentes.planejador import DecisaoPlanejamentoInvalida, DiagnosticoNaoEncontrado

    p = planejador_com_reforco()
    d = p.registrar_decisao("100", "Centro", "descartar", "Daniel", INICIO, motivo="  frota em manutenção ")
    assert d.status.value == "descartada" and d.decisao.motivo == "frota em manutenção"
    with pytest.raises(DecisaoPlanejamentoInvalida):
        p.registrar_decisao("100", "Centro", "aceitar", "Daniel", INICIO)  # já decidida
    with pytest.raises(DecisaoPlanejamentoInvalida):
        p.registrar_decisao("300", "Tijuca", "aceitar", "Daniel", INICIO)  # sem sugestão
    with pytest.raises(DiagnosticoNaoEncontrado):
        p.registrar_decisao("999", "Centro", "aceitar", "Daniel", INICIO)


def test_decisao_so_vale_para_a_classe_decidida():
    p = planejador_com_reforco()
    p.registrar_decisao("100", "Centro", "aceitar", "Daniel", INICIO)
    p.casos = lambda: []  # os buracos somem: a linha deixa de ser reforço
    d = p.diagnostico(forcar=True).linhas
    linha100 = next(x for x in d if x.linha == "100")
    assert linha100.classe != ClassePlanejamento.reforco and linha100.status.value == "pendente"
    assert p.decisoes[("100", "Centro")].classe == ClassePlanejamento.reforco  # o registro continua


def test_rota_de_decisao_com_planejador_ligado():
    from app.api import estado
    from app.config import config
    from app.main import app

    antes = (config.planejador_ativo, estado.planejador)
    object.__setattr__(config, "planejador_ativo", True)
    estado.planejador = planejador_com_reforco()
    try:
        with TestClient(app) as c:
            r = c.post("/auth/entrar", json={"usuario": "teste", "senha": "senha-de-teste"})
            h = {"Authorization": f"Bearer {r.json()['token']}"}
            lista = c.get("/planejamento", headers=h).json()
            assert lista["linhas"][0]["classe"] == "reforco" and lista["linhas"][0]["status"] == "pendente"
            url = "/planejamento/100/Centro/decisao"
            assert c.post(url, json={"decisao": "aceitar"}).status_code == 401
            assert c.post(url, json={"decisao": "talvez"}, headers=h).status_code == 422
            r = c.post(url, json={"decisao": "aceitar", "motivo": "ok"}, headers=h)
            assert r.status_code == 200 and r.json()["status"] == "aceita"
            assert r.json()["decisao"]["operador"]  # nome do operador logado
            assert c.post(url, json={"decisao": "descartar"}, headers=h).status_code == 409
            assert c.post("/planejamento/300/Tijuca/decisao", json={"decisao": "aceitar"}, headers=h).status_code == 409
            assert c.post("/planejamento/999/Centro/decisao", json={"decisao": "aceitar"}, headers=h).status_code == 404
            assert c.get("/planejamento", headers=h).json()["linhas"][0]["status"] == "aceita"
    finally:
        object.__setattr__(config, "planejador_ativo", antes[0])
        estado.planejador = antes[1]
