"""Planejador: diagnóstico do dia por linha e sentido, com sugestão de OFERTA para a SMTR.

É código, não IA: todo número sai das passagens de hoje, dos casos de hoje e do GTFS planejado.
Não temos dado de passageiros (bilhetagem), então o Planejador nunca fala de demanda ou lotação;
fala de intervalo real × programado, comboios, buracos e veículos ativos.

Indicadores por linha + sentido (sentido = destino do traçado, como nos casos):
- casos_hoje por tipo (buraco, comboio, atraso), do repositório, só os detectados hoje.
- intervalo real mediano: mediana dos intervalos entre passagens de ônibus diferentes em cada ponto
  (a mesma conta de `intervalos_no_ponto`), juntando todos os pontos do sentido. Mostra a regularidade.
- intervalo real médio: minutos observados ÷ passagens por ponto. É o que entra na razão. No replay de
  21/11 (1h30 de dados), a mediana saía com a metade do real em linhas de 30 min: só os intervalos
  curtos cabem na janela (798: mediana 16 min, médio 36 min, programado 30).
- intervalo programado: GTFS `frequencies.txt` na janela observada (minutos ÷ viagens programadas),
  ponderado pelas passagens de cada traçado.
- razão = real médio ÷ programado; também na última hora, para ver se é sustentado.
- veículos ativos: veículos distintos com posição nos últimos 15 min.
- base: minutos observados e passagens usadas. Abaixo de 60 min, 30 intervalos ou 4 intervalos
  programados de janela: dados insuficientes.

Classes (nesta ordem): reforco, regulacao, excesso_oferta, ok; ou dados_insuficientes.
O insight principal: comboio + buraco com intervalo médio normal não pede mais ônibus, pede regulação.

O cálculo é sob demanda, com cache de 2 min (não roda a cada ciclo do orquestrador).
"""

from __future__ import annotations

import bisect
import logging
import statistics
import threading
import time
from array import array
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

from ..dominio.modelos import CasoDetalhe, TipoEvento
from ..dominio.planejamento import (
    BaseDados,
    ClassePlanejamento,
    DecisaoPlanejamento,
    DiagnosticoLinha,
    IndicadoresLinha,
    Planejamento,
    StatusSugestao,
)
from .passagens import Passagem

log = logging.getLogger(__name__)

RIO = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019

# mínimo de dados por linha/sentido
MIN_MINUTOS = 60
MIN_INTERVALOS = 30
# a janela precisa cobrir alguns intervalos programados: em linha de 30 min, 1h30 dá só 3 ônibus por ponto
MIN_INTERVALOS_PROGRAMADOS = 4
# classes (ajustar com os dados reais do dia)
RAZAO_REFORCO = 1.5
MIN_BURACOS_REFORCO = 2
MIN_COMBOIOS_REGULACAO = 3
RAZAO_REGULACAO = (0.8, 1.3)
RAZAO_EXCESSO = 0.6
MAX_CASOS_EXCESSO = 1  # "poucos casos": no máximo 1 caso (de qualquer tipo) hoje
# "sustentado" no excesso de oferta: a última hora também abaixo do limite, se houver dado
JANELA_SUSTENTADO_MIN = 60
MIN_PASSAGENS_HORA = 10

JANELA_ATIVOS_MIN = 15
CACHE_S = 120.0
TIPOS = (TipoEvento.buraco.value, TipoEvento.comboio.value, TipoEvento.atraso.value)
ORDEM_CLASSE = {
    ClassePlanejamento.reforco: 0,
    ClassePlanejamento.regulacao: 1,
    ClassePlanejamento.excesso_oferta: 2,
    ClassePlanejamento.ok: 3,
    ClassePlanejamento.dados_insuficientes: 4,
}
# tipo de caso que melhor sustenta cada classe (vai primeiro nos exemplos)
TIPO_DA_CLASSE = {
    ClassePlanejamento.reforco: TipoEvento.buraco.value,
    ClassePlanejamento.regulacao: TipoEvento.comboio.value,
}

AVISO = "sugestões sobre oferta (sem dados de demanda)"
RESSALVA_SEM_TRACADO = (
    "Ônibus sem traçado no GPS não geram passagens: o intervalo real pode sair um pouco maior que o verdadeiro."
)


class DiagnosticoNaoEncontrado(LookupError):
    pass


class DecisaoPlanejamentoInvalida(ValueError):
    pass


class Programacao(Protocol):
    def intervalo_programado(self, shape_id: str, inicio: datetime, fim: datetime) -> float | None: ...


# ---------------------------------------------------------------------- formatação


def num(x: float) -> str:
    """1 casa decimal com vírgula, sem ",0" (18,5 · 10)."""
    texto = f"{x:.1f}".replace(".", ",")
    return texto[:-2] if texto.endswith(",0") else texto


def milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def duracao(minutos: float) -> str:
    m = int(minutos)
    return f"{m} min" if m < 60 else f"{m // 60}h{m % 60:02d}"


def texto_base(minutos: float, n_passagens: int) -> str:
    return f"baseado em {duracao(minutos)} de hoje, {milhar(n_passagens)} passagens"


# ---------------------------------------------------------------------- classificação


@dataclass(frozen=True)
class Classificacao:
    classe: ClassePlanejamento
    sugestao: str | None
    motivo_sem_sugestao: str | None = None
    encaminhar_para: str | None = None


def classificar(ind: IndicadoresLinha, base: BaseDados) -> Classificacao:
    """Regras em ordem. Só usa os números calculados; o texto cita esses mesmos números."""
    if base.minutos_observados < MIN_MINUTOS or base.n_intervalos < MIN_INTERVALOS:
        return Classificacao(
            ClassePlanejamento.dados_insuficientes,
            None,
            f"dados insuficientes: {duracao(base.minutos_observados)} e {base.n_intervalos} intervalos "
            f"(mínimo {MIN_MINUTOS} min e {MIN_INTERVALOS} intervalos)",
        )
    if ind.razao_intervalo is None or ind.intervalo_real_medio_min is None or ind.intervalo_programado_min is None:
        return Classificacao(
            ClassePlanejamento.dados_insuficientes,
            None,
            "dados insuficientes: sem intervalo programado no GTFS para esta janela",
        )
    if base.minutos_observados < MIN_INTERVALOS_PROGRAMADOS * ind.intervalo_programado_min:
        return Classificacao(
            ClassePlanejamento.dados_insuficientes,
            None,
            f"dados insuficientes: {duracao(base.minutos_observados)} cobrem menos de "
            f"{MIN_INTERVALOS_PROGRAMADOS} intervalos programados de {num(ind.intervalo_programado_min)} min",
        )
    razao = ind.razao_intervalo
    real, prog = ind.intervalo_real_medio_min, ind.intervalo_programado_min
    buracos = ind.casos_hoje.get(TipoEvento.buraco.value, 0)
    comboios = ind.casos_hoje.get(TipoEvento.comboio.value, 0)
    total = sum(ind.casos_hoje.get(t, 0) for t in TIPOS)

    if razao >= RAZAO_REFORCO and buracos >= MIN_BURACOS_REFORCO:
        return Classificacao(
            ClassePlanejamento.reforco,
            f"Avaliar reforço de frota: intervalo real {num(real)} min contra {num(prog)} programados, "
            f"{buracos} buracos hoje",
        )
    if comboios >= MIN_COMBOIOS_REGULACAO and RAZAO_REGULACAO[0] <= razao <= RAZAO_REGULACAO[1]:
        return Classificacao(
            ClassePlanejamento.regulacao,
            f"A quantidade de ônibus parece adequada; o problema é a regularidade: {comboios} comboios hoje. "
            "Reforçar a regulação nos terminais",
            encaminhar_para="estrategista",
        )
    sustentado = ind.razao_ultima_hora is None or ind.razao_ultima_hora <= RAZAO_EXCESSO
    if razao <= RAZAO_EXCESSO and sustentado and total <= MAX_CASOS_EXCESSO:
        return Classificacao(
            ClassePlanejamento.excesso_oferta,
            f"Mais ônibus que o programado: intervalo real {num(real)} min contra {num(prog)}. "
            "Avaliar redistribuição",
        )
    if RAZAO_EXCESSO < razao < RAZAO_REFORCO:
        return Classificacao(ClassePlanejamento.ok, "Dentro do programado")
    # fora da faixa, mas sem os casos que a regra pede: não dizer "dentro do programado"
    return Classificacao(
        ClassePlanejamento.ok,
        f"Sem sugestão: intervalo real {num(real)} min contra {num(prog)} programados, "
        f"{_plural(buracos, 'buraco')} e {_plural(comboios, 'comboio')} hoje. Acompanhar",
    )


# ---------------------------------------------------------------------- acumulador + cálculo


@dataclass
class _Ponto:
    t: array  # instantes (epoch s)
    v: array  # índice do veículo


class Planejador:
    def __init__(
        self,
        *,
        programacao: Programacao,
        casos: Callable[[], list[CasoDetalhe]],
        agora: Callable[[], datetime],
        contar_ativos: Callable[[datetime], dict[tuple[str, str], int]] | None = None,
        cache_s: float = CACHE_S,
    ) -> None:
        self.programacao, self.casos, self.agora = programacao, casos, agora
        self.contar_ativos = contar_ativos
        self.cache_s = cache_s
        self._lock = threading.Lock()
        self._dia: date | None = None
        self._pontos: dict[tuple[str, str, str, str], _Ponto] = {}  # (linha, sentido, shape, stop)
        self._ids: dict[str, int] = {}
        self._ultima: dict[tuple[str, str], dict[int, float]] = defaultdict(dict)  # (linha, sentido) -> veículo -> t
        self.decisoes: dict[tuple[str, str], DecisaoPlanejamento] = {}
        self._cache: tuple[float, Planejamento] | None = None

    # ------------------------------------------------------------------ entrada

    def _novo_dia(self, dia: date) -> None:
        self._dia = dia
        self._pontos.clear()
        self._ids.clear()
        self._ultima.clear()
        self.decisoes.clear()
        self._cache = None

    def alimentar(self, passagens: Iterable[Passagem]) -> int:
        n = 0
        with self._lock:
            for p in passagens:
                dia = p.instante.astimezone(RIO).date()
                if self._dia is None or dia > self._dia:
                    self._novo_dia(dia)
                elif dia < self._dia:
                    continue
                sentido = p.destino or ""
                chave = (p.servico, sentido, p.shape_id, p.stop_id)
                ponto = self._pontos.get(chave)
                if ponto is None:
                    ponto = self._pontos[chave] = _Ponto(array("d"), array("I"))
                vid = self._ids.setdefault(p.id_veiculo, len(self._ids))
                t = p.instante.timestamp()
                ponto.t.append(t)
                ponto.v.append(vid)
                ultima = self._ultima[(p.servico, sentido)]
                if t > ultima.get(vid, 0.0):
                    ultima[vid] = t
                n += 1
        return n

    # ------------------------------------------------------------------ saída

    def diagnostico(self, forcar: bool = False) -> Planejamento:
        agora_m = time.monotonic()
        if not forcar and self._cache and agora_m - self._cache[0] < self.cache_s:
            return self._aplicar_decisoes(self._cache[1])
        resultado = self._calcular()
        self._cache = (agora_m, resultado)
        return self._aplicar_decisoes(resultado)

    def _aplicar_decisoes(self, p: Planejamento) -> Planejamento:
        """A decisão vale para a classe decidida. Se a linha mudou de classe depois, a nova sugestão volta a
        `pendente` (a decisão antiga continua em `decisoes`, no registro)."""
        linhas = []
        for d in p.linhas:
            dec = self.decisoes.get((d.linha, d.sentido))
            if dec and dec.classe == d.classe:
                d = d.model_copy(update={"status": dec.decisao, "decisao": dec})
            linhas.append(d)
        return p.model_copy(update={"linhas": linhas})

    def registrar_decisao(
        self, linha: str, sentido: str, decisao: str, operador: str, agora: datetime, motivo: str | None = None
    ) -> DiagnosticoLinha:
        """Aceitar ou descartar a sugestão atual da linha/sentido, com nome e horário (como as decisões de caso)."""
        atual = next((d for d in self.diagnostico().linhas if (d.linha, d.sentido) == (linha, sentido)), None)
        if atual is None:
            raise DiagnosticoNaoEncontrado(f"Sem diagnóstico hoje para a linha {linha} ({sentido or 'sem sentido'}).")
        if atual.sugestao is None:
            raise DecisaoPlanejamentoInvalida("Dados insuficientes: não há sugestão para decidir.")
        if atual.status != StatusSugestao.pendente:
            raise DecisaoPlanejamentoInvalida(f"Sugestão já decidida: {atual.status.value}.")
        status = {"aceitar": StatusSugestao.aceita, "descartar": StatusSugestao.descartada}.get(decisao)
        if status is None:
            raise DecisaoPlanejamentoInvalida("Decisão deve ser 'aceitar' ou 'descartar'.")
        dec = DecisaoPlanejamento(
            decisao=status,
            operador=operador,
            decidido_em=agora,
            motivo=(motivo or "").strip() or None,
            classe=atual.classe,
            sugestao=atual.sugestao,
        )
        self.decisoes[(linha, sentido)] = dec
        log.info("planejador: %s %s (%s) %s por %s", status.value, linha, sentido, atual.classe.value, operador)
        return atual.model_copy(update={"status": status, "decisao": dec})

    def _calcular(self) -> Planejamento:
        agora = self.agora()
        with self._lock:  # só copia: a conta roda fora do lock para não segurar o ciclo do orquestrador
            dia = self._dia or agora.astimezone(RIO).date()
            pontos = {k: (array("d", p.t), array("I", p.v)) for k, p in self._pontos.items()}
            ultima = {k: dict(v) for k, v in self._ultima.items()}

        # por (linha, sentido) -> shape: instantes de cada ponto e intervalos [(t_fim, minutos)]
        tracados: dict[tuple[str, str], dict[str, _Tracado]] = defaultdict(dict)
        passagens: Counter[tuple[str, str]] = Counter()
        janela: dict[tuple[str, str], list[float]] = {}
        for (linha, sentido, shape, _stop), (ts, vs) in pontos.items():
            g = (linha, sentido)
            passagens[g] += len(ts)
            ordem = sorted(range(len(ts)), key=ts.__getitem__)
            j = janela.setdefault(g, [ts[ordem[0]], ts[ordem[0]]])
            j[0], j[1] = min(j[0], ts[ordem[0]]), max(j[1], ts[ordem[-1]])
            tr = tracados[g].setdefault(shape, _Tracado([], []))
            tr.pontos.append([ts[i] for i in ordem])
            for a, b in zip(ordem, ordem[1:], strict=False):
                if vs[a] != vs[b]:
                    tr.intervalos.append((ts[b], (ts[b] - ts[a]) / 60))

        casos_g: dict[tuple[str, str], list[CasoDetalhe]] = defaultdict(list)
        for c in self.casos():
            if c.detectado_em.astimezone(RIO).date() == dia:
                casos_g[(c.linha, c.sentido or "")].append(c)

        ativos_ext = None
        if self.contar_ativos is not None:
            try:
                ativos_ext = self.contar_ativos(agora)
            except Exception:  # noqa: BLE001 - sem frota, conta pelas passagens
                log.exception("planejador: falha ao contar veículos ativos na frota")
        limite_ativos = (agora - timedelta(minutes=JANELA_ATIVOS_MIN)).timestamp()

        linhas: list[DiagnosticoLinha] = []
        for g in sorted(set(passagens) | set(casos_g)):
            linha, sentido = g
            casos = casos_g.get(g, [])
            por_tipo = Counter(c.tipo.value for c in casos)
            casos_hoje = {t: por_tipo.get(t, 0) for t in TIPOS}
            if ativos_ext is not None:
                ativos = int(ativos_ext.get(g, 0))
            else:
                ativos = sum(1 for t in ultima.get(g, {}).values() if t >= limite_ativos)
            por_shape = tracados.get(g, {})
            n_int = sum(len(v.intervalos) for v in por_shape.values())
            ini, fim = janela.get(g, (0.0, 0.0))
            minutos = (fim - ini) / 60
            m = self._medir(por_shape, ini, fim)
            h = self._medir(por_shape, max(ini, fim - JANELA_SUSTENTADO_MIN * 60), fim, minimo=MIN_PASSAGENS_HORA)
            ind = IndicadoresLinha(
                casos_hoje=casos_hoje,
                intervalo_real_mediano_min=_r1(m.mediana),
                intervalo_real_medio_min=_r1(m.medio),
                intervalo_programado_min=_r1(m.programado),
                razao_intervalo=round(m.medio / m.programado, 2) if m.medio and m.programado else None,
                razao_ultima_hora=round(h.medio / h.programado, 2) if h.medio and h.programado else None,
                veiculos_ativos=ativos,
            )
            base = BaseDados(
                minutos_observados=int(minutos),
                n_passagens=passagens.get(g, 0),
                n_intervalos=n_int,
                texto=texto_base(minutos, passagens.get(g, 0)),
            )
            cl = classificar(ind, base)
            linhas.append(
                DiagnosticoLinha(
                    linha=linha,
                    sentido=sentido,
                    classe=cl.classe,
                    sugestao=cl.sugestao,
                    motivo_sem_sugestao=cl.motivo_sem_sugestao,
                    encaminhar_para=cl.encaminhar_para,
                    indicadores=ind,
                    base=base,
                    status=StatusSugestao.pendente,
                    casos_exemplo=_exemplos(casos, cl.classe),
                )
            )

        linhas.sort(
            key=lambda d: (
                ORDEM_CLASSE[d.classe],
                -sum(d.indicadores.casos_hoje.values()),
                -(d.indicadores.razao_intervalo or 0),
                d.linha,
                d.sentido,
            )
        )
        if janela:
            ini_dia = min(j[0] for j in janela.values())
            fim_dia = max(j[1] for j in janela.values())
            minutos_dia = (fim_dia - ini_dia) / 60
        else:
            minutos_dia = 0.0
        total = sum(passagens.values())
        return Planejamento(
            gerado_em=agora,
            dia=dia.isoformat(),
            minutos_observados=int(minutos_dia),
            n_passagens=total,
            base_texto=f"baseado em {duracao(minutos_dia)} de dados de hoje",
            aviso=AVISO,
            ressalvas=[RESSALVA_SEM_TRACADO],
            linhas=linhas,
        )

    def _medir(self, por_shape: dict[str, _Tracado], ini: float, fim: float, minimo: int = 1) -> _Medida:
        """Intervalos real e programado na janela [ini, fim], só nos traçados com programação no GTFS
        (compara igual com igual; sem nenhum, mede tudo e o programado fica None).

        - médio real = minutos da janela ÷ passagens por ponto (a mesma conta do programado, que é
          minutos ÷ viagens). É o que entra na razão: a mediana dos intervalos só enxerga os intervalos que
          cabem na janela e, em linha de pouca frequência, sai bem menor que o real.
        - mediano real = mediana dos intervalos entre ônibus diferentes (mostra a regularidade).
        - programado = média dos traçados ponderada pelas passagens de cada um.
        """
        if fim <= ini:
            return _Medida()
        inicio, final = datetime.fromtimestamp(ini, RIO), datetime.fromtimestamp(fim, RIO)
        janela_min = (fim - ini) / 60
        medidos: list[tuple[_Tracado, float | None]] = []
        for shape, tr in por_shape.items():
            prog = self.programacao.intervalo_programado(shape, inicio, final)
            medidos.append((tr, prog))
        if any(p is not None for _, p in medidos):
            medidos = [(tr, p) for tr, p in medidos if p is not None]
        n_passagens = 0
        onibus = 0  # ônibus no ponto típico de cada traçado, somados
        viagens_prog = 0.0
        valores: list[float] = []
        for tr, prog in medidos:
            por_ponto = sorted(
                n for ts in tr.pontos if (n := bisect.bisect_right(ts, fim) - bisect.bisect_left(ts, ini)) > 0
            )
            if not por_ponto:
                continue
            n_passagens += sum(por_ponto)
            # ponto típico bem coberto (P75): os pontos do fim do traçado só começam a ver ônibus uma
            # viagem depois do primeiro, e um ponto com GPS falho vê menos; a média inflaria o intervalo
            onibus += por_ponto[int(0.75 * (len(por_ponto) - 1))]
            if prog:
                viagens_prog += janela_min / prog
            valores.extend(m for t, m in tr.intervalos if ini <= t <= fim)
        if n_passagens < minimo or not onibus:
            return _Medida()
        return _Medida(
            mediana=statistics.median(valores) if valores else None,
            medio=janela_min / onibus,
            programado=janela_min / viagens_prog if viagens_prog else None,
        )


@dataclass
class _Tracado:
    pontos: list[list[float]]  # instantes ordenados de cada ponto
    intervalos: list[tuple[float, float]]  # (t_fim, minutos) entre ônibus diferentes


@dataclass(frozen=True)
class _Medida:
    mediana: float | None = None
    medio: float | None = None
    programado: float | None = None


def _plural(n: int, palavra: str) -> str:
    return f"{n} {palavra}" + ("" if n == 1 else "s")


def _r1(x: float | None) -> float | None:
    return round(x, 1) if x is not None else None


def _exemplos(casos: list[CasoDetalhe], classe: ClassePlanejamento, n: int = 3) -> list[str]:
    preferido = TIPO_DA_CLASSE.get(classe)
    ordem = sorted(casos, key=lambda c: (c.tipo.value != preferido, -c.detectado_em.timestamp()))
    return [c.id for c in ordem[:n]]
