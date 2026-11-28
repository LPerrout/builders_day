from datetime import UTC, datetime, timedelta

from app.agentes.normal import NormalHistorico
from app.agentes.passagens import FonteReplay, Passagem
from app.agentes.sentinela import CICLOS_PARA_ENCERRAR, REABRIR_APOS_MIN, Candidato, GerenciadorCasos, Sentinela
from app.dominio.modelos import Prioridade, StatusCaso, TipoEvento

T0 = datetime(2026, 11, 21, 13, 0, tzinfo=UTC)
ONTEM = T0 - timedelta(days=7)


def p(veiculo: str, seq: int, t: datetime, servico: str = "371", shape: str = "s1") -> Passagem:
    return Passagem(
        id_veiculo=veiculo,
        servico=servico,
        shape_id=shape,
        destino="Praça Seca",
        stop_sequence=seq,
        stop_id=f"P{seq:02d}",
        stop_name=f"Ponto {seq}",
        instante=t,
        conhecida_em=t + timedelta(seconds=150),
    )


def historico(intervalo_min: float, trecho_min: float = 2.0, veiculos: int = 10, pontos: int = 15) -> list[Passagem]:
    """Dia anterior regular: um ônibus a cada `intervalo_min`, `trecho_min` entre pontos."""
    return [
        p(f"H{v}", s, ONTEM + timedelta(minutes=v * intervalo_min + (s - 1) * trecho_min))
        for v in range(veiculos)
        for s in range(1, pontos + 1)
    ]


def sentinela(intervalo_min: float = 8.0) -> Sentinela:
    return Sentinela(NormalHistorico.aprender([historico(intervalo_min)]))


def test_buraco_em_pontos_seguidos():
    s = sentinela(8)
    hoje = [p(f"V{v}", seq, T0 + timedelta(minutes=v * 8 + seq)) for v in range(2) for seq in range(1, 6)]
    hoje.append(p("V9", 10, T0 + timedelta(minutes=40)))  # a linha segue ativa em outro ponto
    s.alimentar(hoje)
    agora = T0 + timedelta(minutes=45)
    buracos = [c for c in s.avaliar(agora) if c.tipo is TipoEvento.buraco]
    assert len(buracos) == 1
    b = buracos[0]
    assert b.chave == "buraco:371:Praça Seca:s1"
    assert b.pontos_afetados >= 3
    assert b.observado_min and b.observado_min > 2.5 * (b.normal_min or 0)
    assert "V1" in b.evidencia


def test_sem_buraco_quando_intervalo_normal():
    s = sentinela(8)
    hoje = [p(f"V{v}", seq, T0 + timedelta(minutes=v * 8 + seq)) for v in range(6) for seq in range(1, 6)]
    s.alimentar(hoje)
    assert not [c for c in s.avaliar(T0 + timedelta(minutes=50)) if c.tipo is TipoEvento.buraco]


def test_comboio_em_linha_de_intervalo_longo():
    s = sentinela(10)
    hoje = [
        p(v, seq, T0 + timedelta(minutes=seq * 2, seconds=dif))
        for v, dif in (("A", 0), ("B", 20))
        for seq in range(4, 11)
    ]
    s.alimentar(hoje)
    comboios = [c for c in s.avaliar(T0 + timedelta(minutes=22)) if c.tipo is TipoEvento.comboio]
    assert len(comboios) == 1
    assert comboios[0].chave == "comboio:371:Praça Seca:A+B"


def test_sem_comboio_em_linha_frequente():
    s = sentinela(4)
    hoje = [
        p(v, seq, T0 + timedelta(minutes=seq * 2, seconds=dif))
        for v, dif in (("A", 0), ("B", 20))
        for seq in range(4, 11)
    ]
    s.alimentar(hoje)
    assert not [c for c in s.avaliar(T0 + timedelta(minutes=22)) if c.tipo is TipoEvento.comboio]


def test_par_colado_vira_duplicata_e_nao_comboio():
    s = sentinela(10)
    hoje = [
        p(v, seq, T0 + timedelta(minutes=seq * 2, seconds=dif + (seq % 3 - 1)))
        for v, dif in (("A", 0), ("B", 4))
        for seq in range(4, 13)
    ]
    s.alimentar(hoje)
    agora = T0 + timedelta(minutes=23)
    assert not [c for c in s.avaliar(agora) if c.tipo is TipoEvento.comboio]
    d = s.duplicatas_suspeitas[("A", "B")]
    assert d["servico"] == "371" and d["pontos"] == 9 and d["visto_em"] == agora
    assert d["dif_media_s"] <= 8 and d["desvio_s"] <= 6


def test_par_a_30_50_s_segue_comboio():
    s = sentinela(10)
    hoje = [
        p(v, seq, T0 + timedelta(minutes=seq * 2, seconds=dif + (seq % 3) * 10))
        for v, dif in (("A", 0), ("B", 30))
        for seq in range(4, 10)
    ]
    s.alimentar(hoje)
    comboios = [c for c in s.avaliar(T0 + timedelta(minutes=22)) if c.tipo is TipoEvento.comboio]
    assert [c.chave for c in comboios] == ["comboio:371:Praça Seca:A+B"]
    assert not s.duplicatas_suspeitas


def test_atraso_por_trechos_lentos():
    s = sentinela(8)  # trecho normal: 2 min
    hoje = [p("L", seq, T0 + timedelta(minutes=(seq - 4) * 4)) for seq in range(4, 12)]  # 4 min por trecho
    s.alimentar(hoje)
    atrasos = [c for c in s.avaliar(T0 + timedelta(minutes=29)) if c.tipo is TipoEvento.atraso]
    assert len(atrasos) == 1
    assert atrasos[0].id_veiculo == "L"


def test_replay_nao_entrega_passagem_ainda_desconhecida():
    passagem = p("V", 1, T0)
    fonte = FonteReplay([passagem])
    assert fonte.novas_ate(T0 + timedelta(seconds=149)) == []
    assert fonte.novas_ate(T0 + timedelta(seconds=150)) == [passagem]


def test_caso_abre_atualiza_e_encerra():
    s = sentinela(8)
    hoje = [p(f"V{v}", seq, T0 + timedelta(minutes=v * 8 + seq)) for v in range(2) for seq in range(1, 6)]
    hoje.append(p("V9", 10, T0 + timedelta(minutes=40)))
    s.alimentar(hoje)
    g = GerenciadorCasos()

    m1 = g.aplicar(s.avaliar(T0 + timedelta(minutes=45)), T0 + timedelta(minutes=45))
    assert [m.acao for m in m1 if m.caso.tipo is TipoEvento.buraco] == ["aberto"]
    caso = next(m.caso for m in m1 if m.caso.tipo is TipoEvento.buraco)
    assert caso.status is StatusCaso.novo and caso.detector == "sentinela-regras-v1"

    m2 = g.aplicar(s.avaliar(T0 + timedelta(minutes=50)), T0 + timedelta(minutes=50))
    assert [m.acao for m in m2 if m.caso is caso] == ["atualizado"]

    # o buraco fecha: passa um ônibus em todos os pontos
    s.alimentar(p("V5", seq, T0 + timedelta(minutes=50, seconds=seq)) for seq in range(1, 11))
    for minuto in (52, 53):
        mudancas = g.aplicar(s.avaliar(T0 + timedelta(minutes=minuto)), T0 + timedelta(minutes=minuto))
    assert [m.acao for m in mudancas if m.caso is caso] == ["encerrado"]
    assert caso.status is StatusCaso.arquivado
    assert caso.passos[-1].acao == "encerrado"


def _candidato(observado: float = 20.0) -> Candidato:
    return Candidato(
        chave="buraco:371:p1",
        tipo=TipoEvento.buraco,
        servico="371",
        shape_id="s1",
        destino="Centro",
        stop_id="p1",
        stop_name="Ponto 1",
        id_veiculo=None,
        titulo="Buraco",
        descricao="d",
        evidencia="e",
        confianca=0.8,
        prioridade=Prioridade.media,
        observado_min=observado,
        normal_min=8.0,
    )


def _ciclos_ate_encerrar(g: GerenciadorCasos, t0: datetime) -> datetime:
    """Abre o caso em t0 e o encerra com CICLOS_PARA_ENCERRAR ausências; devolve o instante do encerramento."""
    g.aplicar([_candidato()], t0)
    t = t0
    for _ in range(CICLOS_PARA_ENCERRAR):
        t += timedelta(seconds=30)
        mudancas = g.aplicar([], t)
    assert [m.acao for m in mudancas] == ["encerrado"]
    return t


def test_condicao_que_oscila_reabre_o_mesmo_caso():
    g = GerenciadorCasos()
    caso = g.aplicar([_candidato()], T0)[0].caso
    t = T0
    for _ in range(CICLOS_PARA_ENCERRAR):
        t += timedelta(seconds=30)
        g.aplicar([], t)
    assert caso.status is StatusCaso.arquivado and g.abertos() == []

    m = g.aplicar([_candidato()], t + timedelta(minutes=3))
    assert [x.acao for x in m] == ["reaberto"]
    assert m[0].caso is caso and m[0].caso.id == caso.id and m[0].candidato is not None
    assert caso.status is StatusCaso.novo
    assert caso.passos[-1].acao == "reaberto" and caso.passos[-1].agente == "sentinela"
    assert g.abertos() == [caso]


def test_volta_depois_do_prazo_abre_caso_novo():
    g = GerenciadorCasos()
    t_enc = _ciclos_ate_encerrar(g, T0)
    caso_velho = next(iter(g._encerrados.values()))[0]
    m = g.aplicar([_candidato()], t_enc + timedelta(minutes=REABRIR_APOS_MIN + 1))
    assert [x.acao for x in m] == ["aberto"]
    assert m[0].caso.id != caso_velho.id
    assert caso_velho.status is StatusCaso.arquivado


def test_entradas_velhas_de_encerrados_sao_limpas():
    g = GerenciadorCasos()
    t_enc = _ciclos_ate_encerrar(g, T0)
    assert len(g._encerrados) == 1
    g.aplicar([], t_enc + timedelta(minutes=REABRIR_APOS_MIN + 1))
    assert g._encerrados == {}


def test_reabrir_caso_com_operador_mantem_status():
    g = GerenciadorCasos()
    caso = g.aplicar([_candidato()], T0)[0].caso
    caso.status = StatusCaso.aguardando_operador
    t = T0
    for _ in range(CICLOS_PARA_ENCERRAR):
        t += timedelta(seconds=30)
        g.aplicar([], t)
    assert caso.status is StatusCaso.aguardando_operador
    m = g.aplicar([_candidato()], t + timedelta(minutes=2))
    assert [x.acao for x in m] == ["reaberto"] and m[0].caso is caso
    assert caso.status is StatusCaso.aguardando_operador
    assert g.abertos() == [caso]
