"""Sentinela: regras que comparam o realizado com o normal e abrem casos.

É código, não IA. Detecção é conta: tem que ser rápida (meta de 2 min), barata e auditável.
Ela só aponta candidatos com evidência; quem investiga é o Investigador e quem decide é o operador.

Regras (todas por linha + traçado, que dá o sentido):

- buraco:  em 3 ou mais pontos atendidos, o tempo desde a última passagem passou de 2,5x o
           intervalo normal e de normal + 10 min, com a linha ativa no traçado. Um caso por traçado, no ponto mais grave.
- comboio: dois veículos da mesma linha e traçado passaram juntos (até 60 s) em 5 ou mais pontos,
           fora da saída do terminal, numa linha cujo intervalo normal é de pelo menos 6 min.
           Pares colados demais não são comboio: com diferença média de até 8 s e desvio de até 6 s
           nesses pontos, é quase certo o mesmo ônibus com dois equipamentos de GPS (ou registro
           duplicado). Eles ficam em `duplicatas_suspeitas` para o Investigador e não abrem caso.
           Base do critério (replays de 07, 14 e 21/11, pares com 5+ pontos juntos no dia): 154 a
           170 pares por dia, quase todos com média de 20 a 45 s e desvio mediano de 15 s; só 1 a 3
           por dia ficam com média até 8 s (por exemplo 638: "44675 Exc" e B44675, média de 2,8 s,
           desvio de 2,3 s em 23 pontos; 2336: D17510 e D87860, 1,7 s e 2,5 s em 28 pontos), e nenhum
           par se repete de um dia para o outro. No replay de 21/11 o critério tira 2 pares.
- atraso:  o veículo levou 1,8x o normal (e 6 min a mais) nos últimos trechos. Com o gêmeo
           digital ligado (`detectar_parado=True`), também o veículo parado depois de um ponto há
           3x o tempo normal do trecho seguinte (e 6 min a mais).

Chave do caso: `tipo:linha:destino:alvo`, em que o alvo é o traçado (buraco), o par de veículos
(comboio) ou o veículo (atraso). Enquanto a condição dura, o mesmo caso é atualizado; quando some,
o caso é encerrado.

Desvio, viagem que não saiu e excesso de velocidade ficam de fora de propósito: com GPS sem
traçado em 22% dos registros e saltos de posição, geram mais falso alarme que caso real.
"""

from __future__ import annotations

import bisect
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..dominio.modelos import CasoDetalhe, PassoAgente, Prioridade, StatusCaso, TipoEvento
from .normal import NormalHistorico
from .passagens import Passagem

DETECTOR = "sentinela-regras-v1"

# buraco
RAZAO_BURACO = 2.5
FOLGA_BURACO_MIN = 10.0
LINHA_ATIVA_MIN = 20.0  # o traçado teve passagem em algum ponto nesse tempo
MIN_PONTOS_BURACO = 3  # buraco de verdade aparece em pontos seguidos; um ponto só costuma ser falha de GPS
MIN_AMOSTRAS_NORMAL = 6

# comboio
JUNTOS_S = 60
MIN_PONTOS_COMBOIO = 5
JANELA_COMBOIO_MIN = 15.0
INTERVALO_MIN_COMBOIO = 6.0
# colados demais para serem dois ônibus: provável GPS duplicado, não comboio
DUPLICATA_DIF_MEDIA_S = 8.0
DUPLICATA_DESVIO_S = 6.0

# atraso
RAZAO_ATRASO = 1.8
FOLGA_ATRASO_MIN = 6.0
JANELA_ATRASO_MIN = 20.0
MIN_TRECHOS_ATRASO = 4
RAZAO_PARADO = 3.0
FOLGA_PARADO_MIN = 6.0
PARADO_MAX_MIN = 30.0  # sem passagem há mais que isso: saiu da linha ou perdeu o GPS, não é atraso
PRIMEIROS_PONTOS = 3  # parado no início do traçado é espera de saída no terminal, não atraso

# casos
CICLOS_PARA_ENCERRAR = 2
# condição que volta com a mesma chave dentro desse prazo reabre o caso encerrado (não cria outro)
REABRIR_APOS_MIN = 20.0


def _hhmmss(t: datetime) -> str:
    return t.strftime("%H:%M:%SZ")


def _min(t: timedelta) -> float:
    return t.total_seconds() / 60


def _fmt(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


@dataclass
class Candidato:
    chave: str
    tipo: TipoEvento
    servico: str
    shape_id: str
    destino: str
    stop_id: str | None
    stop_name: str | None
    id_veiculo: str | None
    titulo: str
    descricao: str
    evidencia: str
    confianca: float
    prioridade: Prioridade
    observado_min: float | None = None
    normal_min: float | None = None
    pontos_afetados: int = 1
    extras: dict[str, object] = field(default_factory=dict)


class Sentinela:
    def __init__(
        self, normal: NormalHistorico, rotulo_normal: str = "sábados anteriores", detectar_parado: bool = False
    ) -> None:
        """`detectar_parado` só deve ser ligado quando a fonte enxergar o GPS bruto (gêmeo digital).
        Com passagens apenas, um ônibus que perdeu o `shape_id` (22% dos registros) parece parado."""
        self.normal = normal
        self.detectar_parado = detectar_parado
        self.rotulo_normal = rotulo_normal
        self._ponto: dict[tuple[str, str, str], list[Passagem]] = defaultdict(list)  # ordenado por instante
        self._veiculo: dict[str, deque[Passagem]] = defaultdict(lambda: deque(maxlen=80))
        self._ultima_no_tracado: dict[tuple[str, str], datetime] = {}
        self._pontos_do_tracado: dict[tuple[str, str], set[str]] = defaultdict(set)
        # pares (ordenados) que andam colados demais para serem dois ônibus: provável GPS duplicado
        self.duplicatas_suspeitas: dict[tuple[str, str], dict] = {}

    # ------------------------------------------------------------------ entrada

    def alimentar(self, passagens: Iterable[Passagem]) -> int:
        n = 0
        for p in passagens:
            lista = self._ponto[(p.servico, p.shape_id, p.stop_id)]
            bisect.insort(lista, p, key=lambda x: x.instante)
            if len(lista) > 8:
                del lista[0]
            self._veiculo[p.id_veiculo].append(p)
            chave_tracado = (p.servico, p.shape_id)
            if p.instante > self._ultima_no_tracado.get(chave_tracado, p.instante - timedelta(1)):
                self._ultima_no_tracado[chave_tracado] = p.instante
            self._pontos_do_tracado[chave_tracado].add(p.stop_id)
            n += 1
        return n

    # ------------------------------------------------------------------ regras

    def avaliar(self, agora: datetime) -> list[Candidato]:
        return [*self._buracos(agora), *self._comboios(agora), *self._atrasos(agora)]

    # ------------------------------------------------------------------ leitura (ferramentas dos agentes)
    # Tudo aqui só enxerga o que já foi alimentado, então respeita a regra de corte no tempo.

    def tracados_da_linha(self, servico: str) -> list[str]:
        return sorted(shape for (s, shape) in self._pontos_do_tracado if s == servico)

    def passagens_no_ponto(self, servico: str, stop_id: str) -> list[Passagem]:
        saida = [p for (s, _, st), lista in self._ponto.items() if s == servico and st == stop_id for p in lista]
        return sorted(saida, key=lambda p: p.instante)

    def pontos_do_tracado(self, servico: str, shape_id: str) -> list[Passagem]:
        """A última passagem conhecida em cada ponto do traçado, em ordem de sequência."""
        ultimas = [
            self._ponto[(servico, shape_id, st)][-1]
            for st in self._pontos_do_tracado.get((servico, shape_id), ())
            if self._ponto[(servico, shape_id, st)]
        ]
        return sorted(ultimas, key=lambda p: p.stop_sequence)

    def ultimas_do_veiculo(self, id_veiculo: str) -> list[Passagem]:
        return list(self._veiculo.get(id_veiculo, ()))

    def veiculos_da_linha(self, servico: str) -> list[Passagem]:
        """A passagem mais recente de cada veículo visto na linha."""
        return [fila[-1] for fila in self._veiculo.values() if fila and fila[-1].servico == servico]

    def _buracos(self, agora: datetime) -> list[Candidato]:
        saida: list[Candidato] = []
        for (servico, shape_id), stops in self._pontos_do_tracado.items():
            ultima = self._ultima_no_tracado[(servico, shape_id)]
            if _min(agora - ultima) > LINHA_ATIVA_MIN:
                continue
            afetados: list[tuple[float, float, Passagem, Passagem, object]] = []
            for stop_id in stops:
                lista = self._ponto[(servico, shape_id, stop_id)]
                if len(lista) < 2:
                    continue  # ponto sem histórico de atendimento nesta janela
                normal = self.normal.intervalo(servico, shape_id, stop_id)
                if normal is None or normal.amostras < MIN_AMOSTRAS_NORMAL:
                    continue
                ultima_p = lista[-1]
                vao = _min(agora - ultima_p.instante)
                if vao >= max(RAZAO_BURACO * normal.minutos, normal.minutos + FOLGA_BURACO_MIN):
                    afetados.append((vao / normal.minutos, vao, ultima_p, lista[-2], normal))
            if len(afetados) < MIN_PONTOS_BURACO:
                continue
            afetados.sort(key=lambda x: x[0], reverse=True)
            razao, vao, ultima_p, anterior, normal = afetados[0]
            n_pontos = len(afetados)
            confianca = min(0.9, 0.45 + 0.08 * min(razao, 5) + 0.02 * min(n_pontos, 10))
            if normal.origem != "ponto":
                confianca -= 0.1
            prioridade = (
                Prioridade.alta
                if razao >= 4 and n_pontos >= 5
                else Prioridade.media
                if razao >= 3 or n_pontos >= 3
                else Prioridade.baixa
            )
            saida.append(
                Candidato(
                    chave=f"buraco:{servico}:{ultima_p.destino}:{shape_id}",
                    tipo=TipoEvento.buraco,
                    servico=servico,
                    shape_id=shape_id,
                    destino=ultima_p.destino,
                    stop_id=ultima_p.stop_id,
                    stop_name=ultima_p.stop_name,
                    id_veiculo=None,
                    titulo=f"Intervalo de {round(vao)} min na {servico}",
                    descricao=(
                        f"Nenhum ônibus da {servico} passou em {ultima_p.stop_name}, sentido {ultima_p.destino}, "
                        f"há {round(vao)} min. O normal é {_fmt(normal.minutos)} min. "
                        f"{n_pontos} ponto(s) do traçado estão na mesma situação."
                    ),
                    evidencia=(
                        f"passagens de {anterior.id_veiculo} às {_hhmmss(anterior.instante)} e de "
                        f"{ultima_p.id_veiculo} às {_hhmmss(ultima_p.instante)} neste ponto; nenhuma depois até "
                        f"{_hhmmss(agora)}. Normal: média de {normal.amostras} intervalos ({normal.origem}) "
                        f"em {self.rotulo_normal}"
                    ),
                    confianca=round(max(0.3, confianca), 2),
                    prioridade=prioridade,
                    observado_min=round(vao, 1),
                    normal_min=round(normal.minutos, 1),
                    pontos_afetados=n_pontos,
                    extras={"pontos": [a[2].stop_id for a in afetados]},
                )
            )
        return saida

    def _comboios(self, agora: datetime) -> list[Candidato]:
        inicio_janela = agora - timedelta(minutes=JANELA_COMBOIO_MIN)
        pares: dict[tuple[str, str, str, str], list[tuple[Passagem, Passagem]]] = defaultdict(list)
        for (servico, shape_id, _), lista in self._ponto.items():
            # saída do terminal em fila não é comboio
            recentes = [p for p in lista if p.instante >= inicio_janela and p.stop_sequence > PRIMEIROS_PONTOS]
            for i, a in enumerate(recentes):
                for b in recentes[i + 1 :]:
                    if a.id_veiculo == b.id_veiculo:
                        continue
                    if (b.instante - a.instante).total_seconds() > JUNTOS_S:
                        break
                    v1, v2 = sorted((a.id_veiculo, b.id_veiculo))
                    pares[(servico, shape_id, v1, v2)].append((a, b))

        saida: list[Candidato] = []
        for (servico, shape_id, v1, v2), encontros in pares.items():
            if len(encontros) < MIN_PONTOS_COMBOIO:
                continue
            a, b = max(encontros, key=lambda e: e[1].instante)
            difs = [abs((y.instante - x.instante).total_seconds()) for x, y in encontros]
            dif_media = sum(difs) / len(difs)
            desvio = (sum((d - dif_media) ** 2 for d in difs) / len(difs)) ** 0.5
            if dif_media <= DUPLICATA_DIF_MEDIA_S and desvio <= DUPLICATA_DESVIO_S:
                self.duplicatas_suspeitas[(v1, v2)] = {
                    "servico": servico,
                    "pontos": len(encontros),
                    "dif_media_s": round(dif_media, 1),
                    "desvio_s": round(desvio, 1),
                    "visto_em": agora,
                }
                continue
            normal = self.normal.intervalo(servico, shape_id, a.stop_id)
            if normal is None or normal.minutos < INTERVALO_MIN_COMBOIO:
                continue
            n = len(encontros)
            saida.append(
                Candidato(
                    chave=f"comboio:{servico}:{a.destino}:{v1}+{v2}",
                    tipo=TipoEvento.comboio,
                    servico=servico,
                    shape_id=shape_id,
                    destino=a.destino,
                    stop_id=b.stop_id,
                    stop_name=b.stop_name,
                    id_veiculo=v1,
                    titulo=f"Comboio na {servico}: {v1} e {v2}",
                    descricao=(
                        f"Dois veículos da {servico}, sentido {a.destino}, passaram juntos em {n} pontos "
                        f"(diferença média de {round(dif_media)} s). O intervalo normal é {_fmt(normal.minutos)} min."
                    ),
                    evidencia=(
                        f"{a.id_veiculo} às {_hhmmss(a.instante)} e {b.id_veiculo} às {_hhmmss(b.instante)} em "
                        f"{b.stop_name}; juntos em {n} pontos nos últimos {round(JANELA_COMBOIO_MIN)} min"
                    ),
                    confianca=round(min(0.9, 0.5 + 0.05 * n), 2),
                    prioridade=Prioridade.media if normal.minutos >= 10 else Prioridade.baixa,
                    observado_min=round(dif_media / 60, 1),
                    normal_min=round(normal.minutos, 1),
                    pontos_afetados=n,
                    extras={"veiculos": [v1, v2]},
                )
            )
        return saida

    def _atrasos(self, agora: datetime) -> list[Candidato]:
        saida: list[Candidato] = []
        inicio = agora - timedelta(minutes=JANELA_ATRASO_MIN)
        for id_veiculo, fila in self._veiculo.items():
            if not fila:
                continue
            ultima = fila[-1]
            desde_ultima = _min(agora - ultima.instante)
            if desde_ultima > PARADO_MAX_MIN:
                continue
            trajeto = [p for p in fila if p.shape_id == ultima.shape_id and p.instante >= inicio]
            trajeto.sort(key=lambda p: p.instante)

            obs = norm = 0.0
            trechos = sem_normal = 0
            for a, b in zip(trajeto, trajeto[1:], strict=False):
                if b.stop_sequence != a.stop_sequence + 1 or a.stop_sequence <= PRIMEIROS_PONTOS:
                    continue
                n = self.normal.tempo_trecho(a.shape_id, a.stop_id, b.stop_id)
                if n is None:
                    sem_normal += 1
                    continue
                obs += _min(b.instante - a.instante)
                norm += n.minutos
                trechos += 1

            lento = (
                trechos >= MIN_TRECHOS_ATRASO
                and trechos >= 2 * sem_normal
                and obs >= RAZAO_ATRASO * norm
                and obs - norm >= FOLGA_ATRASO_MIN
            )

            parado = False
            prox = self.normal.proximo_ponto(ultima.shape_id, ultima.stop_id)
            n_prox = self.normal.tempo_trecho(ultima.shape_id, ultima.stop_id, prox) if prox else None
            if self.detectar_parado and n_prox is not None and ultima.stop_sequence > PRIMEIROS_PONTOS:
                parado = desde_ultima >= max(RAZAO_PARADO * n_prox.minutos, n_prox.minutos + FOLGA_PARADO_MIN)

            if not (lento or parado):
                continue

            if parado:
                observado, normal_min = desde_ultima, n_prox.minutos  # type: ignore[union-attr]
                descricao = (
                    f"O {id_veiculo} da {ultima.servico}, sentido {ultima.destino}, não passa do ponto "
                    f"{ultima.stop_name} há {round(desde_ultima)} min. O trecho seguinte leva "
                    f"{_fmt(n_prox.minutos)} min normalmente."  # type: ignore[union-attr]
                )
                evidencia = (
                    f"última passagem de {id_veiculo} em {ultima.stop_name} às {_hhmmss(ultima.instante)}; "
                    f"nenhuma depois até {_hhmmss(agora)}. Normal do trecho: mediana de "
                    f"{n_prox.amostras} viagens em {self.rotulo_normal}"  # type: ignore[union-attr]
                )
                confianca = 0.5  # parado ou sem GPS? o Investigador confere a qualidade do veículo
            else:
                observado, normal_min = obs, norm
                descricao = (
                    f"O {id_veiculo} da {ultima.servico}, sentido {ultima.destino}, levou {round(obs)} min em "
                    f"{trechos} trechos que normalmente levam {round(norm)} min."
                )
                evidencia = (
                    f"{trechos} trechos entre {_hhmmss(trajeto[0].instante)} e {_hhmmss(ultima.instante)}: "
                    f"{_fmt(obs)} min observados contra {_fmt(norm)} min normais ({self.rotulo_normal}); "
                    f"último ponto {ultima.stop_name}"
                )
                confianca = min(0.85, 0.5 + 0.1 * min(obs / norm - 1, 3))

            saida.append(
                Candidato(
                    chave=f"atraso:{ultima.servico}:{ultima.destino}:{id_veiculo}",
                    tipo=TipoEvento.atraso,
                    servico=ultima.servico,
                    shape_id=ultima.shape_id,
                    destino=ultima.destino,
                    stop_id=ultima.stop_id,
                    stop_name=ultima.stop_name,
                    id_veiculo=id_veiculo,
                    titulo=f"Atraso de {round(observado - normal_min)} min no {id_veiculo} ({ultima.servico})",
                    descricao=descricao,
                    evidencia=evidencia,
                    confianca=round(confianca, 2),
                    prioridade=Prioridade.media if observado - normal_min >= 10 else Prioridade.baixa,
                    observado_min=round(observado, 1),
                    normal_min=round(normal_min, 1),
                    extras={"parado": parado},
                )
            )
        return saida


# ---------------------------------------------------------------------- casos


@dataclass
class Mudanca:
    acao: str  # "aberto" | "atualizado" | "encerrado" | "reaberto"
    caso: CasoDetalhe
    candidato: Candidato | None


_ORDEM_PRIORIDADE = {Prioridade.normal: 0, Prioridade.baixa: 1, Prioridade.media: 2, Prioridade.alta: 3}


class GerenciadorCasos:
    """Transforma candidatos em casos: um caso por chave aberta.

    Não mexe no status de um caso que já saiu da Sentinela (investigando, com operador...):
    só registra no histórico que a condição mudou ou terminou.

    Ações devolvidas em `Mudanca.acao`: "aberto", "atualizado", "encerrado" e "reaberto".
    "reaberto": a chave voltou até `REABRIR_APOS_MIN` minutos depois de encerrada (a condição
    oscila); o mesmo caso volta para os abertos em vez de nascer um novo. O status só volta a
    `novo` se a própria Sentinela o arquivou; em qualquer outro status ele é mantido.
    """

    def __init__(self, prefixo_id: str = "SN") -> None:
        self.prefixo_id = prefixo_id
        self._abertos: dict[str, CasoDetalhe] = {}
        self._ausencias: dict[str, int] = {}
        self._encerrados: dict[str, tuple[CasoDetalhe, datetime]] = {}
        self._contador = 0

    def continuar_de(self, numero: int) -> None:
        """Depois de um reinício, segue a numeração dos casos já gravados no banco (sem repetir id)."""
        self._contador = max(self._contador, numero)

    def _novo_id(self) -> str:
        self._contador += 1
        return f"{self.prefixo_id}-{self._contador:04d}"

    def aplicar(self, candidatos: Iterable[Candidato], agora: datetime) -> list[Mudanca]:
        mudancas: list[Mudanca] = []
        vistos: set[str] = set()
        for c in candidatos:
            vistos.add(c.chave)
            self._ausencias.pop(c.chave, None)
            caso = self._abertos.get(c.chave)
            if caso is None:
                caso = self._reabrir(c, agora)
                if caso is not None:
                    mudancas.append(Mudanca("reaberto", caso, c))
                    continue
                caso = self._criar(c, agora)
                self._abertos[c.chave] = caso
                mudancas.append(Mudanca("aberto", caso, c))
            elif self._atualizar(caso, c, agora):
                mudancas.append(Mudanca("atualizado", caso, c))

        for chave in list(self._abertos):
            if chave in vistos:
                continue
            self._ausencias[chave] = self._ausencias.get(chave, 0) + 1
            if self._ausencias[chave] >= CICLOS_PARA_ENCERRAR:
                caso = self._abertos.pop(chave)
                self._ausencias.pop(chave, None)
                self._encerrar(caso, agora)
                self._encerrados[chave] = (caso, agora)
                mudancas.append(Mudanca("encerrado", caso, None))
        prazo = timedelta(minutes=REABRIR_APOS_MIN)
        for chave in [k for k, (_, t) in self._encerrados.items() if agora - t >= prazo]:
            del self._encerrados[chave]
        return mudancas

    def _reabrir(self, c: Candidato, agora: datetime) -> CasoDetalhe | None:
        achado = self._encerrados.get(c.chave)
        if achado is None:
            return None
        caso, quando = achado
        if agora - quando >= timedelta(minutes=REABRIR_APOS_MIN):
            del self._encerrados[c.chave]
            return None
        del self._encerrados[c.chave]
        ultimo = caso.passos[-1] if caso.passos else None
        if (
            caso.status is StatusCaso.arquivado
            and ultimo
            and ultimo.agente == "sentinela"
            and ultimo.acao == "encerrado"
        ):
            caso.status = StatusCaso.novo
        caso.passos.append(
            PassoAgente(
                em=agora,
                agente="sentinela",
                acao="reaberto",
                resumo=f"A condição voltou {_fmt(_min(agora - quando))} min após o encerramento: caso reaberto.",
            )
        )
        self._atualizar(caso, c, agora)
        caso.atualizado_em = agora
        self._abertos[c.chave] = caso
        return caso

    def abertos(self) -> list[CasoDetalhe]:
        return list(self._abertos.values())

    def _criar(self, c: Candidato, agora: datetime) -> CasoDetalhe:
        return CasoDetalhe(
            id=self._novo_id(),
            chave=c.chave,
            tipo=c.tipo,
            prioridade=c.prioridade,
            status=StatusCaso.novo,
            linha=c.servico,
            sentido=c.destino or None,
            stop_id=c.stop_id,
            stop_name=c.stop_name,
            id_veiculo=c.id_veiculo,
            titulo=c.titulo,
            detectado_em=agora,
            atualizado_em=agora,
            confianca=c.confianca,
            descricao=c.descricao,
            evidencia_regra=c.evidencia,
            confianca_regra=c.confianca,
            detector=DETECTOR,
            normal_min=c.normal_min,
            observado_min=c.observado_min,
            passos=[PassoAgente(em=agora, agente="sentinela", acao=f"regra:{c.tipo.value}", resumo=c.evidencia)],
        )

    def _atualizar(self, caso: CasoDetalhe, c: Candidato, agora: datetime) -> bool:
        mudou_valor = caso.observado_min is None or abs((c.observado_min or 0) - caso.observado_min) >= 2
        subiu = _ORDEM_PRIORIDADE[c.prioridade] > _ORDEM_PRIORIDADE[caso.prioridade]
        if not (mudou_valor or subiu):
            return False
        caso.observado_min = c.observado_min
        caso.titulo = c.titulo
        caso.descricao = c.descricao
        caso.evidencia_regra = c.evidencia
        caso.confianca_regra = c.confianca
        caso.stop_id, caso.stop_name = c.stop_id, c.stop_name
        caso.atualizado_em = agora
        if caso.status is StatusCaso.novo:
            caso.confianca = c.confianca
        if subiu:
            caso.prioridade = c.prioridade
            caso.passos.append(
                PassoAgente(em=agora, agente="sentinela", acao="piorou", resumo=f"Prioridade subiu: {c.titulo}")
            )
        return True

    def _encerrar(self, caso: CasoDetalhe, agora: datetime) -> None:
        caso.atualizado_em = agora
        if caso.status is StatusCaso.novo:
            caso.status = StatusCaso.arquivado
            resumo = "A condição terminou antes da investigação. Arquivado com registro."
        else:
            resumo = "A condição detectada pela regra terminou."
        caso.passos.append(PassoAgente(em=agora, agente="sentinela", acao="encerrado", resumo=resumo))
