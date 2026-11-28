"""Orquestrador com agentes falsos (nenhuma chamada sai da máquina)."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from app.agentes import orquestrador as orq
from app.agentes.orquestrador import Orquestrador, montar
from app.agentes.passagens import FonteReplay
from app.agentes.sentinela import GerenciadorCasos
from app.dominio.modelos import (
    Decisao,
    DecisaoHumana,
    Dossie,
    NivelAviso,
    Parecer,
    PassoAgente,
    Prioridade,
    Prova,
    RegraManual,
    StatusCaso,
    Veredito,
)
from app.servicos.eventos import Canal
from app.servicos.repositorio import Repositorio
from tests.test_investigador import AGORA, cenario_buraco


class InvFalso:
    def __init__(self, nivel=NivelAviso.generico, provas_ok=True, quebra=False):
        self.chamadas, self.nivel, self.provas_ok, self.quebra = [], nivel, provas_ok, quebra

    async def investigar(self, caso, regras=None, contestacao=None):
        if self.quebra:
            raise RuntimeError("modelo fora do ar")
        self.chamadas.append(contestacao)
        caso.dossie = Dossie(
            hipotese="buraco real",
            provas=[Prova(descricao="x", ref="R1", verificada=self.provas_ok)],
            alternativas=[],
            pontos_afetados=3,
            texto_sugerido="Linha 371 com intervalo acima do normal.",
            nivel_sugerido=self.nivel,
            modelo="anthropic/falso",
        )
        caso.passos.append(PassoAgente(em=AGORA, agente="investigador", acao="resposta", resumo="ok"))
        caso.status = StatusCaso.em_revisao if self.provas_ok else StatusCaso.nao_verificado
        return SimpleNamespace(custo_usd=0.002)


class CritFalso:
    def __init__(self, vereditos):
        self.vereditos, self.regras_vistas = list(vereditos), []

    async def revisar(self, caso, regras=None):
        self.regras_vistas.append(regras)
        v, c = self.vereditos.pop(0)
        caso.parecer = Parecer(veredito=v, confianca=c, motivos="m", furo_encontrado="falta X", modelo="openai/falso")
        return SimpleNamespace(custo_usd=0.001)


class AprFalso:
    def __init__(self):
        self.chamadas = 0

    async def aprender(self, casos, regras):
        self.chamadas += 1
        return [
            RegraManual(id="MAN-001", regra="regra nova", origem_decisoes=[casos[0].id], ativa=True, criada_em=AGORA)
        ]


def montar_orq(inv, crit, apr=None, agora=AGORA, **extras):
    s, normal, _ = cenario_buraco()  # Sentinela já alimentada com um buraco na 371
    repo, canal = Repositorio(), Canal()
    o = Orquestrador(
        **extras,
        fonte=FonteReplay([]),
        sentinela=s,
        gerente=GerenciadorCasos(),
        investigador=inv,
        critico=crit,
        aprendiz=apr,
        repositorio=repo,
        eventos=canal,
        agora=lambda: agora,
    )
    o._primeira_passagem = agora  # a Sentinela já veio alimentada; a fonte do teste é vazia
    return o, repo


def test_ciclo_grava_na_hora_e_seleciona_alta_e_media():
    o, repo = montar_orq(InvFalso(), CritFalso([]))
    escolhidos = o.ciclo()
    assert repo.todos_os_casos(), "o caso aparece na fila antes dos agentes"
    assert escolhidos and all(c.prioridade in (Prioridade.alta, Prioridade.media) for c in escolhidos)
    assert len(escolhidos) <= orq.MAX_POR_CICLO
    assert all(c.status is StatusCaso.novo for c in escolhidos)


def test_fluxo_confirma_vai_ao_operador_com_motivo():
    o, repo = montar_orq(InvFalso(), CritFalso([(Veredito.confirma, 0.7)]))
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert caso.status is StatusCaso.aguardando_operador  # confiança 0,70 < 0,85
    assert caso.motivo_humano and "85%" in caso.motivo_humano
    assert caso.passos[-1].agente == "politica"
    assert o.stats.para_operador == 1 and o.stats.custo_usd > 0


def test_baixo_risco_publica_aviso_sozinho():
    o, repo = montar_orq(InvFalso(), CritFalso([(Veredito.confirma, 0.9)]))
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert caso.status is StatusCaso.publicado
    avisos = repo.avisos_ativos(linha="371")
    assert len(avisos) == 1 and avisos[0].aprovado_por.startswith("publicação automática")


def test_pede_mais_prova_faz_uma_volta_so():
    inv = InvFalso()
    crit = CritFalso([(Veredito.pede_mais_prova, 0.5), (Veredito.pede_mais_prova, 0.5)])
    o, _ = montar_orq(inv, crit)
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert inv.chamadas == [None, "falta X"]  # 2ª investigação recebe o furo do Crítico
    assert caso.status is StatusCaso.contestado
    assert o.stats.contestacoes == 1


def test_investigacao_nao_verificada_pula_o_critico():
    crit = CritFalso([])
    o, _ = montar_orq(InvFalso(provas_ok=False), crit)
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert crit.regras_vistas == []
    assert caso.status is StatusCaso.nao_verificado and caso.motivo_humano


def test_excecao_vira_nao_verificado_sem_derrubar():
    o, _ = montar_orq(InvFalso(quebra=True), CritFalso([]))
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert caso.status is StatusCaso.nao_verificado
    assert caso.passos[-1].acao == "erro" and "modelo fora do ar" in caso.passos[-1].resumo
    assert o.stats.erros == 1


def test_caso_tratado_so_volta_se_a_prioridade_subir():
    o, _ = montar_orq(InvFalso(), CritFalso([(Veredito.confirma, 0.7)]))
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert o.selecionar([caso]) == []  # mesma prioridade: não reinvestiga
    if caso.prioridade is not Prioridade.alta:
        caso.prioridade = Prioridade.alta
        assert o.selecionar([caso]) == [caso]


def test_manual_vai_para_o_critico_e_o_aprendiz_roda_com_3_decisoes():
    apr = AprFalso()
    crit = CritFalso([(Veredito.confirma, 0.7)])
    o, repo = montar_orq(InvFalso(), crit, apr)
    repo.salvar_regra(RegraManual(id="MAN-000", regra="regra antiga", origem_decisoes=[], ativa=True, criada_em=AGORA))
    caso = o.ciclo()[0]
    asyncio.run(o.tratar(caso))
    assert crit.regras_vistas == [["regra antiga"]]

    assert asyncio.run(o.aprender_se_preciso()) == 0  # nenhuma decisão ainda
    for i in range(3):
        c = caso.model_copy(deep=True)
        c.id = f"SN-9{i}"
        c.decisao = Decisao(decisao=DecisaoHumana.aceitou, operador="op", decidido_em=AGORA + timedelta(minutes=i))
        repo.salvar_caso(c)
    assert asyncio.run(o.aprender_se_preciso()) == 1
    assert [r.id for r in repo.manual()] == ["MAN-000", "MAN-001"]
    assert asyncio.run(o.aprender_se_preciso()) == 0  # as mesmas decisões não contam de novo
    assert apr.chamadas == 1


def test_montar_le_os_dados_do_replay_e_usa_relogio_proprio_no_modo_ao_vivo():
    estado = SimpleNamespace(relogio=None, repositorio=Repositorio(), eventos=Canal())
    cfg = SimpleNamespace(
        modo="replay",
        replay_inicio=AGORA.replace(day=28),  # dia sem gravação: cai no relógio de replay próprio
        investigador_model="openrouter:anthropic/falso",
        critico_model="openrouter:openai/falso",
        critico_fallback="openrouter:google/falso",
        aprendiz_model="openrouter:anthropic/falso",
    )
    o = montar(estado, cfg)
    assert o is not None and o.relogio_replay is not None
    assert o.agora().strftime("%Y-%m-%d") == "2026-11-21"


def test_montar_sem_dados_devolve_none(tmp_path):
    estado = SimpleNamespace(relogio=None, repositorio=Repositorio(), eventos=Canal())
    cfg = SimpleNamespace(modo="ao_vivo", replay_inicio=None)
    assert montar(estado, cfg, pasta=tmp_path) is None


class FonteUmaVez:
    """Uma passagem no primeiro ciclo, depois nada (só para ligar o relógio do aquecimento)."""

    def __init__(self, passagem):
        self.lista = [passagem]

    def novas_ate(self, agora):
        lista, self.lista = self.lista, []
        return lista


def test_aquecimento_da_fonte_ao_vivo_segura_a_deteccao():
    s, _, _ = cenario_buraco()
    agora = [AGORA]
    o, repo = montar_orq(InvFalso(), CritFalso([]), agora=None, aquecimento_min=1)
    o.agora = lambda: agora[0]
    o.fonte = FonteUmaVez(s.ultimas_do_veiculo("V0")[-1])
    assert o.ciclo() == [] and repo.todos_os_casos() == []
    assert "aquecendo" in o.fonte_estado.detalhe
    agora[0] = AGORA + timedelta(minutes=1.5)
    o.ciclo()
    assert repo.todos_os_casos(), "depois do aquecimento a Sentinela avalia"
    assert o.fonte_estado.detalhe.startswith("ativa")


def test_sem_chave_alta_vai_ao_operador_sem_ia():
    inv = InvFalso()
    o, repo = montar_orq(inv, CritFalso([]), ia_ligada=False)
    assert o.ciclo() == []
    assert inv.chamadas == []
    altas = [c for c in repo.todos_os_casos() if c.prioridade is Prioridade.alta]
    assert all(c.status is StatusCaso.aguardando_operador and c.motivo_humano == orq.MOTIVO_SEM_IA for c in altas)


def test_montar_ao_vivo_usa_relogio_real_e_ids_av(monkeypatch):
    monkeypatch.setenv("SENTINELA_FONTE", "ao_vivo")
    estado = SimpleNamespace(relogio=None, repositorio=Repositorio(), eventos=Canal())
    cfg = SimpleNamespace(
        fontes_ao_vivo=True,
        investigador_model="openrouter:anthropic/falso",
        critico_model="openrouter:openai/falso",
        critico_fallback="openrouter:google/falso",
        aprendiz_model="openrouter:anthropic/falso",
    )
    o = montar(estado, cfg)
    assert o is not None and o.relogio_replay is None and o.aquecimento_min == orq.AQUECIMENTO_MIN
    assert o.gerente.prefixo_id == "AV" and type(o.fonte).__name__ == "FonteAoVivo"
    assert o.ferramentas is not None


def test_replay_com_a_central_ao_vivo_nao_liga(monkeypatch):
    """Casos de 21/11 nunca aparecem com o selo AO VIVO (regulamento: gravado como se fosse agora desclassifica)."""
    monkeypatch.setenv("SENTINELA_FONTE", "replay")
    estado = SimpleNamespace(relogio=None, repositorio=Repositorio(), eventos=Canal())
    cfg = SimpleNamespace(
        modo="ao_vivo",
        replay_inicio=AGORA,
        investigador_model="openrouter:anthropic/falso",
        critico_model="openrouter:openai/falso",
        critico_fallback="openrouter:google/falso",
        aprendiz_model="openrouter:anthropic/falso",
    )
    assert montar(estado, cfg) is None
